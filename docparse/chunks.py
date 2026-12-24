"""Lossless splitting of the final message, including any user prompt."""

DEFAULT_LIMIT = 9800
MINIMUM = 256


def units(text):
    """Conservative browser length: astral characters use two UTF-16 units."""
    return len(text.encode("utf-16-le")) // 2


def header(index, total):
    if index == total:
        return f"[Part {index}/{total} · final] All parts have arrived. Combine them in order and respond to the original request.\n\n"
    return f"[Part {index}/{total}] This is one message in parts. Only acknowledge receipt. Wait for the final part before answering.\n\n"


def _cut(text, start, budget):
    end = min(len(text), start + budget)
    if units(text[start:end]) > budget:
        low, high = start, end
        while low + 1 < high:
            mid = (low + high) // 2
            if units(text[start:mid]) <= budget:
                low = mid
            else:
                high = mid
        end = low
    if end == len(text):
        return end
    # Prefer nearby page, paragraph, line and word boundaries, in that order.
    floor = start + int((end - start) * 0.86)
    for sep, keep in (("\n## ", 1), ("\n\n", 2), ("\n", 1), (" ", 1)):
        pos = text.rfind(sep, floor, end)
        if pos >= 0:
            return pos + keep
    if text[end - 1 : end + 1] == "\r\n":
        end -= 1
    return end


def split_message(text, limit=DEFAULT_LIMIT):
    if limit < MINIMUM:
        raise ValueError("Limit too small")
    if not text:
        return []
    if units(text) <= limit:
        return [text]
    # The number of parts cannot exceed the number of code points.
    digits = "9" * len(str(len(text)))
    overhead = max(
        units(header(digits, digits)), units(header("8" * len(digits), digits))
    )
    bodies = []
    start = 0
    while start < len(text):
        end = _cut(text, start, limit - overhead)
        bodies.append(text[start:end])
        start = end
    return [header(i, len(bodies)) + body for i, body in enumerate(bodies, 1)]
