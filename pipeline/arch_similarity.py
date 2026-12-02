"""Find archetypes in a raw build that play nearly the same cards (likely the same deck under two names).

Each archetype becomes a vector of card -> (share of its lists playing the card) x (average copies), main deck only,
with basic lands left out. Pairs whose cosine similarity is at least --min are printed, most similar first.
Run on one or more raw files: python3 arch_similarity.py ../data/modern.raw.json ../data/pauper.raw.json
"""
import argparse, json, math
from collections import Counter, defaultdict

BASIC = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes", "Snow-Covered Plains", "Snow-Covered Island",
         "Snow-Covered Swamp", "Snow-Covered Mountain", "Snow-Covered Forest"}


def vectors(raw, min_lists):
    by = defaultdict(list)
    for d in raw["decks"]:
        if d.get("main"):
            by[d["archetype"]].append(d["main"])
    out, n = {}, {}
    for a, lists in by.items():
        if len(lists) < min_lists:
            continue
        play, copies = Counter(), Counter()
        for m in lists:
            for k, c in m:
                if c in BASIC or c.startswith("Basic "):
                    continue
                play[c] += 1
                copies[c] += k
        out[a] = {c: (play[c] / len(lists)) * (copies[c] / play[c]) for c in play}
        n[a] = len(lists)
    return out, n


def cos(u, v):
    dot = sum(u[c] * v[c] for c in u.keys() & v.keys())
    nu, nv = math.sqrt(sum(x * x for x in u.values())), math.sqrt(sum(x * x for x in v.values()))
    return dot / (nu * nv) if nu and nv else 0.0


def pairs(raw, min_lists=8, min_sim=0.7):
    vec, n = vectors(raw, min_lists)
    names = sorted(vec, key=lambda a: -n[a])
    res = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            s = cos(vec[a], vec[b])
            if s >= min_sim:
                res.append((s, a, n[a], b, n[b]))
    return sorted(res, reverse=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--min", type=float, default=0.7)
    ap.add_argument("--lists", type=int, default=8)
    a = ap.parse_args()
    for p in a.raw:
        raw = json.load(open(p))
        print(f"== {raw['format']}")
        for s, x, nx, y, ny in pairs(raw, a.lists, a.min):
            print(f"  {s:.2f}  {x} ({nx})  ~  {y} ({ny})")
