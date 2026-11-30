"""Turn cached Limitless One Piece tournaments into the raw build format used by site_data.py.

Usage: python3 -I onepiece_build.py --cache ../data/cache/op --since 2026-06-08 --until 2026-11-29 \
           --types ../data/op_cards.json --out ../data/op.raw.json
Cards are keyed "Name (SET-NUM)" because many different cards share a name. The leader is the archetype and
sits in the main list as its own group. Images come from Limitless' card image server.
"""
import argparse, gzip, json
from collections import Counter, defaultdict
from pathlib import Path

SECTIONS = {"leader": "Leader", "character": "Characters", "event": "Events", "stage": "Stages"}
IMG = "https://limitlesstcg.nyc3.digitaloceanspaces.com/one-piece/{s}/{s}-{n}_EN.webp"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} Place"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--types", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    events, decks, matches, types = [], [], [], {}
    leader_ids = defaultdict(set)
    for f in sorted(Path(a.cache).glob("*.json.gz")):
        d = json.loads(gzip.decompress(f.read_bytes()))
        t = d["tournament"]; day = t["date"][:10]
        if "standings" not in d or not (a.since <= day <= a.until): continue
        eid, etype = len(events), "challenge" if t["players"] >= 64 else "league"  # shown as 64+ / 24-63 players
        arch_of, n = {}, 0
        for s in d["standings"]:
            dl = s.get("decklist") or {}
            if not dl.get("leader") and not (s.get("deck") or {}).get("name"): continue
            main_ = []
            for sec, group in SECTIONS.items():
                items = ([dl[sec]] if dl.get(sec) else []) if sec == "leader" else dl.get(sec) or []
                for c in items:
                    code = f"{c.get('set', '')}-{c.get('number', '')}"
                    key = f"{c['name']} ({code})"
                    types.setdefault(key, {"type": f"{group} — {group.rstrip('s')}", "cost": "", "cmc": 0, "colors": "",
                                           "img": IMG.format(s=c.get("set", ""), n=c.get("number", "")), "id": code})
                    main_.append([c.get("count", 1), key])
            deck = s.get("deck") or {}
            leader = deck.get("name") or dl["leader"]["name"]
            lid = deck.get("id") or f"{dl['leader'].get('set')}-{dl['leader'].get('number')}"
            leader_ids[leader].add(lid)
            arch_of[s["player"]] = (leader, lid)
            rec, place = s.get("record") or {}, s.get("placing")
            decks.append({"event": eid, "date": day, "type": etype, "player": s.get("name") or s["player"],
                          "result": ordinal(place) if place else "", "record": [rec.get("wins", 0), rec.get("losses", 0), rec.get("ties", 0)],
                          "archetype": (leader, lid), "colors": "", "matched": "rule", "main": main_, "side": []})
            n += 1
        events.append({"id": eid, "name": t["name"], "date": day, "type": etype, "url": f"https://play.limitlesstcg.com/tournament/{t['id']}", "decks": n})
        for p in d.get("pairings") or []:
            p1, p2 = p.get("player1"), p.get("player2")
            if p1 in arch_of and p2 in arch_of:
                w = p.get("winner")
                matches.append({"event": eid, "a": arch_of[p1], "b": arch_of[p2], "games": [1, 0] if w == p1 else [0, 1] if w == p2 else [0, 0]})
    # Several leaders share a name (different colors): add the card number only where needed.
    label = lambda la: la[0] if len(leader_ids[la[0]]) == 1 else f"{la[0]} ({la[1]})"
    for d in decks: d["archetype"] = label(d["archetype"])
    for m in matches: m["a"], m["b"] = label(m["a"]), label(m["b"])
    Path(a.types).write_text(json.dumps(types, separators=(",", ":"), ensure_ascii=False))
    out = {"format": "One Piece", "since": a.since, "until": a.until, "events": events, "decks": decks, "matches": matches}
    Path(a.out).write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{len(events)} events, {len(decks)} decks, {len(matches)} matches, {len(types)} cards")
    for arch, k in Counter(d["archetype"] for d in decks).most_common(8):
        print(f"  {arch:30} {k / len(decks) * 100:5.1f}%")


if __name__ == "__main__":
    main()
