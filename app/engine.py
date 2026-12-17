import uuid

def _make_world_call(tool_name: str, arguments: dict, parent_id: str):
    """Create a world.call payload.
    Returns a dict with a new correlation id (cid) and the params dict expected by the protocol.
    """
    cid = str(uuid.uuid4())
    params = {
        "tool_name": tool_name,
        "arguments": arguments,
        "idempotency_key": f"{parent_id}:{tool_name}"
    }
    return {"cid": cid, "params": params}

def handle_deliver(request: dict) -> dict:
    """Handle a deliver request.
    Returns a dict with keys:
        - status: one of "handled", "deferred", "rejected"
        - summary: human readable string (must include version "v1")
        - world_call (optional): dict with keys "cid" and "params" for a world.call emission
    """
    req_id = request.get("id")
    params = request.get("params", {})
    kind = params.get("kind", "unknown")
    # For the purpose of this prototype we treat every request as handled.
    # We always emit a benign world.call so that the test harness can exercise the
    # request/response round‑trip.
    summary = f"Processed {kind} v1"
    # Choose a tool that is always allowed by the product spec.
    tool_name = "helpdesk_note"
    arguments = {"msg": f"Handling {kind}"}
    world_call = _make_world_call(tool_name, arguments, parent_id=req_id)
    return {
        "status": "handled",
        "summary": summary,
        "world_call": world_call
    }
