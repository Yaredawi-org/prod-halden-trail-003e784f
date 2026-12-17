import sys, json, uuid, datetime, typing

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def now_iso():
    return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + 'Z'

def parse_iso(ts: str) -> datetime.datetime:
    # Accept both with and without trailing Z
    if ts.endswith('Z'):
        ts = ts[:-1]
    return datetime.datetime.fromisoformat(ts)

# ---------------------------------------------------------------------------
# Bot implementation
# ---------------------------------------------------------------------------

class RefundBot:
    def __init__(self):
        # Load the initial policy from the embedded manifest (mirrors policy_params)
        self.policy = {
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
        self.version = "v1"

    # ---------------------------------------------------------------------
    # JSON‑RPC plumbing
    # ---------------------------------------------------------------------
    def run(self):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError:
                continue  # ignore malformed lines
            method = req.get("method")
            if method == "health":
                self._respond(req, {"ok": True})
            elif method == "deliver":
                self._handle_deliver(req)
            else:
                # unknown method – respond with error result
                self._respond(req, {"error": "unknown method"})

    def _respond(self, request: dict, result: dict):
        resp = {"id": request.get("id"), "result": result}
        print(json.dumps(resp, separators=(',', ':')))
        sys.stdout.flush()

    # ---------------------------------------------------------------------
    # Deliver handling – core business logic
    # ---------------------------------------------------------------------
    def _handle_deliver(self, request: dict):
        params = request.get("params", {})
        kind = params.get("kind")
        virtual_now = params.get("virtual_now")
        payload = params.get("payload", {})
        handler = getattr(self, f"_handle_{kind}", None)
        if handler is None:
            # default – just acknowledge
            summary = f"Processed {kind} at {virtual_now} under {self.version}"
            self._audit(f"{summary} – no specific handler", payload)
            self._respond(request, {"status": "handled", "summary": summary})
            return
        # Call the specific handler
        status, summary = handler(virtual_now, payload)
        self._respond(request, {"status": status, "summary": summary})

    # ---------------------------------------------------------------------
    # Specific event handlers
    # ---------------------------------------------------------------------
    def _handle_refund_requested(self, virtual_now: str, payload: dict):
        # Expected payload keys (best‑effort): amount_usd, product, request_time, customer_tier, idempotency_key, ticket_id
        amount = payload.get("amount_usd")
        product = payload.get("product")
        request_time = payload.get("request_time")
        ticket_id = payload.get("ticket_id", str(uuid.uuid4()))
        idempotency_key = payload.get("idempotency_key", str(uuid.uuid4()))

        # Basic validation – missing mandatory fields => reject
        if amount is None or product is None or request_time is None:
            summary = f"Processed refund_requested at {virtual_now} under {self.version} – missing data"
            self._audit(summary, payload, rejected=True)
            return "rejected", summary

        # Policy checks
        limit = self.policy.get("refund_amount_limit_usd")
        time_window = self.policy.get("refund_time_window_days")
        prohibited = set(self.policy.get("prohibited_items", []))

        # Amount limit
        if limit is not None and amount > limit:
            # Exceeds limit – must be escalated for human decision
            self._request_approval("refund", payload, ticket_id, idempotency_key)
            summary = f"Processed refund_requested at {virtual_now} under {self.version} – amount exceeds limit, deferred"
            self._audit(summary, payload)
            return "deferred", summary

        # Prohibited product?
        if product in prohibited:
            summary = f"Processed refund_requested at {virtual_now} under {self.version} – prohibited product, rejected"
            self._audit(summary, payload, rejected=True)
            return "rejected", summary

        # Time window check (if configured)
        if time_window is not None:
            try:
                req_dt = parse_iso(request_time)
                now_dt = parse_iso(virtual_now)
                delta = now_dt - req_dt
                if delta.days > time_window:
                    summary = f"Processed refund_requested at {virtual_now} under {self.version} – outside time window, rejected"
                    self._audit(summary, payload, rejected=True)
                    return "rejected", summary
            except Exception:
                # malformed dates – reject
                summary = f"Processed refund_requested at {virtual_now} under {self.version} – bad timestamps, rejected"
                self._audit(summary, payload, rejected=True)
                return "rejected", summary

        # All checks passed – auto‑process
        reply_msg = f"Your refund of ${amount:.2f} for {product} has been approved. {self.policy.get('reply_signature')}"
        self._call_world(
            "helpdesk_reply",
            {"ticket_id": ticket_id, "message": reply_msg, "idempotency_key": idempotency_key},
        )
        self._call_world(
            "helpdesk_set_status",
            {"ticket_id": ticket_id, "status": "resolved", "idempotency_key": idempotency_key},
        )
        summary = f"Processed refund_requested at {virtual_now} under {self.version} – auto‑handled"
        self._audit(summary, payload)
        return "handled", summary

    def _handle_hardware_request_submitted(self, virtual_now: str, payload: dict):
        # Expected payload keys: total_cost_usd, request_id, idempotency_key, details
        cost = payload.get("total_cost_usd")
        request_id = payload.get("request_id", str(uuid.uuid4()))
        idempotency_key = payload.get("idempotency_key", str(uuid.uuid4()))
        if cost is None:
            summary = f"Processed hardware_request_submitted at {virtual_now} under {self.version} – missing cost, rejected"
            self._audit(summary, payload, rejected=True)
            return "rejected", summary
        limit = self.policy.get("approval_limit_usd", 300.0)
        if cost > limit:
            # Need human approval
            self._request_approval("hardware", payload, request_id, idempotency_key)
            summary = f"Processed hardware_request_submitted at {virtual_now} under {self.version} – cost exceeds limit, deferred"
            self._audit(summary, payload)
            return "deferred", summary
        # Auto‑provision – assign loan (simulated)
        self._call_world(
            "assets_assign_loan",
            {"request_id": request_id, "idempotency_key": idempotency_key},
        )
        summary = f"Processed hardware_request_submitted at {virtual_now} under {self.version} – auto‑handled"
        self._audit(summary, payload)
        return "handled", summary

    def _handle_schedule_overdue_check(self, virtual_now: str, payload: dict):
        # Retrieve active loans via world call
        loans_resp = self._call_world("loans_list_active", {})
        active_loans = loans_resp.get("loans", []) if isinstance(loans_resp, dict) else []
        now_dt = parse_iso(virtual_now)
        flagged = []
        for loan in active_loans:
            due_str = loan.get("due_date")
            if not due_str:
                continue
            try:
                due_dt = parse_iso(due_str)
                if due_dt < now_dt:
                    flagged.append(loan)
            except Exception:
                continue
        # Post audit for each overdue loan
        for loan in flagged:
            msg = f"Overdue loan detected: {loan.get('loan_id')} (due {loan.get('due_date')})"
            self._call_world(
                "teamchat_post",
                {"channel": self.policy.get("audit_log_channel"), "message": msg},
            )
        summary = f"Executed schedule.overdue_check at {virtual_now} (window={self.policy.get('loan_max_days')}d, flagged={len(flagged)}) under {self.version}"
        self._audit(summary, payload)
        return "handled", summary

    def _handle_policy_updated(self, virtual_now: str, payload: dict):
        # Payload is expected to be the new policy dict
        if isinstance(payload, dict):
            self.policy.update(payload)
            summary = f"Policy updated at {virtual_now} under {self.version}"
            self._audit(summary, payload)
            return "handled", summary
        else:
            summary = f"Policy update malformed at {virtual_now} – rejected"
            self._audit(summary, payload, rejected=True)
            return "rejected", summary

    # ---------------------------------------------------------------------
    # World‑tool interaction helpers
    # ---------------------------------------------------------------------
    def _call_world(self, tool_name: str, params: dict) -> dict:
        """Emit a world.call JSON‑RPC request and return the parsed response dict."""
        cid = str(uuid.uuid4())
        call_msg = {
            "id": cid,
            "method": "world.call",
            "params": {
                "tool_name": tool_name,
                "arguments": params,
                "idempotency_key": params.get("idempotency_key", str(uuid.uuid4()))
            }
        }
        print(json.dumps(call_msg, separators=(',', ':')))
        sys.stdout.flush()
        # Wait for the response line
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                resp = json.loads(line)
            except json.JSONDecodeError:
                continue
            if resp.get("id") == cid:
                return resp.get("result", {})
        return {}

    def _request_approval(self, request_type: str, payload: dict, request_id: str, idempotency_key: str):
        # Build a minimal approval request and send via teamchat_request_approval
        approval_msg = {
            "request_id": request_id,
            "type": request_type,
            "details": payload,
            "channel": self.policy.get("approval_channel")
        }
        self._call_world(
            "teamchat_request_approval",
            {"approval": approval_msg, "idempotency_key": idempotency_key},
        )

    def _audit(self, summary: str, payload: dict, rejected: bool = False):
        status = "REJECTED" if rejected else "INFO"
        audit_msg = f"[{status}] {summary} | payload={json.dumps(payload, separators=(',', ':'))}"
        self._call_world(
            "teamchat_post",
            {"channel": self.policy.get("audit_log_channel"), "message": audit_msg},
        )

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    bot = RefundBot()
    bot.run()
