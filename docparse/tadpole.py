"""Local diagram extraction. DGM is data, never evaluated as code or markup."""

import base64
from dataclasses import dataclass
import io
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
from http.client import HTTPConnection
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageOps

from .core import IMAGES

MODEL = "tadpole-0.8b-Q4_K_M.gguf"
PROJECTOR = "mmproj-tadpole-0.8b-f16.gguf"


@dataclass
class Graph:
    nodes: dict
    edges: list


def parse(text):
    nodes, edges = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        fields = line.strip().split(maxsplit=3)
        if not fields or fields[0] in ("diagram", "group", "attr", "method", "note"):
            continue
        if len(fields) < 3 or fields[0] not in ("node", "edge"):
            raise ValueError(f"Line {number} needs a node or edge declaration.")
        _, a, b, *rest = fields
        label = ""
        if rest:
            match = re.search(r'"((?:[^"\\]|\\.)*)"', rest[0])
            if match:
                label = match[1].replace(r"\n", " ").replace(r"\"", '"')
        if fields[0] == "node":
            if a in nodes:
                raise ValueError(f"Repeated node ID {a}")
            nodes[a] = (b, label or b)
        else:
            arrow = not rest or rest[0].split()[0] not in (
                "line",
                "undirected",
                "association",
            )
            edges.append((a, b, arrow, label, "style=dashed" in line.split()))
    if not nodes or len(nodes) > 64 or len(edges) > 150:
        raise ValueError("No usable graph or too many elements. Try a smaller diagram.")
    for a, b, *_ in edges:
        if a not in nodes or b not in nodes:
            raise ValueError(f"Unknown endpoint in {a} → {b}")
    return Graph(nodes, edges)


def regions(path, n):
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pymupdf as pdf

        with pdf.open(path) as doc:
            page = doc[n - 1]
            result = {"Whole page": None}
            for i, item in enumerate(page.get_image_info(), 1):
                rect = pdf.Rect(item["bbox"]) * page.rotation_matrix & page.rect
                if min(rect.width, rect.height) >= 12:
                    result[f"Image {i} · {int(rect.width)} × {int(rect.height)} pt"] = (
                        tuple(rect)
                    )
            return result
    if ext in (".docx", ".pptx"):
        with ZipFile(path) as z:
            names = [
                k
                for k in z.namelist()
                if k.startswith(("word/media/", "ppt/media/"))
                and k.split(".")[-1].lower() in IMAGES
            ]
            if ext == ".pptx":
                from pptx import Presentation
                from pptx.opc.constants import RELATIONSHIP_TYPE as RT

                slide = Presentation(path).slides[n - 1]
                refs = {
                    str(r.target_part.partname).lstrip("/")
                    for r in slide.part.rels.values()
                    if not r.is_external and r.reltype == RT.IMAGE
                }
                names = [x for x in names if x in refs]
            return {Path(k).name: k for k in names}
    if ext[1:] in IMAGES:
        return {"Image": None}
    raise ValueError("Choose a PDF, image, DOCX or PPTX.")


def source_png(path, n, region):
    if path.suffix.lower() == ".pdf":
        import pymupdf as pdf

        with pdf.open(path) as doc:
            p = doc[n - 1]
            z = min(3, 2000 / max(p.rect.width, p.rect.height))
            return p.get_pixmap(matrix=pdf.Matrix(z, z), clip=region).tobytes("png")
    if isinstance(region, str):
        with ZipFile(path) as z:
            if z.getinfo(region).file_size > 64000000:
                raise ValueError("Embedded image too large")
            data = io.BytesIO(z.read(region))
    else:
        data = path
    with Image.open(data) as im:
        if data == path:
            im.seek(n - 1)
        im.thumbnail((2000, 2000))
        rgba = ImageOps.exif_transpose(im).convert("RGBA")
        rgb = Image.new("RGB", rgba.size, "white")
        rgb.paste(rgba, mask=rgba.getchannel("A"))
        out = io.BytesIO()
        rgb.save(out, "PNG")
        return out.getvalue()


def extract_graph(png, cancel):
    root = (
        Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share"))
        / "webagent/tadpole"
    )
    if not all((root / f).is_file() for f in (MODEL, PROJECTOR)):
        raise ValueError(f"Install Tadpole Q4 and its projector in {root}")
    binary = Path(
        os.getenv("WEBAGENT_LLAMA_SERVER")
        or shutil.which("llama-server")
        or "/usr/lib/ollama/llama-server"
    )
    if not binary.is_file():
        raise ValueError("Install llama-server or set WEBAGENT_LLAMA_SERVER.")
    env = dict(os.environ, OMP_NUM_THREADS="1")
    if binary.parent == Path("/usr/lib/ollama"):
        cuda = binary.parent / "cuda_v13"
        env["LD_LIBRARY_PATH"] = os.pathsep.join(map(str, [binary.parent, cuda]))
        if (cuda / "libggml-cuda.so").exists():
            env["GGML_BACKEND_PATH"] = str(cuda / "libggml-cuda.so")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    key = secrets.token_hex(24)
    env["LLAMA_API_KEY"] = key
    args = [
        str(binary),
        "-m",
        str(root / MODEL),
        "--mmproj",
        str(root / PROJECTOR),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--offline",
        "--no-webui",
        "--jinja",
        "-ngl",
        "99",
        "-t",
        "1",
        "-tb",
        "1",
        "-np",
        "1",
        "-c",
        "4096",
        "--mmproj-offload",
        "--image-min-tokens",
        "64",
        "--image-max-tokens",
        "1225",
    ]

    def request(route, body=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=90 if body else 2)
        try:
            conn.request(
                "POST" if body else "GET",
                route,
                json.dumps(body) if body else None,
                {"Content-Type": "application/json", "Authorization": "Bearer " + key},
            )
            r = conn.getresponse()
            if r.status != 200:
                raise ValueError(f"Tadpole server returned HTTP {r.status}")
            return json.load(r)
        finally:
            conn.close()

    import threading

    with subprocess.Popen(
        args,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        done = threading.Event()

        def monitor():
            while not done.wait(0.2):
                if cancel.is_set():
                    proc.kill()
                    return

        thread = threading.Thread(target=monitor, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if proc.poll() is not None:
                    raise ValueError(
                        "Tadpole exited during startup. Check llama-server and the local model files."
                    )
                try:
                    request("/health")
                    break
                except (OSError, ValueError):
                    time.sleep(0.1)
            else:
                raise TimeoutError("Tadpole startup timed out")
            content = [
                dict(
                    type="image_url",
                    image_url=dict(
                        url="data:image/png;base64," + base64.b64encode(png).decode()
                    ),
                ),
                dict(type="text", text="Convert this diagram to DGM."),
            ]
            result = request(
                "/v1/chat/completions",
                dict(
                    messages=[dict(role="user", content=content)],
                    temperature=0,
                    max_tokens=1536,
                ),
            )
            choice = result["choices"][0]
            if choice["finish_reason"] != "stop":
                raise ValueError("Incomplete output. Choose an individual diagram.")
            return choice["message"]["content"].strip()
        finally:
            done.set()
            thread.join()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
