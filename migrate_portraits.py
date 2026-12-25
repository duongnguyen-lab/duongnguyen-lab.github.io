#!/usr/bin/env python3
"""Download, convert, and install Duong Lab portraits as a rollback-safe batch.

Requirements: Python 3.10+ and Pillow (`python -m pip install Pillow`).
Run from any directory: `python migrate_portraits.py [--dry-run]`.
The script expects to be placed in the root of the Duong Lab website checkout.
"""

from __future__ import annotations

import argparse
import html
import io
import os
import re
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    raise SystemExit("Pillow is required. Install it with: python -m pip install Pillow")


PAGES = ("index.html", "about.html", "people.html")
PEOPLE = {
    "Duong Tung Nguyen": "duong-tung-nguyen.webp",
    "Jiaming Cheng": "jiaming-cheng.webp",
    "The-Duong Do": "the-duong-do.webp",
    "Arash Baharvandi": "arash-baharvandi.webp",
    "Thuy Anh-Duong Nguyen": "thuy-anh-duong-nguyen.webp",
    "Tarannum Nisha": "tarannum-nisha.webp",
}
SOURCE_PREFIX = "https://sites.google.com/sitesv-images-rt/"
EXPECTED_REFERENCES = 8
MAX_BYTES = 25 * 1024 * 1024


def img_src_pattern(alt: str) -> re.Pattern[str]:
    escaped_alt = re.escape(alt)
    return re.compile(
        r"(<img\b(?=[^>]*\balt=['\"]" + escaped_alt
        + r"['\"])[^>]*?\bsrc=['\"])([^'\"]+)(['\"])",
        re.IGNORECASE,
    )


def fetch_image(url: str, name: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "DuongLabPortraitMigration/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status} for {name}")
            content_type = (response.headers.get("Content-Type") or "").lower()
            data = response.read(MAX_BYTES + 1)
    except Exception as exc:
        raise RuntimeError(f"Could not retrieve original portrait for {name}: {exc}") from exc
    if len(data) > MAX_BYTES:
        raise RuntimeError(f"Portrait for {name} exceeds the 25 MiB safety limit")
    if not content_type.startswith("image/"):
        raise RuntimeError(f"Portrait for {name} returned non-image content ({content_type or 'unknown'})")
    return data


def to_webp(data: bytes, name: str) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as source:
            source.verify()
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            image.save(out, format="WEBP", quality=84, method=6)
            result = out.getvalue()
        with Image.open(io.BytesIO(result)) as check:
            check.verify()
        return result
    except Exception as exc:
        raise RuntimeError(f"The downloaded portrait for {name} is not a valid image: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="download and validate without changing files")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    page_text: dict[str, str] = {}
    source_by_person: dict[str, str] = {}
    references = 0

    for page in PAGES:
        path = root / page
        if not path.is_file():
            raise SystemExit(f"Required site page is missing: {path}")
        text = path.read_text(encoding="utf-8")
        page_text[page] = text
        for alt in PEOPLE:
            matches = img_src_pattern(alt).findall(text)
            if not matches:
                continue
            urls = {html.unescape(match[1]) for match in matches}
            if len(urls) != 1:
                raise SystemExit(f"Conflicting portrait URLs for {alt} in {page}")
            url = next(iter(urls))
            if not url.startswith(SOURCE_PREFIX):
                raise SystemExit(f"Unexpected source for {alt} in {page}: {url}")
            prior = source_by_person.setdefault(alt, url)
            if prior != url:
                raise SystemExit(f"Portrait URL for {alt} differs between pages")
            references += len(matches)

    missing = sorted(set(PEOPLE) - set(source_by_person))
    if missing:
        raise SystemExit("Portrait references not found for: " + ", ".join(missing))
    if references != EXPECTED_REFERENCES:
        raise SystemExit(f"Expected {EXPECTED_REFERENCES} portrait references; found {references}. No files changed.")

    converted: dict[str, bytes] = {}
    for alt, filename in PEOPLE.items():
        print(f"Retrieving and validating {alt}...")
        converted[filename] = to_webp(fetch_image(source_by_person[alt], alt), alt)

    updated_pages = dict(page_text)
    total_replaced = 0
    for page, text in page_text.items():
        for alt, filename in PEOPLE.items():
            pattern = img_src_pattern(alt)
            text, count = pattern.subn(lambda m: m.group(1) + "assets/images/people/" + filename + m.group(3), text)
            total_replaced += count
        updated_pages[page] = text
    if total_replaced != EXPECTED_REFERENCES:
        raise SystemExit(f"Replacement preflight found {total_replaced} of {EXPECTED_REFERENCES} references. No files changed.")
    if any("sitesv-images-rt/" in text for text in updated_pages.values()):
        raise SystemExit("External portrait references remain after preflight. No files changed.")

    output_dir = root / "assets" / "images" / "people"
    if args.dry_run:
        print(f"Validated {len(converted)} originals and {total_replaced} replacements; dry run made no changes.")
        return 0

    output_dir.mkdir(parents=True, exist_ok=True)
    changed_paths = [root / page for page in PAGES] + [output_dir / filename for filename in converted]
    backups: dict[Path, bytes | None] = {path: path.read_bytes() if path.exists() else None for path in changed_paths}
    stage_dir = Path(tempfile.mkdtemp(prefix=".portrait-migration-", dir=root))
    try:
        staged: dict[Path, Path] = {}
        for page, text in updated_pages.items():
            staged[root / page] = stage_dir / page
            staged[root / page].write_text(text, encoding="utf-8", newline="")
        for filename, data in converted.items():
            target = output_dir / filename
            staged[target] = stage_dir / filename
            staged[target].write_bytes(data)

        for target, source in staged.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)

        for page in PAGES:
            text = (root / page).read_text(encoding="utf-8")
            if "sitesv-images-rt/" in text:
                raise RuntimeError(f"Validation failed: external portrait URL remains in {page}")
        for filename in converted:
            with Image.open(output_dir / filename) as check:
                check.verify()
    except Exception as exc:
        print(f"Migration failed; restoring prior files: {exc}", file=sys.stderr)
        for path, data in backups.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                restore = stage_dir / ("restore-" + path.name)
                restore.write_bytes(data)
                os.replace(restore, path)
        return 1
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    print(f"Done: installed six WebP portraits and updated {total_replaced} image references across three pages.")
    print("Rollback copies are no longer needed because all post-write validations passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
