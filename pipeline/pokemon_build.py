"""Turn cached Limitless tournaments into the raw build format used by site_data.py.

Usage: python3 -I pokemon_build.py --cache ../data/cache/ptcg --since 2026-09-06 --until 2026-11-28 \
           --cards ../data/ptcg_cards.json --out ../data/ptcg.raw.json
Pokémon are keyed "Name SET" (the same name can be a different card in another set); Trainers and
Energy are keyed by name. Card details and image links come from the Pokémon TCG API (cached in --cards).
"""
import argparse, gzip, json, time, urllib.parse, urllib.request
from collections import Counter
from pathlib import Path

ENERGY = {"Grass": "G", "Fire": "R", "Water": "U", "Lightning": "L", "Psychic": "P", "Fighting": "F", "Darkness": "B", "Metal": "M", "Dragon": "N", "Colorless": "C"}
ORDER = "GRULPFBMNC"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} Place"


def limitless_img(st, num):
    return f"https://limitlesstcg.nyc3.digitaloceanspaces.com/tpci/{st}/{st}_{num.zfill(3) if num.isdigit() else num}_R_EN_SM.png"


def _query(keys, prints):
    q = " OR ".join(f'(set.ptcgoCode:{prints[k][1]} number:{prints[k][2]})' for k in keys)
    url = "https://api.pokemontcg.io/v2/cards?pageSize=250&select=name,supertype,subtypes,types,images,set,number&q=" + urllib.parse.quote(q)
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MetagameLens/0.1"}), timeout=60)).get("data", [])
        except Exception as e:
            print(f"  lookup error ({e}), retrying", flush=True)
            time.sleep(5 * (attempt + 1))
    return None


def lookup_cards(prints, cards_path):
    """prints: {key: (name, set, number, section)}. Fills type/colors/image from api.pokemontcg.io.
    Cards the API returned no match for are marked "missing" and not asked about again; cards whose
    lookup failed with a server error are left out of the cache so the next run retries them."""
    cards = json.loads(Path(cards_path).read_text()) if Path(cards_path).exists() else {}
    todo = [k for k in prints if k not in cards or ((not cards[k].get("img") or cards[k].get("src") == "limitless") and not cards[k].get("missing"))]
    print(f"{len(todo)} cards to look up", flush=True)
    for i in range(0, len(todo), 10):
        chunk = todo[i:i + 10]
        data = _query(chunk, prints)
        time.sleep(2.1)  # the API's keyless limit is about 30 requests a minute
        if data is None:
            continue
        found = {(c["set"].get("ptcgoCode"), c["number"]): c for c in data}
        for k in chunk:
            name, st, num, sec = prints[k]
            c = found.get((st, num))
            if c:
                sub = " ".join(c.get("subtypes") or [])
                cards[k] = {"type": f"{c['supertype']} — {sub}".strip(" —"), "cost": "", "cmc": 0,
                            "colors": "".join(ENERGY.get(t, "") for t in (c.get("types") or [])), "img": c["images"]["small"], "set": st, "number": num}
            else:
                kind = {"pokemon": "Pokémon", "trainer": "Trainer", "energy": "Energy"}[sec]
                basic = sec == "energy" and name.replace("Basic ", "").replace(" Energy", "") in ENERGY
                cards[k] = {"type": f"{kind}{' — Basic' if basic else ''}", "cost": "", "cmc": 0, "colors": "", "img": "", "set": st, "number": num, "missing": True}
    for k, (name, st, num, sec) in prints.items():  # no image from the API: use Limitless' scan of the same printing
        c = cards.get(k)
        if c is not None and (not c.get("img") or "images.pokemontcg.io" not in c["img"]) and st and num:
            c["img"], c["src"] = limitless_img(st, num), "limitless"
    for k, (name, st, num, sec) in prints.items():  # anything still unknown gets a basic entry for this build
        if k not in cards:
            kind = {"pokemon": "Pokémon", "trainer": "Trainer", "energy": "Energy"}[sec]
            cards[k] = {"type": kind, "cost": "", "cmc": 0, "colors": "", "img": limitless_img(st, num) if st and num else "", "set": st, "number": num, "src": "limitless"}
    Path(cards_path).write_text(json.dumps(cards, separators=(",", ":"), ensure_ascii=False))
    print(f"{sum(1 for k in prints if cards[k].get('img'))} of {len(prints)} cards have details", flush=True)
    return cards


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--cards", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    events, decks, matches, prints, seen_sets = [], [], [], {}, {}
    for f in sorted(Path(a.cache).glob("*.json.gz")):
        d = json.loads(gzip.decompress(f.read_bytes()))
        t = d["tournament"]; day = t["date"][:10]
        if "standings" not in d or not (a.since <= day <= a.until): continue
        eid = len(events)
        etype = "challenge" if t["players"] >= 128 else "league"  # shown as "128+ players" / "64-127 players"
        arch_of, n = {}, 0
        for s in d["standings"]:
            dl = s.get("decklist")
            if not dl: continue
            main_, colors = [], Counter()
            for sec in ("pokemon", "trainer", "energy"):
                for c in dl.get(sec) or []:
                    key = f"{c['name']} {c.get('set', '')}".strip() if sec == "pokemon" else c["name"]
                    prints.setdefault(key, (c["name"], c.get("set", ""), str(c.get("number", "")), sec))
                    seen_sets.setdefault(key, set()).add(c.get("set", ""))
                    main_.append([c["count"], key])
                    if sec == "energy":
                        e = c["name"].replace("Basic ", "").replace(" Energy", "")
                        if e in ENERGY: colors[ENERGY[e]] += c["count"]
            deck = s.get("deck") or {}
            arch = deck.get("name") or "Other"
            rec = s.get("record") or {}
            place = s.get("placing")
            arch_of[s["player"]] = arch
            decks.append({"event": eid, "date": day, "type": etype, "player": s.get("name") or s["player"],
                          "result": ordinal(place) if place else (f"Dropped round {s['drop']}" if s.get("drop") else ""),
                          "record": [rec.get("wins", 0), rec.get("losses", 0), rec.get("ties", 0)],
                          "archetype": arch, "colors": "".join(x for x in ORDER if x in colors), "matched": "rule" if deck.get("name") else "none",
                          "main": main_, "side": []})
            n += 1
        events.append({"id": eid, "name": t["name"], "date": day, "type": etype, "url": f"https://play.limitlesstcg.com/tournament/{t['id']}", "decks": n})
        for p in d.get("pairings") or []:
            p1, p2 = p.get("player1"), p.get("player2")
            if not p1 or not p2 or p1 not in arch_of or p2 not in arch_of: continue
            w = p.get("winner")
            games = [1, 0] if w == p1 else [0, 1] if w == p2 else [0, 0]
            matches.append({"event": eid, "round": p.get("round"), "a": arch_of[p1], "b": arch_of[p2], "games": games})
    cards = lookup_cards(prints, a.cards)
    for k, sets in seen_sets.items():  # every printing seen in lists, for rotation (a reprint in a newer set keeps a card legal)
        cards[k]["sets"] = sorted(x for x in sets if x)
    Path(a.cards).write_text(json.dumps(cards, separators=(",", ":"), ensure_ascii=False))
    out = {"format": "Pokémon Standard", "since": a.since, "until": a.until, "events": events, "decks": decks, "matches": matches}
    Path(a.out).write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{len(events)} events, {len(decks)} decks, {len(matches)} matches")
    n = len(decks)
    for arch, k in Counter(d["archetype"] for d in decks).most_common(10):
        print(f"  {arch:28} {k / n * 100:5.1f}%")


if __name__ == "__main__":
    main()
