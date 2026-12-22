"""Fetch Yu-Gi-Oh! TCG tournament decklists ("Tournament Meta Decks") from YGOPRODeck into a cache.

Usage: python3 -I ygo_fetch.py --cache ../data/cache/ygo --since 2026-06-08
       python3 -I ygo_fetch.py --cache ../data/cache/ygc --since 2025-01-01 --casual   (casual Genesys uploads)
       python3 -I ygo_fetch.py --cache ../data/cache/ygg --since 2026-06-08 --genesys   (Genesys format, with card points)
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


AGO = re.compile(r"(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago")
AGO_DAYS = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


def uploaded(text):
    """YGOPRODeck gives upload times like "16 hours ago" or "3 months ago"; turn that into a date (to the month for old decks)."""
    m = AGO.search(text or "")
    if not m: return None
    from datetime import date, timedelta
    return (date.today() - timedelta(days=int(m[1]) * AGO_DAYS[m[2]])).isoformat()


def fetch_cards(ids, cards, genesys=False):
    """Fill cards (passcode -> info) from YGOPRODeck for these passcodes, 50 per request."""
    for i in range(0, len(ids), 50):
        try:
            res = get("https://db.ygoprodeck.com/api/v7/cardinfo.php?id=" + ",".join(ids[i:i + 50]))
        except urllib.error.HTTPError:
            res = {"data": []}
        for c in res.get("data", []):
            imgs = c.get("card_images") or [{}]
            info = {"name": c["name"], "type": c.get("type", ""), "frame": c.get("frameType", ""), "race": c.get("race", ""),
                    "attribute": c.get("attribute", ""), "level": c.get("level") or c.get("linkval") or 0, "img": imgs[0].get("image_url", ""),
                    "ban": {"Forbidden": "forbidden", "Limited": "limited", "Semi-Limited": "semi"}.get((c.get("banlist_info") or {}).get("ban_tcg"), ""),
                    "text": c.get("desc", ""), "atk": c.get("atk"), "def": c.get("def"), "link": c.get("linkval"), "scale": c.get("scale"),
                    "archetype": c.get("archetype") or ""}
            if c["id"] and str(c["id"]) in cards and "points" in cards[str(c["id"])]: info["points"] = cards[str(c["id"])]["points"]
            cards[str(c["id"])] = info
            for alt in imgs:  # alternate artworks share the card but have their own passcode
                cards[str(alt.get("id"))] = info
        if genesys:  # points only come back when the request names the format
            try:
                pres = get("https://db.ygoprodeck.com/api/v7/cardinfo.php?misc=yes&format=genesys&id=" + ",".join(ids[i:i + 50]))
            except urllib.error.HTTPError:
                pres = {"data": []}
            for c in pres.get("data", []):
                pts = ((c.get("misc_info") or [{}])[0]).get("genesys_points")
                for alt in c.get("card_images") or [{"id": c["id"]}]:
                    if str(alt.get("id")) in cards:
                        cards[str(alt.get("id"))]["points"] = pts or 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--genesys", action="store_true", help="Genesys tournament decks, and each card's Genesys points")
    ap.add_argument("--casual", action="store_true", help="casual Genesys decks (format 'Genesys Decks'), dated by upload")
    ap.add_argument("--backfill", action="store_true", help="read every page inside the window, not just until known decks")
    a = ap.parse_args()
    if a.casual: a.genesys = True
    deck_format = "Genesys Decks" if a.casual else "Tournament Meta Decks (Genesys)" if a.genesys else "Tournament Meta Decks"
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True)
    dpath, cpath = cache / "decks.json.gz", cache / "cards.json"
    decks = json.loads(gzip.decompress(dpath.read_bytes())) if dpath.exists() else {}
    cards = json.loads(cpath.read_text()) if cpath.exists() else {}

    offset, known_pages, old_pages, added = 0, 0, 0, 0
    while True:
        try:
            page = get(f"https://ygoprodeck.com/api/decks/getDecks.php?format={urllib.parse.quote(deck_format)}&limit=20&offset={offset}")
        except urllib.error.HTTPError:  # past the last page
            break
        if not page or not isinstance(page, list): break
        new, in_window = 0, 0
        for x in page:
            name, day = (None, uploaded(x.get("submit_date"))) if a.casual else tdate(x.get("deck_description"))
            day = day or None
            if day and day >= a.since: in_window += 1
            k = str(x["deckNum"])
            if k in decks: continue
            if not day or day < a.since: continue
            decks[k] = {"name": x["deck_name"], "player": x.get("tournamentPlayerName") or x.get("username"),
                        "event": x.get("tournamentName") or name, "date": day, "placement": x.get("tournamentPlacement"),
                        "players": x.get("tournamentPlayerCount"),
                        "main": json.loads(x.get("main_deck") or "[]"), "extra": json.loads(x.get("extra_deck") or "[]"), "side": json.loads(x.get("side_deck") or "[]")}
            if a.casual: decks[k].update(event="YGOPRODeck upload", url=f"https://ygoprodeck.com/deck/{x.get('pretty_url') or k}")
            new += 1
        added += new
        # Decks are listed by upload date, not event date, so a late upload of an old event can sit among new ones:
        # stop after three pages with nothing new, or nothing inside the window.
        known_pages = known_pages + 1 if new == 0 else 0
        old_pages = old_pages + 1 if in_window == 0 else 0
        if (known_pages >= 3 and not a.backfill) or old_pages >= 3: break
        offset += 20
    print(f"{added} new decks, {len(decks)} cached", flush=True)

    ids = sorted({i for d in decks.values() for i in d["main"] + d["extra"] + d["side"]})  # all, to pick up ban list changes
    fetch_cards(ids, cards, a.genesys)
    print(f"{len(cards)} cards known, {len(set(ids) - set(cards))} unresolved", flush=True)
    dpath.write_bytes(gzip.compress(json.dumps(decks, separators=(",", ":")).encode()))
    cpath.write_text(json.dumps(cards, separators=(",", ":")))


if __name__ == "__main__":
    main()
