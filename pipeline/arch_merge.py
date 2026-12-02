"""Clean up archetype labels in a raw build before site_data.py packs it.

The labels come from other people's classifiers (MTGOFormatData rules for Magic, Limitless and YGOPRODeck names for the
other games). They often split one deck into several names: a Magic deck that splashes a colour gets its own name
(Dimir Frog vs Esper Frog), and two rule sets can describe the same list (Rakdos Affinity vs Rakdos Graveyard).

Each archetype becomes a vector of card -> (share of its lists playing it) x (average copies), main deck only, basic
lands left out. Going from the most played archetype down, each one either stays or merges into the most similar
archetype already kept, when the two are similar enough:
  Magic       cosine >= 0.85
  Pokemon     cosine >= 0.93 and one name's words contain the other's (Alakazam / Alakazam Dudunsparce)
  Yu-Gi-Oh!   cosine >= 0.88 and one name's words contain the other's (Elfnote / Synchron Elfnote)
  Riftbound, One Piece: named by champion or leader, never merged automatically
Unclassified buckets are never merge targets; in Magic, each unclassified deck is moved to the closest named archetype
when its own list is at least 0.75 similar to that archetype's.

data/archetype_merges.json can force merges or block them, per format (lower-case format name):
  {"modern": {"merge": {"From name": "To name"}, "keep": ["Name never merged away"]}}
"""
import json, math, re
from collections import Counter, defaultdict
from pathlib import Path

BASIC = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}
UNCLASSIFIED = re.compile(r"\(unclassified\)|^unknown$|^other$", re.I)
RULES = {  # format family -> (min cosine, need name containment)
    "mtg": (0.85, False),
    "ptcg": (0.93, True),
    "ygo": (0.88, True),
}


def family(fmt):
    f = fmt.lower()
    if f.startswith("pok"):
        return "ptcg"
    if "yu-gi-oh" in f:
        return "ygo"
    if f in ("riftbound", "one piece"):
        return None
    return "mtg"


def is_basic(c):
    return c in BASIC or c.startswith("Snow-Covered ") or c.startswith("Basic ")


def vec_of(lists):
    play, copies = Counter(), Counter()
    for m in lists:
        for k, c in m:
            if not is_basic(c):
                play[c] += 1
                copies[c] += k
    n = len(lists) or 1
    return {c: (play[c] / n) * (copies[c] / play[c]) for c in play}


def deck_vec(m):
    v = Counter()
    for k, c in m:
        if not is_basic(c):
            v[c] += k
    return v


def cos(u, v):
    dot = sum(u[c] * v[c] for c in u.keys() & v.keys())
    nu, nv = math.sqrt(sum(x * x for x in u.values())), math.sqrt(sum(x * x for x in v.values()))
    return dot / (nu * nv) if nu and nv else 0.0


def words(name):
    return set(re.sub(r"\([^)]*\)", " ", name.lower()).replace("'s", "").split())


def merge(raw, overrides_path=None, min_lists=5):
    """Relabel raw["decks"] and raw["matches"] in place. Returns {merged name: target name}."""
    fam = family(raw["format"])
    over = {}
    if overrides_path and Path(overrides_path).exists():
        over = json.loads(Path(overrides_path).read_text()).get(raw["format"].lower(), {})
    forced, keep = over.get("merge", {}), set(over.get("keep", []))
    count = Counter(d["archetype"] for d in raw["decks"])
    mapping = dict(forced)

    if fam in RULES:
        min_sim, need_words = RULES[fam]
        lists = defaultdict(list)
        for d in raw["decks"]:
            if d.get("main"):
                lists[d["archetype"]].append(d["main"])
        vec = {a: vec_of(ls) for a, ls in lists.items() if len(ls) >= min_lists}
        order = sorted(vec, key=lambda a: (bool(UNCLASSIFIED.search(a)), -count[a]))
        kept = []
        for a in order:
            if a in mapping:
                continue
            best, bs = None, 0.0
            if a not in keep:
                for b in kept:
                    if UNCLASSIFIED.search(b):
                        continue
                    if need_words and not (words(a) <= words(b) or words(b) <= words(a)):
                        continue
                    s = cos(vec[a], vec[b])
                    if s >= min_sim and s > bs:
                        best, bs = b, s
            if best:
                mapping[a] = best
            else:
                kept.append(a)
        # Magic: move single unclassified decks to the archetype they clearly belong to.
        if fam == "mtg":
            named = {a: vec[a] for a in kept if not UNCLASSIFIED.search(a)}
            for d in raw["decks"]:
                if UNCLASSIFIED.search(d["archetype"]) and d.get("main"):
                    dv = deck_vec(d["main"])
                    best, bs = None, 0.0
                    for a, v in named.items():
                        s = cos(dv, v)
                        if s > bs:
                            best, bs = a, s
                    if best and bs >= 0.75:
                        d["archetype_was"] = d["archetype"]
                        d["archetype"] = best

        # A bucket emptied by those moves maps to where most of its decks went, so match records still resolve.
        if fam == "mtg":
            left = Counter(d["archetype"] for d in raw["decks"])
            went = defaultdict(Counter)
            for d in raw["decks"]:
                if d.get("archetype_was") and UNCLASSIFIED.search(d["archetype_was"]):
                    went[d["archetype_was"]][d["archetype"]] += 1
            for name, dest in went.items():
                if not left[name] and name not in mapping:
                    mapping[name] = dest.most_common(1)[0][0]

    def final(n):
        seen = set()
        while n in mapping and n not in seen:
            seen.add(n)
            n = mapping[n]
        return n

    for d in raw["decks"]:
        t = final(d["archetype"])
        if t != d["archetype"]:
            d.setdefault("archetype_was", d["archetype"])
            d["archetype"] = t
    for m in raw.get("matches", []):
        for k in ("a", "b"):
            if m.get(k):
                m[k] = final(m[k])
    return {a: final(a) for a in mapping}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Show which archetypes would merge, without writing anything.")
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--overrides", default=str(Path(__file__).resolve().parent.parent / "data" / "archetype_merges.json"))
    a = ap.parse_args()
    for p in a.raw:
        raw = json.load(open(p))
        before = Counter(d["archetype"] for d in raw["decks"])
        m = merge(raw, a.overrides)
        after = Counter(d["archetype"] for d in raw["decks"])
        moved = sum(1 for d in raw["decks"] if d.get("archetype_was") and UNCLASSIFIED.search(d["archetype_was"]) and not UNCLASSIFIED.search(d["archetype"]))
        print(f"== {raw['format']}: {len(before)} -> {len(after)} archetypes, {moved} unclassified decks placed")
        for x, t in sorted(m.items(), key=lambda kv: -before[kv[0]]):
            print(f"   {x} ({before[x]})  ->  {t}")
