from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted(
    path
    for folder in ("newsletter_maker", "web", "tests")
    for pattern in ("*.py", "*.js", "*.html", "*.css")
    for path in (ROOT / folder).glob(pattern)
)
# UTF-8 text mis-decoded as Windows-1252, e.g. an ellipsis turning into "a-circumflex,
# euro, one-half" or an accented letter starting with "A-tilde".
MOJIBAKE = (chr(0xE2) + chr(0x20AC), chr(0xC3))


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: path.name)
def test_source_has_no_mojibake(path):
    text = path.read_text(encoding="utf-8")
    assert not any(marker in text for marker in MOJIBAKE)
