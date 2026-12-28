"""Write the Korean homepage: `python tools/build_site.py` makes docs/ko/index.html from docs/index.html and site_ko.py."""

import re
from html.parser import HTMLParser
from pathlib import Path

from site_ko import SAME, TEXT

ROOT = Path(__file__).resolve().parent.parent
ENGLISH = ROOT / "docs" / "index.html"
KOREAN = ROOT / "docs" / "ko" / "index.html"

URL = "https://bokchoichalie.github.io/XYplane/"
FONT = "family=IBM+Plex+Sans:wght@400;500;600&display=swap"
HEAD = {
    '<html lang="en">': '<html lang="ko">',
    f'property="og:url" content="{URL}"': f'property="og:url" content="{URL}ko/"',
    # Only this page asks for the Korean font, because its style sheet is large.
    FONT: FONT.replace("&display", "&family=IBM+Plex+Sans+KR:wght@400;500;600;700&display"),
}


class Words(HTMLParser):
    """The text a reader gets: text nodes and the attributes that are read out or shown in a link preview."""

    def __init__(self, page):
        super().__init__()
        self.found, self.skip = [], 0
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style", "code")
        attrs = dict(attrs)
        self.found += [attrs[k] for k in ("alt", "aria-label") if attrs.get(k)]
        if "description" in (attrs.get("name") or attrs.get("property") or ""):
            self.found.append(attrs["content"])

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style", "code")

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.found.append(data.strip())


def korean(page):
    """The Korean page for an English one. A text on one side only is an error, so the two pages cannot drift apart."""
    english = Words(page).found
    for old, new in HEAD.items():
        if page.count(old) != 1:
            raise SystemExit(f"Not on the English page once: {old}")
        page = page.replace(old, new)
    missing = []
    for old, new in TEXT.items():
        count = 0
        # An element's content, an attribute, or a string in the script.
        for left, right in ("><", '""', "''"):
            count += page.count(left + old + right)
            page = page.replace(left + old + right, left + new + right)
        if not count:
            missing.append(old)
    if missing:
        raise SystemExit("In site_ko.py but not on the English page:\n" + "\n".join(missing))
    left_over = [w for w in Words(page).found if w in english and re.search("[A-Za-z]{2}", w) and w not in SAME]
    if left_over:
        raise SystemExit("No Korean in site_ko.py for:\n" + "\n".join(left_over))
    # The page is one folder down.
    page = re.sub(r'(href|src)="(?!https?:|#|\.\./)', r'\1="../', page)
    return page.replace("'img/", "'../img/")


def main():
    KOREAN.parent.mkdir(exist_ok=True)
    KOREAN.write_text(korean(ENGLISH.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    print(KOREAN)


if __name__ == "__main__":
    main()
