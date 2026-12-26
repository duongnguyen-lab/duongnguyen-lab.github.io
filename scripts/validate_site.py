#!/usr/bin/env python3
"""Check local site links, assets, HTML IDs, and recent announcements."""

from __future__ import annotations

from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(ROOT.rglob("*.html"))
ASSET_ATTRIBUTES = {"src", "poster", "data"}


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.id_locations: dict[str, list[int]] = defaultdict(list)
        self.hrefs: list[tuple[str, int]] = []
        self.assets: list[tuple[str, int]] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line = self.getpos()[0]
        for key, value in attrs:
            if value is None:
                continue
            key = key.lower()
            if key == "id":
                self.ids.add(value)
                self.id_locations[value].append(line)
            elif tag.lower() == "a" and key == "name":
                self.ids.add(value)
            elif key == "href":
                self.hrefs.append((value, line))
            elif key in ASSET_ATTRIBUTES:
                self.assets.append((value, line))
            elif key == "srcset":
                self.assets.extend((url, line) for url in srcset_urls(value))

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def srcset_urls(value: str) -> list[str]:
    """Return candidate URLs from a normal srcset attribute."""
    urls: list[str] = []
    for candidate in value.split(","):
        fields = candidate.strip().split()
        if fields:
            urls.append(fields[0])
    return urls


def parse(path: Path) -> PageParser:
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    return parser


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def local_target(source: Path, url: str) -> tuple[Path | None, str]:
    """Resolve a local URL; return (None, fragment) for external/data URLs."""
    parts = urlsplit(url.strip())
    if parts.scheme or parts.netloc or parts.path.startswith("//"):
        return None, unquote(parts.fragment)
    path_text = unquote(parts.path)
    if not path_text:
        target = source
    else:
        target = ROOT / path_text.lstrip("/") if path_text.startswith("/") else source.parent / path_text
    target = target.resolve()
    if target.is_dir():
        target /= "index.html"
    return target, unquote(parts.fragment)


def inside_root(path: Path) -> bool:
    return path == ROOT or ROOT in path.parents


def main() -> int:
    pages = {path.relative_to(ROOT).as_posix(): parse(path) for path in PAGES}
    page_by_path = {(ROOT / name).resolve(): page for name, page in pages.items()}
    problems: list[str] = []
    checked_links = 0
    checked_assets = 0
    fragments_checked = 0

    for source_name, page in pages.items():
        source_path = ROOT / source_name
        for identifier, locations in page.id_locations.items():
            if len(locations) > 1:
                lines = ", ".join(str(line) for line in locations)
                problems.append(f"{source_name}: duplicate id {identifier!r} on lines {lines}")

        for href, line in page.hrefs:
            target, fragment = local_target(source_path, href)
            if target is None:
                continue
            # Empty paths and fragment-only URLs refer back to the source page.
            if target == source_path.resolve() and not urlsplit(href).path:
                target = source_path.resolve()
            if target.suffix.lower() == ".html" or not urlsplit(href).path:
                checked_links += 1
                if not inside_root(target) or not target.is_file():
                    problems.append(f"{source_name}:{line}: missing page target {href!r}")
                    continue
                if fragment:
                    fragments_checked += 1
                    target_page = page_by_path.get(target)
                    if target_page is None or fragment not in target_page.ids:
                        problems.append(f"{source_name}:{line}: missing anchor {href!r}")
            else:
                checked_assets += 1
                if not inside_root(target) or not target.is_file():
                    problems.append(f"{source_name}:{line}: missing local asset {href!r}")

        for asset_url, line in page.assets:
            target, _ = local_target(source_path, asset_url)
            if target is None:
                continue
            # Empty and fragment-only values do not identify an asset.
            if not urlsplit(asset_url).path:
                continue
            checked_assets += 1
            if not inside_root(target) or not target.is_file():
                problems.append(f"{source_name}:{line}: missing local asset {asset_url!r}")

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
        if home and item["anchor"] not in " ".join(href for href, _ in home.hrefs):
            problems.append(f"index.html: missing homepage link to {item['anchor']}")
        news = pages.get("news.html")
        if news and item["anchor"] not in " ".join(href for href, _ in news.hrefs):
            problems.append(f"news.html: missing news link to {item['anchor']}")

    if problems:
        print(f"FAIL: {len(problems)} issue(s); checked {checked_links} local HTML links ({fragments_checked} fragments) and {checked_assets} local assets.")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"PASS: {checked_links} local HTML links checked, including {fragments_checked} anchors; 0 broken.")
    print(f"PASS: {checked_assets} local asset references checked; 0 missing.")
    print("PASS: no duplicate HTML IDs.")
    print("PASS: AAMAS 2027 and IEEE ICNC 2027 announcements are consistent across homepage, news, and publications, with accepted status and valid publication anchors.")
    return 0


def parse_fragment(fragment: str) -> list[str]:
    parser = HTMLParser(convert_charrefs=True)
    output: list[str] = []
    parser.handle_data = output.append  # type: ignore[method-assign]
    parser.feed(fragment)
    parser.close()
    return output


if __name__ == "__main__":
    sys.exit(main())
