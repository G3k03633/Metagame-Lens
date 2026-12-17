"""Fetch Yu-Gi-Oh! Edison format tournament decklists from Format Library into a cache shaped like ygo_fetch.py's.

Usage: python3 -I edison_fetch.py --cache ../data/cache/yge --since 2024-12-01
Format Library (formatlibrary.com) collects the top cuts of community Edison events (Edison World Championship
qualifiers, Pandora's Box Regionals and so on). Card details (text, type, images) come from YGOPRODeck by passcode,
and the March 2010 Forbidden & Limited list comes from Format Library. Each deck and event is fetched once and cached.
"""
import argparse, gzip, json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves the script folder off the path
from ygo_fetch import fetch_cards

UA = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json"}
API = "https://formatlibrary.com/api/"
BAN = {"forbidden": "forbidden", "limited": "limited", "semi-limited": "semi"}


def get(path):
    req = urllib.request.Request(API + path, headers=UA)
    data = json.load(urllib.request.urlopen(req, timeout=60))
    time.sleep(0.3)
    return data


def passcode(card):
    a = str(card.get("artworkId") or "").lstrip("0")
    return a or f"fl{card.get('id')}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True)
    dpath, cpath, epath = cache / "decks.json.gz", cache / "cards.json", cache / "events.json"
    decks = json.loads(gzip.decompress(dpath.read_bytes())) if dpath.exists() else {}
    cards = json.loads(cpath.read_text()) if cpath.exists() else {}
    events = json.loads(epath.read_text()) if epath.exists() else {}

    listed, page = [], 1
    while True:  # newest first; stop once a page reaches past the window
        try:
            rows = get(f"decks?page={page}&limit=100&sort=publishDate:desc&filter=format:eq:Edison,origin:eq:event")
        except urllib.error.HTTPError:
            break
        if not rows or not isinstance(rows, list): break
        listed += [r for r in rows if (r.get("publishDate") or "")[:10] >= a.since]
        if (rows[-1].get("publishDate") or "")[:10] < a.since: break
        page += 1

    names, added = {}, 0
    for r in listed:
        k = str(r["id"])
        ab = r.get("eventAbbreviation") or ""
        if ab and ab not in events:
            try:
                e = get("events/" + urllib.parse.quote(ab)).get("event") or {}
            except urllib.error.HTTPError:
                e = {}
            events[ab] = {"name": e.get("name") or ab, "size": e.get("size"), "date": (e.get("endDate") or r["publishDate"])[:10],
                          "url": f"https://formatlibrary.com/events/{ab}", "community": e.get("communityName") or r.get("communityName")}
        if k in decks: continue
        try:
            d = get(f"decks/{k}")
        except urllib.error.HTTPError:
            continue
        ids = {}
        for part in ("main", "extra", "side"):
            ids[part] = []
            for c in d.get(part) or []:
                p = passcode(c); ids[part].append(p); names[p] = c.get("name") or ""
        ev = events.get(ab, {})
        decks[k] = {"name": r.get("deckTypeName") or "Other", "player": r.get("builderName") or "", "event": ev.get("name") or ab,
                    "date": ev.get("date") or r["publishDate"][:10], "placement": r.get("placement"), "players": ev.get("size"),
                    "url": f"https://formatlibrary.com/decks/{k}", **ids}
        added += 1
    print(f"{added} new decks, {len(decks)} cached, {len(events)} events", flush=True)

    ids = sorted({i for d in decks.values() for i in d["main"] + d["extra"] + d["side"] if not i.startswith("fl")})
    fetch_cards(ids, cards)
    for p, n in names.items():  # anything YGOPRODeck doesn't know keeps Format Library's name
        cards.setdefault(p, {"name": n})
    try:
        bl = get("banlists/march-2010?category=TCG")
        ban = {x["cardName"]: BAN.get(x.get("restriction"), "") for kind in ("forbidden", "limited", "semiLimited") for x in bl.get(kind) or []}
    except (urllib.error.HTTPError, KeyError):
        ban = None
    if ban:
        for c in cards.values():
            c["ban"] = ban.get(c.get("name"), "")
    print(f"{len(cards)} cards known, {len(set(ids) - set(cards))} unresolved", flush=True)
    dpath.write_bytes(gzip.compress(json.dumps(decks, separators=(",", ":")).encode()))
    cpath.write_text(json.dumps(cards, separators=(",", ":")))
    epath.write_text(json.dumps(events, separators=(",", ":")))


if __name__ == "__main__":
    main()
