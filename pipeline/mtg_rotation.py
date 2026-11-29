"""List the Magic cards that leave Standard at the next rotation (data/rotation.json -> "standard").

Usage: python3 -I mtg_rotation.py --rotation ../data/rotation.json --out ../data/rotation_mtg.json
A card rotates when it is Standard-legal now and none of its printings is in a set that stays,
so reprints in Foundations or a newer set are not flagged. Uses Scryfall's sets and search APIs.
"""
import argparse, json, time, urllib.parse, urllib.request
from pathlib import Path

UA = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json"}


def get(url):
    data = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60))
    time.sleep(0.12)
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rotation", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rot = json.loads(Path(a.rotation).read_text())["standard"]
    leaving = set(rot["leaving"])
    # Sets that stay: Standard expansions and core sets released after the newest leaving set.
    # Commander decks, Masters sets, Modern Horizons and promos reprint Standard cards without making them
    # Standard-legal, so they don't count.
    sets = get("https://api.scryfall.com/sets")["data"]
    newest_leaving = max(s["released_at"] for s in sets if s["code"] in leaving)
    staying = {s["code"] for s in sets if s.get("set_type") in ("expansion", "core") and s.get("released_at", "") > newest_leaving and s["code"] not in leaving and not s.get("digital")}
    q = "legal:standard " + " ".join(f"-in:{s}" for s in sorted(staying))
    names, url = [], "https://api.scryfall.com/cards/search?q=" + urllib.parse.quote(q)
    while url:
        r = get(url)
        names += [c["name"] for c in r["data"]]
        url = r.get("next_page") if r.get("has_more") else None
    Path(a.out).write_text(json.dumps({"date": rot["date"], "label": rot["label"], "confirmed": rot["confirmed"], "staying": sorted(staying), "names": sorted(set(names))}, indent=0))
    print(f"{len(staying)} sets stay ({', '.join(sorted(staying))}); {len(set(names))} cards rotate on {rot['date']}")


if __name__ == "__main__":
    main()
