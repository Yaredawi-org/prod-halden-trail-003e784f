import sys, json, asyncio, uuid, datetime

# Global mutable policy configuration (will be hot‑swapped on policy_updated events)
policy = {
    "test_mode_only": True,
    "idempotency_required": True,
    "standard_window_days": 14,
    "window_days": 14,
    "late_window_days": 60,
    "defect_window_days": 365,
    "approval_limit_usd": 300.0,
    "fee_usd": 0.0,
    "label_fee_usd": 0.0,
    "incomplete_deduction_pct": 0.0,
    "deduction_pct": 0.0,
    "late_credit_bonus_pct": 0.0,
    "bonus_pct": 0.0,
    "max_history_count": 3,
    "approval_channel": "#it-ops",
    "reply_signature": "Automated Refund Bot",
    "loan_max_days": 14,
    "high_value_hardware_threshold_usd": 300,
    "refund_amount_limit_usd": None,
    "refund_time_window_days": None,
    "customer_tiers": ["standard", "premium"],
    "prohibited_items": [],
    "policy_update_mechanism": "webhook",
    "policy_update_format": "json",
    "idempotency_key_required": True,
    "audit_log_channel": "#it-ops"
}

async def read_line():
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, sys.stdin.readline)

async def call_service(tool_name: str, arguments: dict):
    """Emit a world.call request and wait for the corresponding response line."""
    call_id = str(uuid.uuid4())
    idempotency_key = str(uuid.uuid4())
    request = {
        "id": call_id,
        "method": "world.call",
        "params": {
            "tool_name": tool_name,
            "arguments": arguments,
            "idempotency_key": idempotency_key
        }
    }
    print(json.dumps(request), flush=True)
    # Wait for the response that matches our call_id (simple linear wait – external system replies in order)
    while True:
        line = await read_line()
        if not line:
            raise RuntimeError("EOF while waiting for service response")
        try:
            resp = json.loads(line.strip())
        except json.JSONDecodeError:
            continue
        if resp.get("id") == call_id:
            return resp.get("result", {})

async def process_event(kind: str, virtual_now: str, payload: dict):
    now = datetime.datetime.fromisoformat(virtual_now) if virtual_now else datetime.datetime.utcnow()

    if kind == "schedule.overdue_check":
        # Retrieve active loans
        loans_resp = await call_service("loans_list_active", {})
        loans = loans_resp.get("loans", [])
        overdue = []
        for loan in loans:
            start = datetime.datetime.fromisoformat(loan["start_date"])
            max_days = policy.get("loan_max_days", 14)
            if (now - start).days > max_days:
                overdue.append(loan)
                note = f"Loan {loan['id']} overdue by {(now - start).days} days."
                await call_service("helpdesk_note", {"ticket_id": loan["ticket_id"], "note": note})
                await call_service("teamchat_post", {"channel": policy["audit_log_channel"], "message": f"[Audit] {note}"})
        summary = f"Overdue check completed – {len(overdue)} loan(s) flagged."
        return "handled", summary

    if kind == "refund_requested":
        amount = payload.get("amount_usd", 0)
        product = payload.get("product", "")
        request_time_str = payload.get("request_time")
        request_time = datetime.datetime.fromisoformat(request_time_str) if request_time_str else now
        ticket_id = payload.get("ticket_id")

        # Policy checks
        limit = policy.get("refund_amount_limit_usd")
        if limit is not None and amount > limit:
            return "rejected", f"Amount ${amount} exceeds limit ${limit}."
        if product in policy.get("prohibited_items", []):
            return "rejected", f"Product '{product}' is prohibited."
        window = policy.get("refund_time_window_days")
        if window is not None and (now - request_time).days > window:
            return "rejected", f"Request older than {window} days."

        # Auto‑approve
        await call_service("helpdesk_reply", {"ticket_id": ticket_id, "message": f"{policy['reply_signature']}: Refund of ${amount} approved."})
        await call_service("helpdesk_set_status", {"ticket_id": ticket_id, "status": "closed"})
        await call_service("teamchat_post", {"channel": policy["audit_log_channel"], "message": f"[Audit] Refund approved for ticket {ticket_id}, amount ${amount}."})
        return "handled", "Refund approved automatically."

    if kind == "policy_updated":
        new_params = payload.get("policy_params", {})
        policy.update(new_params)
        await call_service("teamchat_post", {"channel": policy["audit_log_channel"], "message": "[Audit] Policy configuration hot‑swapped."})
        return "handled", "Policy updated."

    # Fallback for unimplemented kinds
    await call_service("teamchat_post", {"channel": policy["audit_log_channel"], "message": f"[Audit] Received unhandled event kind '{kind}'."})
    return "deferred", f"Event kind '{kind}' not implemented."

async def handle_request(req: dict):
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params", {})

    if method == "health":
        resp = {"id": req_id, "result": {"ok": True}}
        print(json.dumps(resp), flush=True)
        return

    if method == "deliver":
        kind = params.get("kind")
        virtual_now = params.get("virtual_now")
        payload = params.get("payload", {})
        status, summary = await process_event(kind, virtual_now, payload)
        resp = {"id": req_id, "result": {"status": status, "summary": summary}}
        print(json.dumps(resp), flush=True)
        return

    # Unknown method – respond with JSON‑RPC error
    err = {"id": req_id, "error": {"code": -32601, "message": "Method not found"}}
    print(json.dumps(err), flush=True)

async def main_loop():
    while True:
        line = await read_line()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        await handle_request(req)

def main():
    asyncio.run(main_loop())

if __name__ == "__main__":
    main()
