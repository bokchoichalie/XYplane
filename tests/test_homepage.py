"""The Korean homepage is made from the English one, so both say the same."""

import sys
from pathlib import Path

import pytest

TOOLS = str(Path(__file__).resolve().parent.parent / "tools")


@pytest.fixture
def site(monkeypatch):
    monkeypatch.syspath_prepend(TOOLS)
    import build_site
    yield build_site
    for name in ("build_site", "site_ko"):
        sys.modules.pop(name, None)


def test_korean_homepage_is_current(site):
    page = site.korean(site.ENGLISH.read_text(encoding="utf-8"))
    assert site.KOREAN.read_text(encoding="utf-8") == page, "Run python tools/build_site.py"


def test_new_english_text_needs_korean(site):
    english = site.ENGLISH.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="A new sentence"):
        site.korean(english.replace("</main>", "<p>A new sentence.</p></main>"))
    with pytest.raises(SystemExit, match="not on the English page"):
        site.korean(english.replace("Explore graphing", "See the graphs"))


def test_every_file_on_the_korean_homepage_exists(site):
    import re
    page = site.KOREAN.read_text(encoding="utf-8")
    links = re.findall(r"""(?:href|src)="(\.\./[^"#]*)"|'(\.\./img/[^']+)'""", page)
    assert len(links) > 10
    for link in {a or b for a, b in links}:
        assert (site.KOREAN.parent / link).exists(), link
