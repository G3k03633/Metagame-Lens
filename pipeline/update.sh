#!/usr/bin/env bash
# Daily data refresh: rebuilds the last 24 weeks of Modern, Pauper and Standard data.
# Usage: pipeline/update.sh [work dir]   (run from anywhere; default work dir /tmp/mlens)
# Leaves fresh data/*.gz.b64.txt, data/card_types.json and any new data/cards sheets in the repo.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${1:-/tmp/mlens}"
mkdir -p "$WORK"
cd "$WORK"

if [ -d cache/.git ]; then git -C cache pull -q; else
  git clone -q --depth 1 --filter=blob:none --sparse https://github.com/Jiliac/MTGODecklistCache cache
fi
git -C cache sparse-checkout set --no-cone \
  "Tournaments/*/20*/*/*/*modern*" "Tournaments/*/20*/*/*/*pauper*" "Tournaments/*/20*/*/*/*standard*" \
  "Tournaments/GetPaird/20*/*/*/*" "Tournaments/topdeck.gg/20*/*/*/*"
if [ -d rules/.git ]; then git -C rules pull -q; else git clone -q --depth 1 https://github.com/Jiliac/MTGOFormatData rules; fi

# Window: the 24 weeks ending on the newest tournament day in the cache.
UNTIL=$(find cache/Tournaments -name '*.json' -path '*/20*' | sed -E 's|.*/(20[0-9]{2})/([0-9]{2})/([0-9]{2})/.*|\1-\2-\3|' | sort | tail -1)
SINCE=$(date -u -d "$UNTIL -167 days" +%F)
echo "Building $SINCE .. $UNTIL"

cd "$REPO/pipeline"
for F in Modern Pauper Standard; do
  f=$(echo "$F" | tr 'A-Z' 'a-z')
  python3 -I build.py --decks "$WORK/cache" --rules "$WORK/rules" --format "$F" --since "$SINCE" --until "$UNTIL" --out "../data/$f.raw.json" | head -4
  python3 -I card_types.py --raw "../data/$f.raw.json" --cache ../data/card_types.json | head -1
  python3 -I site_data.py --raw "../data/$f.raw.json" --rules "$WORK/rules" --types ../data/card_types.json --out "../data/$f.json"
  gzip -9 -k -f "../data/$f.json"
  base64 -w0 "../data/$f.json.gz" > "../data/$f.gz.b64.txt"
done
python3 -I -u card_images.py --append --raw ../data/modern.raw.json ../data/pauper.raw.json ../data/standard.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
echo "Done: data through $UNTIL"
