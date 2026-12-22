"""Turn cached YGOPRODeck tournament decks into the raw build format used by site_data.py.

Usage: python3 -I ygo_build.py --cache ../data/cache/ygo --since 2026-06-08 --until 2026-11-28 \
           --types ../data/ygo_cards.json --out ../data/ygo.raw.json
Only top-cut decklists are published, with no match records, so the site shows share and card data
for Yu-Gi-Oh! but not win rates or matchups. The Extra Deck is kept in the main list and grouped by type.
"""
import argparse, gzip, json
from collections import Counter
from pathlib import Path

PLACE = {"Winner": "1st Place", "Runner-Up": "2nd Place"}
EXTRA = ("fusion", "synchro", "xyz", "link")


NOT_DECKS = {"Call of the Haunted"}  # YGOPRODeck archetype tags that mark support cards, not a deck


def casual_decks(decks_in, cards):
    """Casual uploads have free-text names, so name each deck by the archetypes its cards belong to (YGOPRODeck's
    archetype tags), leaving out staple archetypes most decks splash (like Mulcharmy hand traps), and keep only lists
    with legal sizes (40-60 main deck cards, at most 15 Extra and 15 Side) and at most 150 points by today's points:
    points change several times a year, so many lists that were legal when uploaded now count a little over 100."""
    def arch_counts(d):
        c = Counter()
        for i in d["main"] + d["extra"]:
            ar = cards.get(i, {}).get("archetype")
            if ar and ar not in NOT_DECKS: c[ar] += 1
        return c
    legal = {}
    for k, d in decks_in.items():
        pts = sum(cards.get(i, {}).get("points") or 0 for i in d["main"] + d["extra"] + d["side"])
        if 40 <= len(d["main"]) <= 60 and len(d["extra"]) <= 15 and len(d["side"]) <= 15 and pts <= 150 and all(i in cards for i in d["main"]):
            legal[k] = (d, arch_counts(d))
    spread = Counter(ar for _, c in legal.values() for ar, n in c.items() if n >= 2)
    staple = {ar for ar, n in spread.items() if n > 0.2 * len(legal)}
    out = {}
    for k, (d, c) in legal.items():
        top = [(ar, n) for ar, n in c.most_common() if ar not in staple] or c.most_common()
        if not top or top[0][1] < 6:
            name = "Rogue"
        elif len(top) > 1 and top[1][1] >= 6 and top[1][1] >= 0.5 * top[0][1]:
            name = f"{top[0][0]} {top[1][0]}"
        else:
            name = top[0][0]
        out[k] = {**d, "name": name}
    print(f"casual: {len(out)} of {len(decks_in)} uploads are legal lists; staple archetypes left out of names: {', '.join(sorted(staple)) or 'none'}")
    return out


def place(p):
    """YGOPRODeck gives "Winner", "Top 8" and so on; Format Library gives a number."""
    if isinstance(p, int) or (isinstance(p, str) and p.isdigit()):
        n = int(p)
        return {1: "1st Place", 2: "2nd Place"}.get(n) or ("Top 4" if n <= 4 else "Top 8" if n <= 8 else f"Top {1 << (n - 1).bit_length()}")
    return PLACE.get(p, p or "")


def stats(c):
    """Level, ATK and DEF in one line for monsters, e.g. "Level 4 · ATK 1800 / DEF 1000"."""
    if c.get("atk") is None: return ""
    fr, lv = c.get("frame", ""), c.get("level") or 0
    head = f"Link-{c.get('link') or lv}" if "link" in fr else f"Rank {lv}" if "xyz" in fr else f"Level {lv}" if lv else ""
    if c.get("scale") is not None: head += f"{' · ' if head else ''}Scale {c['scale']}"
    return f"{head}{' · ' if head else ''}ATK {c['atk']}" + ("" if "link" in fr else f" / DEF {c.get('def') if c.get('def') is not None else '?'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--types", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--genesys", action="store_true", help="Genesys: no Forbidden & Limited list, cards carry points instead")
    ap.add_argument("--casual", action="store_true", help="casual Genesys uploads: name decks by their cards' archetypes, keep legal lists only")
    ap.add_argument("--edison", action="store_true", help="Edison: Format Library decks (edison_fetch.py), March 2010 list")
    a = ap.parse_args()
    decks_in = json.loads(gzip.decompress((Path(a.cache) / "decks.json.gz").read_bytes()))
    cards = json.loads((Path(a.cache) / "cards.json").read_text())
    name = lambda i: cards.get(i, {}).get("name") or f"Unknown card {i}"

    if a.casual:
        a.genesys = True
        decks_in = casual_decks(decks_in, cards)
    events, ev_ix, decks = [], {}, []
    for k, d in sorted(decks_in.items(), key=lambda kv: kv[1]["date"]):
        if not (a.since <= d["date"] <= a.until): continue
        key = (d["event"], d["date"], k if a.casual else "")
        if key not in ev_ix:
            ev_ix[key] = len(events)
            etype = "challenge" if a.edison else "league" if "regional" in (d["event"] or "").lower() else "challenge"  # shown as Regionals / Majors
            events.append({"id": len(events), "name": d["event"], "date": d["date"], "type": etype, "url": d.get("url") or f"https://ygoprodeck.com/deck/{k}", "decks": 0})
        e = ev_ix[key]; events[e]["decks"] += 1
        count = lambda ids: [[n, name(i)] for i, n in Counter(ids).items()]
        decks.append({"event": e, "date": d["date"], "type": events[e]["type"], "player": d["player"] or "",
                      "result": place(d["placement"]), "record": [0, 0, 0],
                      "archetype": d["name"], "colors": "", "matched": "rule",
                      "main": count(d["main"]) + count(d["extra"]), "side": count(d["side"])})
    # Card details in the shape site_data.py expects
    types = {}
    for i, c in cards.items():
        fr = c.get("frame", "")
        group = "Extra Deck" if any(x in fr for x in EXTRA) else c.get("type", "")
        types[c["name"]] = {"type": f"{group} — {c.get('type', '')}{' · ' + c['race'] if c.get('race') else ''}", "cost": "",
                            "cmc": c.get("level") or 0, "colors": "", "img": c.get("img", ""), "id": i, "ban": "" if a.genesys else c.get("ban", "")}
        if a.genesys: types[c["name"]]["points"] = c.get("points") or 0
        if c.get("text"): types[c["name"]]["text"] = c["text"].replace("\r\n", "\n")
        st = stats(c)
        if st: types[c["name"]]["might"] = st
    Path(a.types).write_text(json.dumps(types, separators=(",", ":"), ensure_ascii=False))
    out = {"format": "Yu-Gi-Oh! Genesys (casual)" if a.casual else "Yu-Gi-Oh! Genesys" if a.genesys else "Yu-Gi-Oh! Edison" if a.edison else "Yu-Gi-Oh! TCG", "since": a.since, "until": a.until, "events": events, "decks": decks, "matches": []}
    Path(a.out).write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{len(events)} events, {len(decks)} decks")


if __name__ == "__main__":
    main()
