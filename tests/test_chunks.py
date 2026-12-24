import pytest

from docparse.chunks import header, split_message, units


@pytest.mark.parametrize(
    "text,limit",
    [
        ("a" * 9801, 9800),
        ("b" * 200000, 9800),
        ("😀" * 11000, 9999),
        ("\n## Page 32\n\nFrench · हिंदी\n" * 1000, 1000),
        ("a\r\n" * 6000, 256),
        (" " * 2000, 300),
        ("🧭" * 20000, 256),
    ],
)
def test_content_roundtrip(text, limit):
    parts = split_message(text, limit)
    assert len(parts) > 1
    assert all(units(p) <= limit for p in parts)
    assert (
        "".join(p.removeprefix(header(i, len(parts))) for i, p in enumerate(parts, 1))
        == text
    )


def test_exact_limit():
    text = "💡" * 4900
    assert split_message(text) == [text]
    assert split_message("") == []
    with pytest.raises(ValueError):
        split_message("a", 50)


def test_copy_queue(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from docparse.parts_dialog import PartsDialog, QApplication

    app = QApplication.instance() or QApplication([])
    assert app.platformName() == "offscreen"
    w = PartsDialog(None, "hello\n" * 6500)
    original = list(w.parts)
    for i, expected in enumerate(original):
        w.next.click()
        assert app.clipboard().text() == expected and w.index == i + 1
        w.again.click()
        assert app.clipboard().text() == expected and w.index == i + 1
    assert not w.next.isEnabled()
    w.jump.setValue(2)
    w.next.click()
    assert app.clipboard().text() == original[1]
    w.size.setValue(2000)
    assert w.index == 0 and all(units(p) <= 2000 for p in w.parts)
    w.close()
