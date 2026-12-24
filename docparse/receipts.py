"""Short local status messages from OpenCode events, never model prose."""


def tool_receipt(part):
    name = part.get("tool", "Tool")
    state = part.get("state") or {}
    status = state.get("status")
    if status in {"pending", "running"}:
        return None
    if status != "completed":
        return f"{name} failed · Check the result before continuing", True
    args = state.get("input") or {}
    meta = (state.get("metadata") or {}).get("metadata") or {}
    if name in ("write", "edit"):
        verb = "File written" if name == "write" else "File edited"
        return f"{verb} · {args.get('path', '')}", False
    if name == "glob" and isinstance(meta.get("count"), int):
        count = meta["count"]
        return f"File search · {count} {'match' if count == 1 else 'matches'}", False
    if name == "shell":
        code = meta.get("exit")
        if code is not None:
            return f"Command exited with code {code}", code != 0
        return "Command reported a result · Check its status", False
    return (
        f"{name.removeprefix('docparse_').replace('_', ' ').capitalize()} completed",
        False,
    )
