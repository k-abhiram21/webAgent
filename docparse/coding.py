"""Review native OpenCode requests. Execution belongs exclusively to OpenCode."""

import json
from difflib import unified_diff
from pathlib import Path

NATIVE = {
    "read": ({"path"}, {"path": str, "offset": int, "limit": int}),
    "write": ({"path", "content"}, {"path": str, "content": str}),
    "edit": (
        {"path", "oldString", "newString"},
        {"path": str, "oldString": str, "newString": str, "replaceAll": bool},
    ),
    "glob": ({"pattern"}, {"pattern": str, "path": str, "limit": int, "hidden": bool}),
    "grep": (
        {"pattern"},
        {
            "pattern": str,
            "path": str,
            "include": str,
            "literal": bool,
            "caseSensitive": bool,
            "limit": int,
        },
    ),
    "shell": ({"command"}, {"command": str, "timeout": int}),
}
MUTATIONS = {"write", "edit", "shell"}


def validate(root, name, args):
    required, types = NATIVE[name]
    if (
        not isinstance(args, dict)
        or not required <= args.keys()
        or any(type(v) is not types.get(k) for k, v in args.items())
    ):
        raise ValueError(f"Check {name} arguments. Expected: {', '.join(types)}")
    for key, value in args.items():
        if isinstance(value, str):
            try:
                value.encode()
            except UnicodeError as exc:
                raise ValueError("Invalid Unicode in tool arguments.") from exc
            if "\0" in value or (
                key in required - {"content", "newString"} and not value.strip()
            ):
                raise ValueError(f"Invalid {key}.")
    if (
        any(args.get(k, 1) < 1 for k in ("offset", "limit", "timeout"))
        or args.get("timeout", 0) > 120000
    ):
        raise ValueError("Use positive offsets, limits and timeouts up to 120000 ms.")
    for k in ("include", "pattern") if name == "glob" else ("include",):
        val = args.get(k, "")
        if val.startswith(("/", "~")) or ".." in val or "\\" in val:
            raise ValueError("Use project-relative glob patterns.")
    if "path" not in args:
        return
    path = Path(args["path"])
    if (
        path.is_absolute()
        or ".." in path.parts
        or args["path"].startswith("~")
        or any(ord(c) < 32 or c == "\\" for c in args["path"])
    ):
        raise ValueError("Use a relative path inside the selected project.")
    dest = Path(root)
    for part in path.parts:
        dest = dest / part
        if dest.is_symlink():
            raise ValueError("Symlink paths are not supported.")
    if name in MUTATIONS:
        if not path.parts or any(
            p in (".git", ".opencode", "opencode.json", "opencode.jsonc")
            for p in path.parts
        ):
            raise ValueError(
                "Choose a source file outside Git and OpenCode configuration."
            )
        if dest.exists() and (not dest.is_file() or dest.stat().st_nlink != 1):
            raise ValueError("Choose a regular project file without hard links.")


def preview(root, name, args):
    if name == "shell":
        return (
            "Runs with your account permissions, including access outside the project.\n\n"
            + args["command"]
            + "\n\n"
            + json.dumps(args, ensure_ascii=True)
        )
    path = Path(root) / args["path"]
    if path.exists() and path.stat().st_size > 1_000_000:
        raise ValueError("Review supports files up to 1 MB.")
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    if name == "write":
        after = args["content"]
    else:
        old = args["oldString"]
        if old not in before or (not args.get("replaceAll") and before.count(old) != 1):
            raise ValueError(
                "Edit needs an exact, unique match or replaceAll. Read the file again."
            )
        if (
            len(before) + before.count(old) * (len(args["newString"]) - len(old))
            > 2_000_000
        ):
            raise ValueError("Edit too large to review.")
        after = before.replace(old, args["newString"])
    diff = unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=args["path"] if path.exists() else "/dev/null",
        tofile=args["path"],
        lineterm="",
    )
    return (
        "\n".join(diff)
        + "\n\nExact arguments\n"
        + json.dumps(args, ensure_ascii=True, indent=2)
    )
