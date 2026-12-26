#!/usr/bin/env python3
"""Check local HTML page links and the two newest conference announcements."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(ROOT.glob("*.html"))


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.hrefs: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs = [(key, value) for key, value in attrs]
        for key, value in attrs:
            if value is None:
                continue
            if key == "id" or (tag == "a" and key == "name"):
                self.ids.add(value)
            elif key == "href":
                self.hrefs.append(value)

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def parse(path: Path) -> PageParser:
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def main() -> int:
    pages = {path.name: parse(path) for path in PAGES}
    problems: list[str] = []
    checked = 0
    fragments_checked = 0

    for source_name, page in pages.items():
        for href in page.hrefs:
            parts = urlsplit(href)
            if parts.scheme or parts.netloc:
                continue
            target_name = unquote(parts.path)
            # This checker covers HTML page navigation and in-page fragments.
            if target_name and not target_name.lower().endswith(".html"):
                continue
            target = (ROOT / target_name).resolve() if target_name else (ROOT / source_name)
            if target.parent != ROOT or not target.is_file():
                checked += 1
                problems.append(f"{source_name}: missing page target {href!r}")
                continue
            checked += 1
            if parts.fragment:
                fragments_checked += 1
            if parts.fragment and unquote(parts.fragment) not in pages[target.name].ids:
                problems.append(f"{source_name}: missing anchor {href!r}")

    announcements = {
        "AAMAS 2027": {
            "title": "Exact Flow Pricing and Certified Approximation for Correlated Multi-Unit Patrol Scheduling",
            "authors": "Jiaming Cheng and Duong Tung Nguyen",
            "venue": "AAMAS 2027",
            "anchor": "pub-aamas-2027-flow-pricing",
        },
        "IEEE ICNC 2027": {
            "title": "Fidelity-Constrained Entanglement Routing via Groupwise Conformal Calibration",
            "authors": "Duong The Do and Duong Tung Nguyen",
            "venue": "ICNC 2027",
            "anchor": "pub-icnc-2027-conformal-routing",
        },
    }
    for venue, item in announcements.items():
        for page_name in ("index.html", "news.html", "publications.html"):
            page = pages.get(page_name)
            if page is None:
                problems.append(f"missing required page {page_name}")
                continue
            content = normalized(" ".join(page.text))
            for field in ("title", "authors", "venue"):
                required = normalized(item[field])
                if field == "venue" and page_name == "publications.html" and venue == "IEEE ICNC 2027":
                    required = "international conference on computing, networking and communications (icnc 2027)"
                if required not in content:
                    problems.append(f"{page_name}: {venue} announcement is missing {field}")
            if page_name == "publications.html":
                html = (ROOT / page_name).read_text(encoding="utf-8")
                match = re.search(rf'<article\b[^>]*\bid="{re.escape(item["anchor"])}"[^>]*>(.*?)</article>', html, re.IGNORECASE | re.DOTALL)
                block = normalized(" ".join(parse_fragment(match.group(1)))) if match else ""
                if "accepted to" not in block:
                    problems.append(f"publications.html: {venue} listing must say accepted to")
                pub_venue = "international conference on computing, networking and communications (icnc 2027)" if venue == "IEEE ICNC 2027" else normalized(venue)
                if pub_venue not in block:
                    problems.append(f"publications.html: {venue} acceptance label is missing from its listing")
                if item["anchor"] not in page.ids:
                    problems.append(f"publications.html: missing publication anchor {item['anchor']}")
        home = pages.get("index.html")
        if home and item["anchor"] not in " ".join(home.hrefs):
            problems.append(f"index.html: missing homepage link to {item['anchor']}")
        news = pages.get("news.html")
        if news and item["anchor"] not in " ".join(news.hrefs):
            problems.append(f"news.html: missing news link to {item['anchor']}")

    if problems:
        print(f"FAIL: {len(problems)} issue(s); checked {checked} local HTML links, including {fragments_checked} fragments.")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"PASS: {checked} local HTML links checked, including {fragments_checked} anchors; 0 broken.")
    print("PASS: AAMAS 2027 and IEEE ICNC 2027 announcements are consistent across homepage, news, and publications, with accepted status and valid publication anchors.")
    return 0


def parse_fragment(fragment: str) -> list[str]:
    parser = HTMLParser(convert_charrefs=True)
    output: list[str] = []
    parser.handle_data = output.append  # type: ignore[method-assign]
    parser.feed(fragment)
    return output


if __name__ == "__main__":
    sys.exit(main())
