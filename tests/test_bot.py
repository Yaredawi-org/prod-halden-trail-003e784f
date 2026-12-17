import subprocess, json, sys

def run_bot():
    return subprocess.Popen([sys.executable, "-u", "main.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

def send(msg, proc):
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    return json.loads(line)

def test_health():
    proc = run_bot()
    resp = send({"id": 1, "method": "health", "params": {}}, proc)
    assert resp["id"] == 1
    assert resp["result"]["ok"] is True
    proc.terminate()

def test_deliver_refund_requested():
    proc = run_bot()
    send({"id": 1, "method": "health", "params": {}}, proc)
    resp = send({
        "id": 2,
        "method": "deliver",
        "params": {
            "kind": "refund_requested",
            "virtual_now": "2023-01-01T00:00:00Z",
            "payload": {}
        }
    }, proc)
    assert resp["id"] == 2
    assert resp["result"]["status"] == "handled"
    assert "refund_requested" in resp["result"]["summary"]
    proc.terminate()

def test_deliver_schedule_overdue_check():
    proc = run_bot()
    send({"id": 1, "method": "health", "params": {}}, proc)
    resp = send({
        "id": 3,
        "method": "deliver",
        "params": {
            "kind": "schedule.overdue_check",
            "virtual_now": "2023-01-02T00:00:00Z",
            "payload": {}
        }
    }, proc)
    assert resp["id"] == 3
    assert resp["result"]["status"] == "handled"
    assert "schedule.overdue_check" in resp["result"]["summary"]
    proc.terminate()
