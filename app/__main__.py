import sys, json, uuid
from .engine import handle_deliver

def write_response(resp):
    sys.stdout.write(json.dumps(resp) + "\n")
    sys.stdout.flush()

def main():
    while True:
        line = sys.stdin.readline()
        if not line:
            break  # EOF
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = req.get("method")
        req_id = req.get("id")
        if method == "health":
            write_response({"id": req_id, "result": {"ok": True}})
        elif method == "deliver":
            # Process deliver request
            result = handle_deliver(req)
            # result is a dict with keys: status, summary, optional world_call
            world_call = result.get("world_call")
            if world_call:
                # Emit world.call request
                write_response({"id": world_call["cid"], "method": "world.call", "params": world_call["params"]})
                # Wait for response to the world.call
                resp_line = sys.stdin.readline()
                # We ignore the content; just consume it to keep the protocol flowing
            # Finally respond to the original deliver request
            write_response({
                "id": req_id,
                "result": {
                    "status": result["status"],
                    "summary": result["summary"]
                }
            })
        else:
            # Unknown method – respond with error
            write_response({"id": req_id, "error": {"code": -32601, "message": "Method not found"}})

if __name__ == "__main__":
    main()
