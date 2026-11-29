"""Fetch Yu-Gi-Oh! TCG tournament decklists ("Tournament Meta Decks") from YGOPRODeck into a cache.

Usage: python3 -I ygo_fetch.py --cache ../data/cache/ygo --since 2026-06-08
Keeps decks.json.gz (one entry per deck, keyed by deck number) and cards.json (passcode -> card info).
YGOPRODeck asks clients to stay under 20 requests a second and to store what they fetch; this script
makes about 4 requests a second and only re-reads pages until it reaches decks it already has.
"""
import argparse, gzip, html, json, re, time, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

UA = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json"}
DATE = re.compile(r"Tournament:\s*(.*?)\s*(?:&ndash;|–|-)\s*([A-Z][a-z]+ \d{1,2}(?:st|nd|rd|th)? \d{4})")


def get(url):
    req = urllib.request.Request(url, headers=UA)
    data = json.load(urllib.request.urlopen(req, timeout=60))
    time.sleep(0.25)
    return data


def tdate(desc):
    m = DATE.search(re.sub(r"<[^>]+>", " ", desc or ""))
    if not m: return None, None
    d = re.sub(r"(\d)(st|nd|rd|th)", r"\1", m[2])
    return html.unescape(m[1]).strip(), datetime.strptime(d, "%B %d %Y").strftime("%Y-%m-%d")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True)
    dpath, cpath = cache / "decks.json.gz", cache / "cards.json"
    decks = json.loads(gzip.decompress(dpath.read_bytes())) if dpath.exists() else {}
    cards = json.loads(cpath.read_text()) if cpath.exists() else {}

    offset, known_pages, added = 0, 0, 0
    while True:
        page = get(f"https://ygoprodeck.com/api/decks/getDecks.php?format={urllib.parse.quote('Tournament Meta Decks')}&limit=20&offset={offset}")
        if not page: break
        new, oldest = 0, None
        for x in page:
            name, day = tdate(x.get("deck_description"))
            day = day or None
            oldest = min(oldest or "9999", day or "9999")
            k = str(x["deckNum"])
            if k in decks: continue
            if not day or day < a.since: continue
            decks[k] = {"name": x["deck_name"], "player": x.get("tournamentPlayerName") or x.get("username"),
                        "event": x.get("tournamentName") or name, "date": day, "placement": x.get("tournamentPlacement"),
                        "players": x.get("tournamentPlayerCount"),
                        "main": json.loads(x["main_deck"]), "extra": json.loads(x["extra_deck"] or "[]"), "side": json.loads(x["side_deck"] or "[]")}
            new += 1
        added += new
        known_pages = known_pages + 1 if new == 0 else 0
        if (oldest and oldest < a.since) or known_pages >= 3: break
        offset += 20
    print(f"{added} new decks, {len(decks)} cached", flush=True)

    ids = sorted({i for d in decks.values() for i in d["main"] + d["extra"] + d["side"]})  # all, to pick up ban list changes
    for i in range(0, len(ids), 50):
        try:
            res = get("https://db.ygoprodeck.com/api/v7/cardinfo.php?id=" + ",".join(ids[i:i + 50]))
        except urllib.error.HTTPError:
            res = {"data": []}
        for c in res.get("data", []):
            imgs = c.get("card_images") or [{}]
            info = {"name": c["name"], "type": c.get("type", ""), "frame": c.get("frameType", ""), "race": c.get("race", ""),
                    "attribute": c.get("attribute", ""), "level": c.get("level") or c.get("linkval") or 0, "img": imgs[0].get("image_url", ""),
                    "ban": {"Forbidden": "forbidden", "Limited": "limited", "Semi-Limited": "semi"}.get((c.get("banlist_info") or {}).get("ban_tcg"), "")}
            cards[str(c["id"])] = info
            for alt in imgs:  # alternate artworks share the card but have their own passcode
                cards[str(alt.get("id"))] = info
    print(f"{len(cards)} cards known, {len(set(ids) - set(cards))} unresolved", flush=True)
    dpath.write_bytes(gzip.compress(json.dumps(decks, separators=(",", ":")).encode()))
    cpath.write_text(json.dumps(cards, separators=(",", ":")))


if __name__ == "__main__":
    main()
