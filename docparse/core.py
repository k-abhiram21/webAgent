"""Local extraction. One record per page, slide, sheet or unpaginated document."""

import contextlib
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

TEXT = set(
    [
        "txt",
        "md",
        "rst",
        "html",
        "css",
        "js",
        "ts",
        "py",
        "java",
        "json",
        "yaml",
        "yml",
        "log",
        "xml",
        "sql",
        "tex",
    ]
)
IMAGES = set(["png", "jpg", "jpeg", "bmp", "webp", "tif", "tiff"])
FORMATS = TEXT | IMAGES | set(["pdf", "doc", "docx", "pptx", "xlsx", "csv", "tsv"])
CACHE = Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")) / "webagent-docparse"


def database():
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(CACHE / "pages.sqlite", timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS pages (id TEXT PRIMARY KEY, data TEXT)")
    return db


def clear_cache():
    with database() as db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("DELETE FROM pages")
    db.close()


def pages(spec, count):
    if not spec.strip():
        return list(range(1, count + 1))
    result = set()
    for part in spec.split(","):
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", part.strip())
        if not match:
            raise ValueError("Use page numbers like 1,3-5")
        a, b = int(match[1]), int(match[2] or match[1])
        if not 1 <= a <= b <= count:
            raise ValueError(f"Choose pages within 1–{count}")
        result.update(range(a, b + 1))
    return sorted(result)


def table(rows):
    rows = [
        [
            str(x if x is not None else "").replace("|", r"\|").replace("\n", " ")
            for x in row
        ]
        for row in rows
    ]
    if not rows or not rows[0]:
        return ""
    width = max(map(len, rows))
    rows.insert(1, ["---"] * width)
    return "\n".join(
        "| " + " | ".join(r + [""] * (width - len(r))) + " |" for r in rows
    )


def ocr(im, *, block=False):
    data = io.BytesIO()
    im = ImageOps.exif_transpose(im)
    if "A" in im.getbands():
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    im = im.convert("L")
    if im.resize((1, 1)).getpixel((0, 0)) < 110:
        im = ImageOps.invert(im)
    im.save(data, "PNG")
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder) / "output"
        p = subprocess.run(
            [
                "tesseract",
                "stdin",
                str(base),
                "-l",
                "eng",
                *(["--psm", "6"] if block else []),
                "txt",
                "tsv",
            ],
            input=data.getvalue(),
            capture_output=True,
            env=dict(os.environ, OMP_THREAD_LIMIT="1"),
            timeout=90,
        )
        if p.returncode:
            raise ValueError(p.stderr.decode(errors="replace")[:300])
        with base.with_suffix(".tsv").open(encoding="utf8") as f:
            scores = [
                float(r["conf"])
                for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
                if float(r["conf"]) >= 0
            ]
        confidence = sum(scores) / max(len(scores), 1)
        return base.with_suffix(".txt").read_text().strip(), (
            "OCR · low confidence" if confidence < 70 else "OCR"
        )


def pdf_page(page, mode):
    import pymupdf as fitz

    text = page.get_text(sort=True).strip()
    low = sum(c.isalnum() for c in text) < 35 or text.count("�") > max(
        2, len(text) // 50
    )
    if mode == "smart":
        from .smart import analyze

        return analyze(page, text, low, ocr)
    if mode == "ocr" or (low and mode == "fast"):
        pix = page.get_pixmap(
            matrix=fitz.Matrix(
                *(2 * [min(3, 3500 / max(page.rect.width, page.rect.height))])
            ),
            colorspace=fitz.csGRAY,
        )
        scan, method = ocr(Image.frombytes("L", (pix.width, pix.height), pix.samples))
        if scan or mode == "ocr":
            return scan, method
    if mode == "advanced":
        with contextlib.redirect_stdout(sys.stderr):
            import pymupdf4llm

            return pymupdf4llm.to_markdown(
                page.parent, pages=[page.number], show_progress=False
            ), "advanced"
    if mode == "layout":
        tables = page.find_tables().tables
        blocks = [(t.bbox[1], t.to_markdown()) for t in tables]
        for x, y, r, b, s, *_ in page.get_text("blocks"):
            if not any(
                fitz.Point((x + r) / 2, (y + b) / 2) in fitz.Rect(t.bbox)
                for t in tables
            ):
                blocks.append((y, s.strip()))
        if blocks:
            text = "\n\n".join(s for _, s in sorted(blocks))
    return text, mode if mode == "layout" else "text"


def office(path, ext):
    if ext == "doc":
        import shutil

        config = (
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "docparse/soffice.path"
        )
        exe = shutil.which("soffice") or (
            config.read_text().strip() if config.exists() else None
        )
        if not exe:
            raise ValueError("Install LibreOffice to read legacy .doc files.")
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            subprocess.run(
                [
                    exe,
                    "-env:UserInstallation=" + (dest / "profile").as_uri(),
                    "--headless",
                    "--convert-to",
                    "txt:Text (encoded):UTF8",
                    "--outdir",
                    folder,
                    str(path.resolve()),
                ],
                check=True,
                capture_output=True,
                timeout=60,
            )
            output = dest / (path.stem + ".txt")
            if not output.exists():
                raise ValueError("LibreOffice could not convert this Word document.")
            yield "Document", output.read_text(encoding="utf-8-sig")
    elif ext == "docx":
        from docx import Document

        d = Document(path)
        yield (
            "Document",
            "\n\n".join(
                table([[c.text for c in r.cells] for r in x.rows])
                if hasattr(x, "rows")
                else x.text
                for x in d.iter_inner_content()
            ),
        )
    elif ext == "pptx":
        from pptx import Presentation

        for i, s in enumerate(Presentation(path).slides, 1):
            yield (
                f"Slide {i}",
                "\n\n".join(
                    table([[c.text for c in r.cells] for r in x.table.rows])
                    if x.has_table
                    else getattr(x, "text", "")
                    for x in sorted(s.shapes, key=lambda x: (x.top or 0, x.left or 0))
                ),
            )
    elif ext == "xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            for s in wb:
                yield f"Sheet {s.title}", table(s.values)
        finally:
            wb.close()
    else:
        t = path.read_text(encoding="utf-8-sig")
        if ext in ("csv", "tsv"):
            t = table(
                csv.reader(io.StringIO(t), delimiter="," if ext == "csv" else "\t")
            )
        yield "Document", t


def extract(path, spec="", mode="auto", private=False, progress=None, *, on_count=None):
    path = Path(path).expanduser().resolve()
    ext = path.suffix[1:].lower()
    if ext not in FORMATS:
        raise ValueError(f"Unsupported format: {ext}")
    if not path.is_file():
        raise ValueError(f"File missing: {path.name}")
    if mode == "glm":
        mode = "vision"
    if mode == "auto" and ext == "pdf":
        mode = "smart"
    if mode not in (
        "ocr",
        "auto",
        "smart",
        "fast",
        "layout",
        "text",
        "advanced",
        "vision",
        "gemma",
    ):
        raise ValueError("Unknown mode")
    vision_key = ""
    is_vision = mode in ("vision", "gemma")
    if is_vision:
        from . import vision

        if ext not in IMAGES | {"pdf"}:
            raise ValueError("Vision supports images and PDF pages")
        if ext == "pdf" and not spec.strip():
            raise ValueError("Select PDF pages for vision with --pages")
        root, name = vision.settings("gemma") if mode == "gemma" else vision.settings()
        prompt = vision.GLM_PROMPT if name == vision.GLM_MODEL else vision.PROMPT
        vision_key = f":{root}:{name}:{prompt}:"
    if not private:
        with path.open("rb") as f:
            key = (
                "v2:"
                + hashlib.file_digest(f, "sha256").hexdigest()
                + ":"
                + ext
                + ":"
                + mode
                + vision_key
            )
    db = None if private else database()
    items = []
    stack = contextlib.ExitStack()
    port = None

    def visualize(image):
        nonlocal port
        if port is None:
            port = stack.enter_context(vision.local_server(root, name))
        return vision.describe(port, name, image)

    def add(i, label, reader):
        if progress:
            progress(label)
        hit = (
            db.execute("SELECT data FROM pages WHERE id=?", (key + str(i),)).fetchone()
            if db
            else None
        )
        if hit:
            item = json.loads(hit[0])
        else:
            text, method, *quality = reader()
            item = dict(number=i, label=label, method=method, text=text.strip())
            if quality:
                item["quality"] = quality[0]
            if db and not any(
                "OCR failed" in f for f in item.get("quality", {}).get("flags", [])
            ):
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO pages VALUES (?,?)",
                        (key + str(i), json.dumps(item)),
                    )
        items.append(item)
        if on_count:
            on_count(len(items), len(ids))

    try:
        if ext == "pdf":
            import pymupdf

            with pymupdf.open(path) as doc:
                if doc.needs_pass:
                    raise ValueError("PDF is password protected")
                ids = pages(spec, len(doc))
                for i in ids:
                    add(
                        i,
                        f"Page {i}",
                        lambda: (
                            visualize(vision.raster(doc[i - 1]))
                            if is_vision
                            else pdf_page(doc[i - 1], mode)
                        ),
                    )
        elif ext in IMAGES:
            with Image.open(path) as im:
                ids = pages(spec, getattr(im, "n_frames", 1))
                for i in ids:
                    im.seek(i - 1)
                    add(
                        i,
                        f"Image {i}",
                        lambda: visualize(im) if is_vision else ocr(im),
                    )
        else:
            raw = list(office(path, ext))
            ids = pages(spec, len(raw))
            for i in ids:
                add(i, raw[i - 1][0], lambda: (raw[i - 1][1], "text"))
    finally:
        stack.close()
        if db:
            db.close()
    return dict(source=path.name, parts=items)


def section_text(part):
    text = part["text"]
    for name, graph in part.get("diagrams", {}).items():
        text += f"\n\n[Reviewed diagram · {name} · Tadpole DGM]\n{graph}\n[End diagram]"
    return text.strip() if part.get("diagrams") else text


def select(doc, spec="", query=""):
    ids = pages(spec, len(doc["parts"]))
    return dict(
        source=doc["source"],
        parts=[
            doc["parts"][i - 1]
            for i in ids
            if " ".join(query.casefold().split())
            in " ".join(section_text(doc["parts"][i - 1]).casefold().split())
        ],
    )


def render(docs, fmt="markdown"):
    if fmt == "json":
        return json.dumps(docs, ensure_ascii=False, indent=2)
    lines = []
    for doc in docs:
        if not doc["parts"]:
            continue
        md = fmt == "markdown"
        lines.append(("# " if md else "") + doc["source"])
        for part in doc["parts"]:
            lines.append(
                ("## " if md else "")
                + part["label"]
                + (
                    " · " + part["method"]
                    if part["method"].startswith(("OCR", "AI vision"))
                    else ""
                )
            )
            lines.append(section_text(part) or "[No readable text detected]")
    if fmt == "compact":
        return "\n".join(
            " ".join(s.split()) for s in "\n".join(lines).splitlines() if s.strip()
        )
    return "\n\n".join(lines)
