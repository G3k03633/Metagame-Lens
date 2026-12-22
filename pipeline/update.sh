#!/usr/bin/env bash
# Daily data refresh: rebuilds Magic (Modern, Pioneer, Pauper, Standard), Pokémon, Yu-Gi-Oh! (TCG, Genesys, casual Genesys and Edison), Riftbound and One Piece data.
# Usage: pipeline/update.sh [work dir]   (run from anywhere; default work dir /tmp/mlens)
# Leaves fresh data/*.gz.b64.txt, updated card caches and any new data/cards sheets in the repo.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${1:-/tmp/mlens}"
mkdir -p "$WORK"
cd "$WORK"

if [ -d cache/.git ]; then git -C cache pull -q; else
  git clone -q --depth 1 --filter=blob:none --sparse https://github.com/Jiliac/MTGODecklistCache cache
fi
git -C cache sparse-checkout set --no-cone \
  "Tournaments/*/20*/*/*/*modern*" "Tournaments/*/20*/*/*/*pioneer*" "Tournaments/*/20*/*/*/*pauper*" "Tournaments/*/20*/*/*/*standard*" \
  "Tournaments/GetPaird/20*/*/*/*" "Tournaments/topdeck.gg/20*/*/*/*"
if [ -d rules/.git ]; then git -C rules pull -q; else git clone -q --depth 1 https://github.com/Jiliac/MTGOFormatData rules; fi

# Window: the 24 weeks ending on the newest tournament day in the cache.
UNTIL=$(find cache/Tournaments -name '*.json' -path '*/20*' | sed -E 's|.*/(20[0-9]{2})/([0-9]{2})/([0-9]{2})/.*|\1-\2-\3|' | sort | tail -1)
SINCE=$(date -u -d "$UNTIL -167 days" +%F)
echo "Building $SINCE .. $UNTIL"

cd "$REPO/pipeline"
# The image steps need Pillow. If the machine's copy is broken, use a private virtualenv instead.
IMGPY=python3
if ! python3 -I -c "import PIL.Image, PIL.features" 2>/dev/null; then
  python3 -m venv "$WORK/venv" && "$WORK/venv/bin/pip" install -q pillow && IMGPY="$WORK/venv/bin/python3"
fi
python3 -I mtg_rotation.py --rotation ../data/rotation.json --out ../data/rotation_mtg.json || echo "rotation lookup failed; keeping the previous list"
for F in Modern Pioneer Pauper Standard; do
  f=$(echo "$F" | tr 'A-Z' 'a-z')
  python3 -I build.py --decks "$WORK/cache" --rules "$WORK/rules" --format "$F" --since "$SINCE" --until "$UNTIL" --out "../data/$f.raw.json" | head -4
  python3 -I card_types.py --raw "../data/$f.raw.json" --cache ../data/card_types.json | head -1
  python3 -I site_data.py --raw "../data/$f.raw.json" --rules "$WORK/rules" --types ../data/card_types.json --rotation ../data/rotation.json --rotation-names ../data/rotation_mtg.json --out "../data/$f.json"
  gzip -9 -k -f "../data/$f.json"
  base64 -w0 "../data/$f.json.gz" > "../data/$f.gz.b64.txt"
done
"$IMGPY" -I -u card_images.py --append --raw ../data/modern.raw.json ../data/pioneer.raw.json ../data/pauper.raw.json ../data/standard.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true

# Pokémon: Limitless online events with 64+ players. Only new tournaments are fetched (cached in data/cache/ptcg).
TODAY=$(date -u +%F)
PT_SINCE=$(date -u -d "$TODAY -167 days" +%F); [ "$PT_SINCE" \< "2026-09-06" ] && PT_SINCE=2026-09-06
python3 -I -u pokemon_fetch.py --cache ../data/cache/ptcg --since "$PT_SINCE" | tail -3
PT_UNTIL=$(date -u -d "$TODAY -1 day" +%F)
python3 -I -u pokemon_build.py --cache ../data/cache/ptcg --since "$PT_SINCE" --until "$PT_UNTIL" --cards ../data/ptcg_cards.json --out ../data/ptcg.raw.json | grep -v retrying | tail -4
python3 -I site_data.py --raw ../data/ptcg.raw.json --types ../data/ptcg_cards.json --rotation ../data/rotation.json --out ../data/ptcg.json
gzip -9 -k -f ../data/ptcg.json && base64 -w0 ../data/ptcg.json.gz > ../data/ptcg.gz.b64.txt

# Yu-Gi-Oh!: YGOPRODeck tournament top cuts (cached in data/cache/ygo).
YG_SINCE=$(date -u -d "$TODAY -167 days" +%F)
python3 -I -u ygo_fetch.py --cache ../data/cache/ygo --since "$YG_SINCE"
python3 -I ygo_build.py --cache ../data/cache/ygo --since "$YG_SINCE" --until "$TODAY" --types ../data/ygo_cards.json --out ../data/ygo.raw.json
python3 -I site_data.py --raw ../data/ygo.raw.json --types ../data/ygo_cards.json --out ../data/ygo.json
gzip -9 -k -f ../data/ygo.json && base64 -w0 ../data/ygo.json.gz > ../data/ygo.gz.b64.txt
# Yu-Gi-Oh! Genesys: YGOPRODeck Genesys top cuts (cached in data/cache/ygg), with each card's Genesys points.
python3 -I -u ygo_fetch.py --cache ../data/cache/ygg --since "$YG_SINCE" --genesys
python3 -I ygo_build.py --cache ../data/cache/ygg --since "$YG_SINCE" --until "$TODAY" --types ../data/ygg_cards.json --out ../data/ygg.raw.json --genesys
python3 -I site_data.py --raw ../data/ygg.raw.json --types ../data/ygg_cards.json --out ../data/ygg.json
gzip -9 -k -f ../data/ygg.json && base64 -w0 ../data/ygg.json.gz > ../data/ygg.gz.b64.txt
# Yu-Gi-Oh! Edison: Format Library top cuts (cached in data/cache/yge). Few events, so the site uses 30-day buckets: 24 of them.
YE_SINCE=$(date -u -d "$TODAY -719 days" +%F)
python3 -I -u edison_fetch.py --cache ../data/cache/yge --since "$YE_SINCE"
python3 -I ygo_build.py --cache ../data/cache/yge --since "$YE_SINCE" --until "$TODAY" --types ../data/yge_cards.json --out ../data/yge.raw.json --edison
python3 -I site_data.py --raw ../data/yge.raw.json --types ../data/yge_cards.json --out ../data/yge.json
gzip -9 -k -f ../data/yge.json && base64 -w0 ../data/yge.json.gz > ../data/yge.gz.b64.txt

# Yu-Gi-Oh! Genesys casual: YGOPRODeck "Genesys Decks" uploads (cached in data/cache/ygc), dated by upload and named by
# their cards' archetypes. Uploads older than a year only say "1 year ago", so the site keeps the last 330 days.
YC_SINCE=$(date -u -d "$TODAY -330 days" +%F)
python3 -I -u ygo_fetch.py --cache ../data/cache/ygc --since "$YC_SINCE" --casual
python3 -I ygo_build.py --cache ../data/cache/ygc --since "$YC_SINCE" --until "$TODAY" --types ../data/ygc_cards.json --out ../data/ygc.raw.json --casual
python3 -I site_data.py --raw ../data/ygc.raw.json --types ../data/ygc_cards.json --out ../data/ygc.json
gzip -9 -k -f ../data/ygc.json && base64 -w0 ../data/ygc.json.gz > ../data/ygc.gz.b64.txt

# Riftbound: BoundRift events with 32+ players (cached in data/cache/rb); card details from Riftcodex.
python3 -I -u riftbound_fetch.py --cache ../data/cache/rb --since "$YG_SINCE" | tail -2
python3 -I riftbound_build.py --cache ../data/cache/rb --since "$YG_SINCE" --until "$TODAY" --cards "$WORK/riftcodex.json" --types ../data/rb_cards.json --out ../data/rb.raw.json | head -1
python3 -I site_data.py --raw ../data/rb.raw.json --types ../data/rb_cards.json --out ../data/rb.json
gzip -9 -k -f ../data/rb.json && base64 -w0 ../data/rb.json.gz > ../data/rb.gz.b64.txt

"$IMGPY" -I -u card_images.py --append --urls ../data/ptcg_cards.json --prefix "ptcg:" --raw ../data/ptcg.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
"$IMGPY" -I -u card_images.py --append --urls ../data/ygo_cards.json --prefix "ygo:" --raw ../data/ygo.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
"$IMGPY" -I -u card_images.py --append --urls ../data/ygg_cards.json --prefix "ygo:" --raw ../data/ygg.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
"$IMGPY" -I -u card_images.py --append --urls ../data/yge_cards.json --prefix "ygo:" --raw ../data/yge.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
"$IMGPY" -I -u card_images.py --append --urls ../data/ygc_cards.json --prefix "ygo:" --raw ../data/ygc.raw.json --min-decks 3 \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
"$IMGPY" -I -u card_images.py --append --urls ../data/rb_cards.json --prefix "rb:" --raw ../data/rb.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
# One Piece: Limitless online events with 24+ players (cached in data/cache/op).
OP_SINCE=$(date -u -d "$TODAY -167 days" +%F)
python3 -I -u pokemon_fetch.py --game OP --format standard-or-none --min-players 24 --cache ../data/cache/op --since "$OP_SINCE" | tail -2
python3 -I onepiece_build.py --cache ../data/cache/op --since "$OP_SINCE" --until "$TODAY" --types ../data/op_cards.json --out ../data/op.raw.json | head -1
python3 -I site_data.py --raw ../data/op.raw.json --types ../data/op_cards.json --out ../data/op.json
gzip -9 -k -f ../data/op.json && base64 -w0 ../data/op.json.gz > ../data/op.gz.b64.txt
"$IMGPY" -I -u card_images.py --append --urls ../data/op_cards.json --prefix "op:" --raw ../data/op.raw.json \
  --cache "$WORK/images" --out ../data/cards | grep -v '^skip' || true
# Prices for every game (Scryfall, YGOPRODeck, tcgcsv.com). A failed source keeps its previous prices.
python3 -I -u prices.py --data ../data --out ../data/prices.json 2>&1 | grep -v retrying | tail -7
echo "Done: Magic data through $UNTIL, Pokémon through $PT_UNTIL, Yu-Gi-Oh!, Riftbound and One Piece through $TODAY"
