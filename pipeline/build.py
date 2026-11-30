"""Build metagame data for one format from MTGODecklistCache-style tournament files.

Usage: python3 -I build.py --decks <cache repo> --rules <MTGOFormatData repo> --format Modern
                           --since 2026-09-27 --out ../data/modern.json
"""
import argparse, json, re, sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classify import Classifier  # noqa: E402

SOURCES = {"mtgo.com_limited_data": "mtgo", "melee.gg": "paper", "GetPaird": "paper", "topdeck.gg": "paper"}


def event_type(source, name):
    n = name.lower()
    if source == "mtgo":
        if "league" in n: return "league"
        if "challenge" in n: return "challenge"
        return "mtgo-other"
    return "paper"


SET_PREFIX = re.compile(r"^\[[A-Z0-9]{2,6}\]\s+")   # "[ZEN] Misty Rainforest"
NUM_SUFFIX = re.compile(r"\s+\(#\d+\)$")            # "Forest (#301)"
FOIL_SUFFIX = re.compile(r"\s+\*F\*$")              # "... (LCI) 105 *F*"
ALIASES_PATH = Path(__file__).resolve().parent.parent / "data" / "card_aliases.json"
ALIASES = json.loads(ALIASES_PATH.read_text(encoding="utf-8"))["aliases"] if ALIASES_PATH.exists() else {}
LEAD_COUNT = re.compile(r"^(\d{1,2})x?\s+(\D.*)$")
SET_SUFFIX = re.compile(r"\s+\([A-Za-z0-9]{2,6}\)(\s+\S+)?$")


def clean_cards(cards):
    """Strip set/collector suffixes some paper lists carry ("Arid Mesa (MH2) 244") and merge duplicates."""
    merged = {}
    for c in cards or []:
        raw_name = c["CardName"].strip()
        name, count = ALIASES.get(raw_name) or SET_SUFFIX.sub("", NUM_SUFFIX.sub("", SET_PREFIX.sub("", FOIL_SUFFIX.sub("", raw_name)))), c["Count"]
        name = ALIASES.get(name, name)
        lead = LEAD_COUNT.match(name)
        if lead:  # some lists put the count inside the name: "2 Blood Fountain"
            name, count = lead[2], int(lead[1]) * count
        if "/" in name and " // " not in name:  # "Fire/Ice" -> "Fire // Ice"
            name = " // ".join(part.strip() for part in name.split("/"))
        merged[name] = merged.get(name, 0) + count
    return [{"CardName": n, "Count": k} for n, k in merged.items()]


def parse_record(text):
    m = re.match(r"^(\d+)-(\d+)(?:-(\d+))?$", text or "")
    return (int(m[1]), int(m[2]), int(m[3] or 0)) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--decks", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--format", default="Modern")
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", default=date.today().isoformat())
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    clf = Classifier(Path(a.rules) / "Formats" / a.format)
    fmt = a.format.lower()
    decks, matches, events = [], [], []
    for src_dir, src in SOURCES.items():
        root = Path(a.decks) / "Tournaments" / src_dir
        for p in sorted(root.glob("*/*/*/*.json")):
            day = "-".join(p.parts[-4:-1])
            if not (a.since <= day <= a.until): continue
            if not p.name.lower().startswith(fmt + "-") and fmt not in p.name.lower(): continue
            d = json.loads(p.read_text(encoding="utf-8"))
            t = d["Tournament"]
            if (t.get("Formats") or "").lower() != fmt: continue
            et = event_type(src, t["Name"])
            eid = len(events)
            standings = {s["Player"]: s for s in d.get("Standings") or []}
            events.append({"id": eid, "name": t["Name"], "date": day, "type": et, "url": t.get("Uri"), "decks": len(d["Decks"])})
            arch_of = {}
            for dk in d["Decks"]:
                dk["Mainboard"], dk["Sideboard"] = clean_cards(dk.get("Mainboard")), clean_cards(dk.get("Sideboard"))
                c = clf.classify(dk)
                st = standings.get(dk["Player"])
                rec = (st["Wins"], st["Losses"], st["Draws"]) if st else parse_record(dk.get("Result"))
                arch_of[dk["Player"]] = c["archetype"]
                decks.append({"event": eid, "date": day, "type": et, "player": dk["Player"], "result": dk.get("Result"),
                              "record": rec, "archetype": c["archetype"], "colors": c["colors"], "matched": c["matched"],
                              "main": [[x["Count"], x["CardName"]] for x in dk.get("Mainboard") or []],
                              "side": [[x["Count"], x["CardName"]] for x in dk.get("Sideboard") or []]})
            for rnd in d.get("Rounds") or []:
                for m in rnd.get("Matches", []):
                    r = parse_record(m.get("Result"))
                    p1, p2 = arch_of.get(m["Player1"]), arch_of.get(m["Player2"])
                    if r and p1 and p2:
                        matches.append({"event": eid, "round": rnd.get("RoundName"), "a": p1, "b": p2, "games": r})

    out = {"format": a.format, "since": a.since, "until": a.until, "events": events, "decks": decks, "matches": matches}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

    # Console summary
    n = len(decks)
    print(f"{a.format} {a.since}..{a.until}: {len(events)} events, {n} decks, {len(matches)} matches with both decklists")
    print("events by type:", dict(Counter(e["type"] for e in events)))
    print("decks by type:", dict(Counter(d["type"] for d in decks)))
    print("classified:", dict(Counter(d["matched"] for d in decks)))
    wl = defaultdict(lambda: [0, 0])
    for d in decks:
        if d["type"] in ("challenge", "paper") and d["record"]:
            wl[d["archetype"]][0] += d["record"][0]; wl[d["archetype"]][1] += d["record"][1]
    print(f"\n{'archetype':32} {'share':>6} {'decks':>6} {'win% (challenge+paper, incl. mirrors)':>10}")
    for arch, k in Counter(d["archetype"] for d in decks).most_common(20):
        w, l = wl[arch]
        print(f"{arch:32} {k / n * 100:5.1f}% {k:6d}   {w / (w + l) * 100 if w + l else 0:5.1f}% ({w}-{l})")


if __name__ == "__main__":
    main()
