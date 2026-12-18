#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HTML="$ROOT/people.html"
OUT="$ROOT/assets/images/people"
mkdir -p "$OUT"

command -v curl >/dev/null || { echo "curl is required" >&2; exit 1; }
command -v magick >/dev/null || { echo "ImageMagick (magick) is required" >&2; exit 1; }

extract_url() {
  local alt="$1"
  python3 - "$HTML" "$alt" <<'PY'
import html, re, sys
path, alt = sys.argv[1], sys.argv[2]
text = open(path, encoding="utf-8").read()
pat = r'<img\b(?=[^>]*\balt="' + re.escape(alt) + r'")[^>]*\bsrc="([^"]+)"[^>]*>'
m = re.search(pat, text)
if not m:
    raise SystemExit(f"No portrait found for {alt}")
print(html.unescape(m.group(1)))
PY
}

download() {
  local name="$1" alt="$2" url tmp
  url="$(extract_url "$alt")"
  case "$url" in
    https://sites.google.com/sitesv-images-rt/*) ;;
    *) echo "ERROR: unexpected source for $alt: $url" >&2; exit 1 ;;
  esac
  tmp="$(mktemp)"
  trap 'rm -f "$tmp"' RETURN
  echo "Fetching $alt..."
  curl --fail --location --retry 3 --user-agent "Mozilla/5.0" "$url" --output "$tmp"
  file "$tmp" | grep -qiE 'JPEG|PNG|WebP' || {
    echo "ERROR: $alt did not return a recognized image" >&2
    exit 1
  }
  magick "$tmp" -auto-orient -resize '1000x1000>' -strip -quality 84 "$OUT/$name.webp"
  rm -f "$tmp"
  trap - RETURN
}

download "duong-tung-nguyen" "Duong Tung Nguyen"
download "jiaming-cheng" "Jiaming Cheng"
download "the-duong-do" "The-Duong Do"
download "arash-baharvandi" "Arash Baharvandi"
download "thuy-anh-duong-nguyen" "Thuy Anh-Duong Nguyen"
download "tarannum-nisha" "Tarannum Nisha"

echo
echo "Generated portraits:"
file "$OUT"/*.webp
echo
sha256sum "$OUT"/*.webp
echo
echo "Next: inspect the six WebP files, then replace the eight Google Sites src values"
echo "with assets/images/people/<name>.webp and verify no sitesv-images-rt references remain."
