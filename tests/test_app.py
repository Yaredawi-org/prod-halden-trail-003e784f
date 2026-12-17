import subprocess, json, os, sys, time
import pytest

APP_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app.py"))

def _run_app():
    return subprocess.Popen(
        [sys.executable, "-u", APP_PATH],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

def _send(msg, proc):
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()

def _read(proc):
    line = proc.stdout.readline()
    return json.loads(line) if line else None

def test_health():
    proc = _run_app()
    try:
        req = {"id": "h1", "method": "health", "params": {}}
        _send(req, proc)
        resp = _read(proc)
        assert resp["id"] == "h1"
        assert resp["result"]["ok"] is True
    finally:
        proc.kill()

def test_refund_without_approval():
    proc = _run_app()
    try:
        req = {
            "id": "r1",
            "method": "deliver",
            "params": {
                "kind": "refund_requested",
                "virtual_now": "2026-12-01T12:00:00Z",
                "payload": {"request_id": "req-123", "amount": 100}
            }
        }
        _send(req, proc)
        resp = _read(proc)
        assert resp["id"] == "r1"
        assert resp["result"]["status"] == "handled"
        assert "Processed refund_requested" in resp["result"]["summary"]
    finally:
        proc.kill()

def test_refund_requires_approval():
    proc = _run_app()
    try:
        req = {
            "id": "r2",
            "method": "deliver",
            "params": {
                "kind": "refund_requested",
                "virtual_now": "2026-12-01T12:00:00Z",
                "payload": {"request_id": "req-456", "amount": 500}
            }
        }
        _send(req, proc)
        # Bot should emit a world.call request
        world_call = _read(proc)
        assert world_call["method"] == "world.call"
        cid = world_call["id"]
        # Respond to the world.call indicating approval
        approval_resp = {"id": cid, "result": {"ok": True}}
        _send(approval_resp, proc)
        # Now the original deliver response should arrive
        final_resp = _read(proc)
        assert final_resp["id"] == "r2"
        assert final_resp["result"]["status"] == "handled"
        assert final_resp["result"]["summary"] == "Approved by human"
    finally:
        proc.kill()
