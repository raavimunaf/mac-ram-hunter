#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$DIR/work-demo"
rm -rf "$WORK"

echo "==> 1. Generate BrowserMCP search scripts for Mumbai"
"$DIR/mh.sh" search-cmd --city mumbai --out "$WORK/scripts"

echo ""
echo "==> 2. Ingest & pre-rank sample FB Marketplace + OLX search dump"
"$DIR/mh.sh" ingest "$DIR/examples/sample_search.json" --city mumbai --min-ram 16 --out "$WORK"

echo ""
echo "==> 3. Generate description-inspection scripts for top candidates"
"$DIR/mh.sh" inspect-cmd "$WORK/candidates.json" --limit 10 --out "$WORK/scripts"

echo ""
echo "==> 4. Merge descriptions, flag scams & MDM locks, and render report"
"$DIR/mh.sh" analyze "$WORK/candidates.json" \
  --descriptions "$DIR/examples/sample_descriptions.json" \
  --city mumbai --ref-year 2027 --out "$WORK"

echo ""
echo "==> Generated report preview:"
cat "$WORK/mumbai-mac-deals.md"
