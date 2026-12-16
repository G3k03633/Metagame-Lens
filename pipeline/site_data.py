"""Pack build.py output into the compact file the page loads.

Usage: python3 -I site_data.py --raw ../data/modern.raw.json --rules <MTGOFormatData repo> --out ../data/modern.json
"""
import argparse, json, re, sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parent))  # -I leaves the script folder off the path
import arch_merge
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

TYPES = {"league": 0, "challenge": 1, "paper": 2, "mtgo-other": 3}
BASICS = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}


def load_json(path):
    return json.loads(re.sub(r",(\s*[\]}])", r"\1", Path(path).read_text(encoding="utf-8")))


def ban_of(t, fmt):
    """'banned', 'notlegal', 'forbidden', 'limited', 'semi' or '' for this card in this format."""
    if t.get("ban"):
        return t["ban"]
    legal = (t.get("legal") or {}).get(fmt.lower(), "")
    return {"banned": "banned", "not_legal": "notlegal", "restricted": "limited"}.get(legal, "")


def top_finish(d):
    res = d.get("result") or ""
    if res in ("Top 4", "Top 8"):  # Yu-Gi-Oh! placements
        return True
    if d["type"] == "league" and res in ("", "5-0"):  # MTGO 5-0 league lists
        return True
    m = re.match(r"^(\d+)(st|nd|rd|th) Place", d.get("result") or "")
    return bool(m) and int(m[1]) <= 8


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--rules", help="MTGOFormatData repo (Magic only; supplies land names)")
    ap.add_argument("--types", help="card_types.json from card_types.py; marks lands by type line")
    ap.add_argument("--rotation", help="data/rotation.json; adds upcoming-rotation dates for formats listed there")
    ap.add_argument("--rotation-names", help="Magic: data/rotation_mtg.json from mtg_rotation.py")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    raw = json.loads(Path(a.raw).read_text(encoding="utf-8"))
    # Fold duplicate archetype names together (see arch_merge.py) and remember which names each one absorbed.
    merged = arch_merge.merge(raw, Path(__file__).resolve().parent.parent / "data" / "archetype_merges.json")
    aka = defaultdict(Counter)
    for d in raw["decks"]:
        if d.get("archetype_was") and d["archetype_was"] != d["archetype"]:
            aka[d["archetype"]][d["archetype_was"]] += 1
    if merged:
        print(f"merged {len(merged)} archetype names: " + ", ".join(f"{x} -> {t}" for x, t in list(merged.items())[:6]) + (" ..." if len(merged) > 6 else ""))
    land_names = ({c["Name"] for c in load_json(Path(a.rules) / "Formats" / "card_colors.json")["Lands"]} | BASICS) if a.rules else set()
    if a.types and Path(a.types).exists():
        types = json.loads(Path(a.types).read_text(encoding="utf-8"))
        land_names |= {n for n, t in types.items() if "Land" in (t.get("type") or "").split(" // ")[0]}
    else:
        types = {}
    has_text = any(isinstance(t, dict) and (t.get("text") or "points" in t) for t in types.values())

    arch_count = Counter(d["archetype"] for d in raw["decks"])
    archs = [n for n, _ in arch_count.most_common()]
    arch_ix = {n: i for i, n in enumerate(archs)}
    arch_colors = defaultdict(Counter)
    for d in raw["decks"]:
        arch_colors[d["archetype"]][d["colors"]] += 1

    # Upcoming rotation: Magic Standard by card name (mtg_rotation.py), Pokémon by the sets a card was seen in.
    rot_info, rot_names, rot_sets = None, set(), set()
    if a.rotation and Path(a.rotation).exists():
        key = {"standard": "standard", "pokémon standard": "ptcg"}.get(raw["format"].lower())
        cfg = json.loads(Path(a.rotation).read_text()).get(key) if key else None
        if cfg:
            rot_info = {k: cfg[k] for k in ("date", "label", "confirmed")}
            rot_sets = set(cfg.get("leaving") or [])
            if key == "standard" and a.rotation_names and Path(a.rotation_names).exists():
                rot_names = set(json.loads(Path(a.rotation_names).read_text())["names"])
    def rotates(c):
        if not rot_info: return ""
        if rot_names: return rot_info["date"] if c in rot_names else ""
        t = types.get(c) if a.types else None
        sets = set((t or {}).get("sets") or ([t.get("set")] if t and t.get("set") else []))
        basic_energy = "Basic" in (t or {}).get("type", "") and (t or {}).get("type", "").startswith("Energy")
        return rot_info["date"] if sets and sets <= rot_sets and not basic_energy else ""

    cards, card_ix, players, player_ix, results, result_ix = [], {}, [], {}, [], {}
    def ix(table, index, key):
        if key not in index:
            index[key] = len(table); table.append(key)
        return index[key]

    decks = []
    for d in raw["decks"]:
        rec = d["record"] or [0, 0, 0]
        flat = lambda lst: [v for cnt, name in lst for v in (ix(cards, card_ix, name), cnt)]
        decks.append([d["event"], arch_ix[d["archetype"]], ix(players, player_ix, d["player"]), ix(results, result_ix, d.get("result") or ""),
                      rec[0], rec[1], 1 if top_finish(d) else 0, {"rule": 0, "fallback": 1}.get(d["matched"], 2), flat(d["main"]), flat(d["side"])])
    events = [[e["date"], TYPES[e["type"]], e["name"]] for e in raw["events"]]
    matches = []
    for m in raw["matches"]:
        g1, g2 = m["games"][0], m["games"][1]
        matches.append([m["event"], arch_ix[m["a"]], arch_ix[m["b"]], 1 if g1 > g2 else 2 if g2 > g1 else 0])
    out = {"format": raw["format"], "end": raw["until"], "built": date.today().isoformat(),
           "source": "MTGO and Melee results via MTGODecklistCache (Jiliac fork); archetypes from MTGOFormatData",
           "archs": [[n, arch_colors[n].most_common(1)[0][0]] + ([[x for x, _ in aka[n].most_common()]] if aka[n] else []) for n in archs],
           "cards": cards,
           "meta": [[(types.get(c) or {}).get("type", ""), (types.get(c) or {}).get("cost", ""), (types.get(c) or {}).get("cmc", 0), (types.get(c) or {}).get("colors", ""),
                     (types.get(c) or {}).get("set", "") + (" " + str((types.get(c) or {}).get("number", "")) if (types.get(c) or {}).get("number") else "") or str((types.get(c) or {}).get("id", "")),
                     ban_of(types.get(c) or {}, raw["format"]), (types.get(c) or {}).get("banDate", ""), rotates(c)]
                    + ([(types.get(c) or {}).get("text", ""), (types.get(c) or {}).get("might", ""), " / ".join((types.get(c) or {}).get("tags") or []), (types.get(c) or {}).get("points", "")]
                       if has_text else []) for c in cards],
           "rotation": rot_info,
           "lands": [i for i, c in enumerate(cards) if c in land_names],
           "players": players, "results": results, "events": events, "decks": decks, "matches": matches}
    Path(a.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"{len(decks)} decks, {len(archs)} archetypes, {len(cards)} cards, {len(matches)} matches -> {Path(a.out).stat().st_size/1e6:.2f} MB")


if __name__ == "__main__":
    main()
