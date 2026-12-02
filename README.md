# Metagame Lens

A private Magic: The Gathering metagame explorer for Modern, Pioneer, Pauper and Standard, plus Pokémon, Yu-Gi-Oh!, Riftbound and One Piece. Deck pages for the top 32 decks link guides and videos (hand-picked ones live in data/guides.json) and show the player with the most top finishes on each deck. Card and deck prices come from Scryfall (Magic, including MTGO tix), YGOPRODeck and tcgcsv.com (TCGplayer prices for Pokémon, Riftbound and One Piece), refreshed daily by pipeline/prices.py into data/prices.json. Prices are stored in US dollars and shown in Canadian dollars at the Bank of Canada daily rate. A guided tour (Take the tour) walks new visitors through the site.

- **Metagame:** field share, trends, win rates with 95% intervals, top-finish conversion and matchups.
- **Cards:** most played main deck and sideboard cards, sideboard purposes, card win rates.
- **Decks:** average decklists, every decklist with spiciness ratings, card pop-ups, sample hands and export.
- **Deck of the Week:** biggest riser, overperformer, breakout brew and new cards breaking out.

The site is a single page (`index.html`) that loads compact data files from `data/`.

## Data sources

- Tournament results: [MTGODecklistCache](https://github.com/Jiliac/MTGODecklistCache) (Jiliac's fork): MTGO Challenges and 5-0 leagues, plus paper events from Melee and GetPaird.
- Archetype rules: [MTGOFormatData](https://github.com/Jiliac/MTGOFormatData).
- Card types, mana costs and images: [Scryfall](https://scryfall.com).

Card images are © Wizards of the Coast. This site is for private use.

## Rebuilding the data

```sh
git clone --depth 1 --filter=blob:none --sparse https://github.com/Jiliac/MTGODecklistCache cache
git -C cache sparse-checkout set --no-cone "Tournaments/*/2026/*/*/*modern*" "Tournaments/*/2026/*/*/*pauper*" "Tournaments/*/2026/*/*/*standard*"
git clone --depth 1 https://github.com/Jiliac/MTGOFormatData rules

cd pipeline
for F in Modern Pauper Standard; do
  f=$(echo $F | tr A-Z a-z)
  python3 -I build.py --decks ../cache --rules ../rules --format $F --since 2026-06-08 --until 2026-11-22 --out ../data/$f.raw.json
  python3 -I card_types.py --raw ../data/$f.raw.json --cache ../data/card_types.json
  python3 -I site_data.py --raw ../data/$f.raw.json --rules ../rules --types ../data/card_types.json --out ../data/$f.json
  gzip -9 -k -f ../data/$f.json && base64 -w0 ../data/$f.json.gz > ../data/$f.gz.b64.txt
done
python3 -I card_images.py --raw ../data/*.raw.json --cache /tmp/card-images --out ../data/cards
```

The data ships as gzip in base64 text because the artifact host doesn't serve `.gz` files.
The page data files and card image sheets (`data/cards/`, about 140 MB) live in the artifact, not in git.
`data/cards/index.json` is kept in git so daily runs can add sheets for new cards without rebuilding the rest.

## Ban lists

Decklists flag cards that break the current ban list. Magic legality comes from Scryfall and the
Yu-Gi-Oh! TCG Forbidden & Limited list from YGOPRODeck, both refreshed by the pipeline. Riftbound has no
ban API, so `data/bans/riftbound.json` is kept by hand from Riot's announcements: add each new wave with
its effective date. Pokémon Standard has no ban list (cards leave by rotation).

## Rotation

`data/rotation.json` holds the next rotation for Magic Standard and Pokémon Standard (date, label, whether it's
confirmed, and the sets leaving). Update it when a rotation is announced. For Magic, `mtg_rotation.py` asks
Scryfall which Standard cards have no printing in a set that stays, so reprints aren't flagged. For Pokémon,
a card is flagged when every printing seen in decklists is from a leaving set.

## Daily refresh

`pipeline/update.sh` does the whole rebuild: it pulls the newest results and rules, builds the 24 weeks
ending on the newest tournament day, updates the card-type cache and adds image sheets for new cards.
A Claude scheduled task runs it every day, republishes the artifact and commits the cache updates.

| Script | What it does |
|---|---|
| `pipeline/classify.py` | Applies MTGOFormatData archetype rules to a decklist |
| `pipeline/build.py` | Reads tournament files for one format and date range, cleans card names, classifies decks |
| `pipeline/card_types.py` | Looks up type line, mana cost and colors on Scryfall (cached in `data/card_types.json`) |
| `pipeline/site_data.py` | Packs a build into the compact file the page loads |
| `pipeline/card_images.py` | Downloads card images and packs them into sprite sheets (`--append` adds only new cards) |
| `pipeline/update.sh` | Runs the full daily refresh |
