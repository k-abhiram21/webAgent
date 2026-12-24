from contextlib import nullcontext

from PIL import Image

from docparse import core, smart, vision


def test_local_model_routes(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(vision, "CONFIG", tmp_path / "config.toml")
    vision.CONFIG.write_text(
        f'glm_models = "{tmp_path}"\nmodels = "{tmp_path}"\nmodel = "gemma4:e4b"\n'
    )
    (tmp_path / "manifests").mkdir()
    monkeypatch.setattr(vision, "local_server", lambda *_: nullcontext(42))
    calls = []

    def infer(port, route, body, timeout):
        calls.append(route)
        assert port == 42
        if route == "/api/chat":
            assert body["model"] == "glm-ocr:q8_0"
            assert body["messages"][0]["content"] == "Text Recognition:"
            assert body["messages"][0]["images"]
            return {"message": {"content": "x[k] = i"}}
        assert route == "/api/generate"
        assert body["model"] == "gemma4:e4b"
        return {"response": "Graph"}

    monkeypatch.setattr(vision, "request", infer)
    path = tmp_path / "diagram.png"
    Image.new("RGB", (64, 64), "white").save(path)
    first = core.extract(path, mode="vision")
    assert first == core.extract(path, mode="glm")
    second = core.extract(path, mode="gemma")
    assert calls == ["/api/chat", "/api/generate"]
    doc = {
        "source": "diagram",
        "parts": [
            {
                "number": 1,
                "label": "Page 1",
                "text": "Original",
                "quality": {"flags": ["Little native body text"]},
            }
        ],
    }
    smart.supplement(doc, first)
    assert smart.priority_pages(doc) == []
    assert smart.priority_pages(doc, "gemma") == ["1"]
    smart.supplement(doc, second, "gemma")
    smart.supplement(doc, first, "glm")
    assert doc["parts"][0]["text"].count("x[k]") == 1
    assert "Graph" in doc["parts"][0]["text"]
    assert "GLM-OCR, Gemma" in smart.report(doc)
