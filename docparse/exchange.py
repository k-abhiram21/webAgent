"""Private, per-window transport for manually exchanged OpenCode turns."""

import json
import os
import re
import sys
from pathlib import Path

from .coding import NATIVE, validate, validate_batch

TOOLS = {
    "list_documents": (set(), {"query": str}),
    "inspect_document": ({"path"}, {"path": str}),
    "read_document": ({"path"}, {"path": str, "pages": str, "mode": str}),
    "read_image": ({"path"}, {"path": str, "mode": str}),
    "search_documents": ({"paths", "query"}, {"paths": list, "query": str}),
    "extract_tables": ({"path"}, {"path": str, "pages": str}),
}
BLOCK = re.compile(
    r"""\\?<opencode:tool\s+name=["'](\w+)["']\s*\\?>(.*?)\\?</opencode:tool\\?>""",
    re.DOTALL,
)


def coding_json(raw, request, result):
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        if not request.get("interactive"):
            raise
        if "Invalid control character" in exc.msg and not re.search(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f]", raw
        ):
            # Accept only literal whitespace in a copied string. Never guess quotes or braces.
            data = json.loads(raw, strict=False)
            result["normalized"] = True
            return data
        raise ValueError(
            f"Invalid JSON on line {exc.lineno}, column {exc.colno}. Copy the complete code block or ask the chat to resend it."
        ) from exc


def parse_reply(request, text):
    text = text.strip()
    if not text or text == request["prompt"].strip():
        raise ValueError("Enter the reply, not the outgoing prompt.")
    result = {"id": request["id"]}
    if request.get("summary"):
        fence = re.fullmatch(
            r"```(?:markdown|md)?[ \t]*\r?\n(.*?)\r?\n```",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if fence:
            text = fence[1].strip()
        if text in (request["prompt"].strip(), (request.get("full") or "").strip()):
            raise ValueError("Paste the summary, not the outgoing request.")
        if "<opencode:" in text.lower() or "</opencode:" in text.lower():
            raise ValueError(
                "A checkpoint cannot run tools. Return only the Markdown summary."
            )
        if not re.search(
            r"^## Objective\s*$",
            text,
            re.MULTILINE,
        ):
            raise ValueError(
                "Use the requested OpenCode summary headings, including ## Objective."
            )
        return {**result, "text": text}
    if "<opencode:" not in text.lower() and "</opencode:" not in text.lower():
        return {**result, "text": text}
    fenced = re.fullmatch(r"```(?:xml|html|text|json)?\s*\n(.*?)\n```", text, re.DOTALL)
    body = fenced[1].strip() if fenced else text
    batch = re.fullmatch(r"<opencode:tools>(.*?)</opencode:tools>", body, re.DOTALL)
    if batch and request.get("project"):
        calls = coding_json(batch[1], request, result)
        validate_batch(request, calls)
        return {**result, "calls": calls}
    m = BLOCK.fullmatch(body)
    if request.get("project"):
        if not m or m[1] not in NATIVE or m[1] not in request["tools"]:
            raise ValueError("Expected one available OpenCode coding tool block.")
        args = coding_json(m[2], request, result)
        validate(request["project"], m[1], args)
        return {**result, "tool": m[1], "args": args}
    if (
        not m
        or not m[1].startswith("docparse_")
        or m[1] not in request["tools"]
        or m[1][9:] not in TOOLS
    ):
        raise ValueError(
            "Only one complete DocParse tool block is allowed. Remove surrounding prose."
        )
    name = m[1][9:]
    # Markdown copies can escape angle brackets and add hard line breaks.
    # Trim only breaks around the object. Never unescape JSON string contents.
    body = re.sub(r"^\s*\\[ \t]*\r?\n|\\[ \t]*\r?\n\s*$", "", m[2])
    args = json.loads(body)
    required, types = TOOLS[name]
    if name != "inspect_document":
        types = {**types, "offset": int}
    if (
        not isinstance(args, dict)
        or not required <= args.keys()
        or any(type(v) is not types.get(k) for k, v in args.items())
    ):
        raise ValueError(f"Check {name} arguments. Expected: {', '.join(types)}")
    if "paths" in args and not (
        1 <= len(args["paths"]) <= 10 and all(isinstance(p, str) for p in args["paths"])
    ):
        raise ValueError("Use a list of 1–10 document paths.")
    if args.get("offset", 0) < 0 or args.get("mode", "auto") not in (
        "auto",
        "text",
        "layout",
        "advanced",
        "ocr",
        "vision",
        "glm",
        "gemma",
    ):
        raise ValueError("Invalid offset or mode.")
    return {**result, "tool": m[1], "args": args}


def submit(folder, request, text):
    result = parse_reply(request, text)
    key = request["id"]
    if not (folder / f"{key}.request").exists():
        raise ValueError("This request is no longer active.")
    tmp = folder / f"{key}.tmp"
    tmp.write_text(json.dumps(result))
    try:
        os.link(tmp, folder / f"{key}.reply")
    finally:
        tmp.unlink()


def setup(folder, root, coding=False, *, interactive=False, context=128000):
    provider = Path(__file__).with_name("relay") / "provider.mjs"
    server = {
        "type": "local",
        "command": [sys.executable, "-m", "docparse", "--mcp", "--root", str(root)],
        "codemode": False,
    }
    config = {
        "provider": {
            "webagent": {
                "npm": provider.as_uri(),
                "name": "WebAgent",
                "models": {"relay": {"name": "Manual Relay"}},
            }
        },
        "agents": {
            "notes": {
                "description": "Manual document assistant",
                "permissions": [
                    {"action": "*", "resource": "*", "effect": "deny"},
                    {"action": "docparse_*", "resource": "*", "effect": "allow"},
                ],
            }
        },
        "mcp": {"servers": {"docparse": server}},
    }
    if coding:
        del config["mcp"]
        config["agents"] = {
            "webagent-code": {
                "description": "Reviewed coding relay",
                "permissions": [{"action": "*", "resource": "*", "effect": "deny"}]
                + [
                    {"action": name, "resource": "*", "effect": "allow"}
                    for name in NATIVE
                ],
            }
        }
        if interactive:
            config.update(default_agent="webagent-code", model="webagent/relay")
            agent = config["agents"]["webagent-code"]
            agent["model"] = config["model"]
            models = config["provider"]["webagent"]["models"]
            models["relay"]["limit"] = {
                "context": context,
                "output": min(context // 4, 8192),
            }
            models["checkpoint"] = {
                "name": "WebAgent summary",
                "limit": models["relay"]["limit"],
            }
            config["compaction"] = {
                "auto": True,
                "background": False,
                "buffer": "25%",
                "keep": {"tokens": min(2048, context // 8)},
            }
            config["agents"]["compaction"] = {"model": "webagent/checkpoint"}
            for rule in agent["permissions"]:
                if rule["action"] in {"write", "edit", "shell"}:
                    rule["effect"] = "ask"
    (folder / "opencode.json").write_text(json.dumps(config))


def command(question, session, coding=False):
    args = [
        "run",
        "--standalone",
        "--format",
        "json",
        "--agent",
        "webagent-code" if coding else "notes",
        "-m",
        "webagent/relay",
    ]
    args += (
        ["--session", session]
        if session
        else ["--title", "Coding relay" if coding else "Document study"]
    )
    return args + ["--", question]
