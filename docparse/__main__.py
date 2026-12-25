import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def copy_text(text):
    if shutil.which("wl-copy"):
        subprocess.run(["wl-copy"], input=text.encode(), check=True)
    elif shutil.which("xclip"):
        subprocess.run(
            ["xclip", "-selection", "clipboard"], input=text.encode(), check=True
        )
    else:
        raise ValueError("Install wl-clipboard or xclip")


def main():
    # MuPDF captures its output destination on first import. stdout is reserved
    # for JSON-RPC in MCP mode, and for the requested document in CLI mode.
    os.environ["PYMUPDF_MESSAGE"] = "fd:2"
    p = argparse.ArgumentParser(
        description="Extract local documents. Without files, open the desktop app."
    )
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--pages", default="", help="1-based ranges like 2,5-7")
    p.add_argument("--search", default="", help="Only matching sections")
    p.add_argument(
        "--mode",
        choices=[
            "auto",
            "smart",
            "fast",
            "layout",
            "advanced",
            "text",
            "ocr",
            "vision",
            "glm",
            "gemma",
        ],
        default="auto",
    )
    p.add_argument(
        "--format", choices=["markdown", "text", "compact", "json"], default="markdown"
    )
    p.add_argument(
        "--report", action="store_true", help="Print Smart PDF quality report to stderr"
    )
    p.add_argument(
        "--vision-pages",
        help="Append local vision to selected Smart PDF pages, e.g. 3,95-97",
    )
    p.add_argument(
        "--vision-engine",
        choices=["glm", "gemma"],
        default="glm",
        help="Model for --vision-pages (default GLM-OCR)",
    )
    p.add_argument("--output", "-o", type=Path)
    for flag in ["copy", "private", "clear-cache", "gui", "merge", "mcp"]:
        p.add_argument("--" + flag, action="store_true")
    p.add_argument(
        "--root", action="append", type=Path, help="Allowed MCP directory (repeatable)"
    )
    p.add_argument(
        "--doctor",
        action="store_true",
        help="Check local installation without launching apps",
    )
    a = p.parse_args()
    if a.doctor:
        if len(sys.argv) != 2:
            p.error("Run --doctor on its own")
        from .doctor import doctor

        return doctor()

    from .core import clear_cache, extract, render, select
    from .smart import report, supplement

    if a.clear_cache:
        return clear_cache()
    if a.mcp:
        from .server import serve

        return serve(a.root or [Path.cwd()])
    if a.gui or not a.files:
        from .gui import launch

        return launch(a.files, a.private)
    try:
        docs = []
        for path in a.files:
            if (a.report or a.vision_pages is not None) and (
                a.mode not in ("auto", "smart") or path.suffix.lower() != ".pdf"
            ):
                p.error("Report and vision supplements require Smart PDF extraction")
            doc = extract(path, a.pages, a.mode, a.private)
            if a.vision_pages is not None:
                from .core import pages

                available = {part["number"] for part in doc["parts"]}
                if (
                    not a.vision_pages.strip()
                    or not set(pages(a.vision_pages, max(available))) <= available
                ):
                    p.error("Select vision pages within the requested PDF pages")
                supplement(
                    doc,
                    extract(path, a.vision_pages, a.vision_engine, a.private),
                    a.vision_engine,
                )
            if a.report:
                print(report(doc), file=sys.stderr)
            docs.append(select(doc, query=a.search))
        if not any(d["parts"] for d in docs):
            p.error("No matching sections")
        text = render(docs, a.format)
        if a.output:
            with a.output.open("x", encoding="utf8") as f:
                f.write(text)
        if a.copy:
            if len(text) > 10000:
                print(
                    "Long paste: ChatGPT may convert this to an attachment.",
                    file=sys.stderr,
                )
            copy_text(text)
        if not (a.copy or a.output):
            print(text)
    except Exception as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
