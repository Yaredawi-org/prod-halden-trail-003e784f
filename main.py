import sys, json

def read_messages():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            continue

def write_message(msg):
    sys.stdout.write(json.dumps(msg))
    sys.stdout.write("\n")
    sys.stdout.flush()

def handle_health(req):
    return {"id": req["id"], "result": {"ok": True}}

def handle_deliver(req):
    params = req.get("params", {})
    kind = params.get("kind", "unknown")
    summary = f"Processed {kind} v1"
    return {"id": req["id"], "result": {"status": "handled", "summary": summary}}

def main():
    for msg in read_messages():
        method = msg.get("method")
        if method == "health":
            resp = handle_health(msg)
        elif method == "deliver":
            resp = handle_deliver(msg)
        else:
            resp = {"id": msg.get("id"), "error": {"code": -32601, "message": "Method not found"}}
        write_message(resp)

if __name__ == "__main__":
    main()
