"""Mixed PDF extraction. Only PIL images ever cross thread boundaries."""

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

from PIL import Image


def recognize(image, ocr, **options):
    try:
        return ocr(image, **options)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return "", f"OCR failed: {str(exc)[:120]}"


def analyze(page, native, low, ocr):
    import pymupdf as pdf

    bounds = page.rect * page.derotation_matrix
    regions = []
    flags = []
    for image in page.get_image_info():
        box = pdf.Rect(image["bbox"]) & bounds
        if box.is_empty or box in regions:
            continue
        if min(box.width, box.height) < 8:
            flags.append("Tiny image skipped")
            continue
        regions.append(box)

    def raster(box, zoom=4):
        scale = min(zoom, 3000 / max(box.width, box.height))
        pix = page.get_pixmap(
            matrix=pdf.Matrix(scale, scale),
            clip=box * page.rotation_matrix,
            colorspace=pdf.csGRAY,
        )
        return Image.frombytes("L", (pix.width, pix.height), pix.samples)

    quality = {"images": len(regions), "read": 0, "flags": flags}
    if not regions and not low:
        return native, "text", quality
    if low and (not regions or (len(regions) == 1 and not native.strip())):
        scan, method = recognize(raster(bounds), ocr)
        if not scan or method != "OCR":
            flags.append(method if method != "OCR" else "No readable text")
        if scan and regions:
            quality["read"] = 1
        return scan or native, method, quality

    blocks = [
        (y, x, s.strip()) for x, y, _, _, s, *_ in page.get_text("blocks") if s.strip()
    ]
    body = " ".join(
        s for y, x, s in blocks if bounds.height * 0.08 < y < bounds.height * 0.91
    )
    if sum(c.isalnum() for c in body) < 35:
        flags.append("Little native body text")

    def normalize(s):
        return re.sub(r"\W+", "", s.casefold())

    original = normalize(native)
    # Bound memory on slides containing many large raster tiles.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for start in range(0, len(regions), 3):
            jobs = [
                (box, pool.submit(recognize, raster(box), ocr))
                for box in regions[start : start + 3]
            ]
            for index, (box, job) in enumerate(jobs, start + 1):
                scan, method = job.result()
                if (
                    re.search(r"(?i)\b(algorithm|procedure|function)\s+.{1,40}\(", scan)
                    or scan.count(":=") >= 2
                ):
                    flags.append(f"Image {index}: verify code and operators")
                    code, status = recognize(raster(box, 3), ocr, block=True)
                    if len(code) >= len(scan) * 0.7 and status == "OCR":
                        scan, method = code, status
                key = normalize(scan)
                if method != "OCR":
                    flags.append(f"Image {index}: {method}")
                if len(key) < 20:
                    flags.append(f"Image {index}: few readable characters")
                if not key:
                    continue
                quality["read"] += 1
                if key in original and len(key) >= 12:
                    continue
                blocks.append((box.y0, box.x0, f"[Image {index} · {method}]\n{scan}"))
    return "\n\n".join(s for _, _, s in sorted(blocks)), "text + OCR", quality


def priority_pages(doc, engine="vision"):
    """Page numbers for manual review. Never automatically run inference."""
    return [
        str(p["number"])
        for p in doc["parts"]
        if engine not in p.get("vision_engines", [])
        and any(
            token in issue
            for issue in p.get("quality", {}).get("flags", [])
            for token in (
                "verify code",
                "Little native",
                "OCR failed",
                "No readable text",
            )
        )
    ]


def report(doc):
    parts = doc["parts"]
    images = read = visual = 0
    rows = []
    for p in parts:
        q = p.get("quality", {})
        images += q.get("images", 0)
        read += q.get("read", 0)
        visual += bool(q.get("images"))
        issues = list(q.get("flags", []))
        if p.get("vision_engines"):
            issues.insert(
                0,
                "Added "
                + ", ".join(
                    "Gemma" if e == "gemma" else "GLM-OCR" for e in p["vision_engines"]
                ),
            )
        if not p["text"] and not issues:
            issues.append("No readable text")
        if q.get("images") or issues:
            rows.append(
                f"{p['label']} · {q.get('read', 0)}/{q.get('images', 0)} images with text · "
                + (", ".join(issues) or "Check visual details")
            )
    priorities = priority_pages(doc)
    return "\n".join(
        [
            doc["source"],
            f"{len(parts)} sections · {visual} with images · {read}/{images} images yielded OCR text",
            "OCR may misread code and cannot reliably describe diagrams. Check the original.",
            *(
                [
                    "Review first (code, sparse body or OCR failure) · "
                    + ", ".join(priorities)
                ]
                if priorities
                else []
            ),
            *rows,
        ]
    )


def supplement(doc, result, engine="vision"):
    """Keep OCR and native text intact when adding a model transcription."""
    if engine == "glm":
        engine = "vision"
    by_number = {p["number"]: p for p in result["parts"]}
    for part in doc["parts"]:
        if part["number"] in by_number:
            extra = by_number[part["number"]]
            if engine in part.get("vision_engines", []):
                continue
            part.setdefault("vision_engines", []).append(engine)
            part["text"] = (
                part["text"] + "\n\n[" + extra["method"] + "]\n" + extra["text"]
            )
