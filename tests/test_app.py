import subprocess
import json
import sys
import time

def _start_process():
    # Start the application as a subprocess with pipes for stdin/stdout.
    proc = subprocess.Popen(
        [sys.executable, "-m", "app"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    return proc

def _send_request(proc, request):
    line = json.dumps(request)
    proc.stdin.write(line + "\n")
    proc.stdin.flush()

def _read_response(proc):
    resp_line = proc.stdout.readline()
    if not resp_line:
        raise RuntimeError("No response from subprocess")
    return json.loads(resp_line)

def test_health():
    proc = _start_process()
    try:
        req = {"id": "test-health-1", "method": "health", "params": {}}
        _send_request(proc, req)
        resp = _read_response(proc)
        assert resp["id"] == req["id"]
        assert resp["result"]["ok"] is True
    finally:
        proc.terminate()
        proc.wait()

def _run_deliver_test(kind):
    proc = _start_process()
    try:
        deliver_req = {
            "id": f"deliver-{kind}-1",
            "method": "deliver",
            "params": {
                "kind": kind,
                "virtual_now": "2024-01-01T00:00:00Z",
                "payload": {}
            }
        }
        _send_request(proc, deliver_req)
        # The first response should be the world.call request
        world_call = _read_response(proc)
        assert world_call["method"] == "world.call"
        assert world_call["params"]["tool_name"] == "helpdesk_note"
        # Respond to the world.call with an ok result
        world_resp = {
            "id": world_call["id"],
            "result": {"ok": True}
        }
        _send_request(proc, world_resp)
        # Now read the final deliver response
        final_resp = _read_response(proc)
        assert final_resp["id"] == deliver_req["id"]
        result = final_resp["result"]
        assert result["status"] == "handled"
        assert kind in result["summary"]
        assert "v1" in result["summary"]
    finally:
        proc.terminate()
        proc.wait()

def test_deliver_schedule_overdue_check():
    _run_deliver_test("schedule.overdue_check")

def test_deliver_refund_requested():
    _run_deliver_test("refund_requested")
