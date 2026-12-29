#!/usr/bin/env bash
# Builds the PDF user manual from docs/USER_MANUAL.md.
# Usage: packaging/manual/build_pdf.sh OUTPUT.pdf
# Needs pandoc and Chrome or Chromium (set CHROME to its path if it isn't found).
set -euo pipefail
cd "$(dirname "$0")/../.."
out="$(realpath -m "${1:-dist/DQuestReview-User-Manual.pdf}")"
mkdir -p "$(dirname "$out")"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT

pandoc docs/USER_MANUAL.md -f gfm -t html5 --standalone --embed-resources \
  --resource-path=docs --css packaging/manual/manual.css \
  --metadata title="DQuestReview User Manual" --metadata pagetitle="DQuestReview User Manual" \
  -V title= -o "$tmp/manual.html"

chrome="${CHROME:-}"
if [ -z "$chrome" ]; then
  for c in google-chrome chromium chromium-browser /opt/pw-browsers/chromium; do
    command -v "$c" >/dev/null 2>&1 && { chrome="$(command -v "$c")"; break; }
  done
fi
[ -n "$chrome" ] || { echo "Chrome or Chromium not found; set CHROME" >&2; exit 1; }

"$chrome" --headless --no-sandbox --disable-gpu --no-pdf-header-footer \
  --print-to-pdf="$out" "file://$tmp/manual.html" 2>/dev/null
echo "Wrote $out ($(du -h "$out" | cut -f1))"
