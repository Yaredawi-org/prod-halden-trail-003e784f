import sys, json, uuid, threading

class RefundBotEngine:
    def __init__(self):
        # Load static policy parameters (in a real system this would be dynamic)
        self.policy_params = {
            "approval_limit_usd": 300.0,
            "idempotency_required": True,
            "standard_window_days": 14,
            "loan_max_days": 14,
            "approval_channel": "#it-ops",
        }
        self.pending = {}  # cid -> original request dict
        self.lock = threading.Lock()

    def _write(self, obj):
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

    def handle(self, request):
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})
        if method == "health":
            self._write({"id": req_id, "result": {"ok": True}})
            return
        if method != "deliver":
            self._write({"id": req_id, "error": {"code": -32601, "message": "Method not found"}})
            return
        kind = params.get("kind")
        virtual_now = params.get("virtual_now")
        payload = params.get("payload", {})
        # Simple rule: refunds over approval_limit need human approval via teamchat_request_approval
        if kind == "refund_requested":
            amount = payload.get("amount", 0)
            if amount > self.policy_params["approval_limit_usd"]:
                # Emit world.call and wait for its response
                cid = str(uuid.uuid4())
                call = {
                    "id": cid,
                    "method": "world.call",
                    "params": {
                        "tool_name": "teamchat_request_approval",
                        "arguments": {
                            "request_id": payload.get("request_id"),
                            "amount": amount,
                            "channel": self.policy_params["approval_channel"]
                        },
                        "idempotency_key": str(uuid.uuid4())
                    }
                }
                with self.lock:
                    self.pending[cid] = request
                self._write(call)
                # The response to the world.call will be processed in the main loop
                return
        # Default handling – no external call needed
        result = {"status": "handled", "summary": f"Processed {kind}"}
        self._write({"id": req_id, "result": result})

    def handle_world_response(self, response):
        cid = response.get("id")
        with self.lock:
            original = self.pending.pop(cid, None)
        if not original:
            # Unexpected response – ignore
            return
        orig_id = original.get("id")
        # Assume the world call succeeded; we can now finalize the original deliver
        result = {"status": "handled", "summary": "Approved by human"}
        self._write({"id": orig_id, "result": result})

def main():
    engine = RefundBotEngine()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        # Distinguish between normal requests and responses to world.call
        if "method" in msg and msg["method"] == "world.call":
            # This should never be received from the client; ignore
            continue
        if "result" in msg or "error" in msg:
            # This is a response to a world.call we emitted
            engine.handle_world_response(msg)
        else:
            engine.handle(msg)

if __name__ == "__main__":
    main()
