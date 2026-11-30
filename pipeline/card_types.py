"""Fetch type line, mana cost, mana value and colors from Scryfall for every card in a raw build, cached in a JSON file.

Usage: python3 -I card_types.py --raw ../data/modern.raw.json --cache ../data/card_types.json
Uses the /cards/collection endpoint (75 names per request) and waits between requests,
as Scryfall's API guidelines ask.
"""
import argparse, json, time, urllib.parse, urllib.request
from pathlib import Path

HEADERS = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json", "Content-Type": "application/json"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--cache", required=True)
    a = ap.parse_args()
    cache = json.loads(Path(a.cache).read_text()) if Path(a.cache).exists() else {}
    cache = {k: v for k, v in cache.items() if isinstance(v, dict) and "pioneer" in (v.get("legal") or {})}  # refetch older entries
    raw = json.loads(Path(a.raw).read_text(encoding="utf-8"))
    names = sorted({n for d in raw["decks"] for _, n in d["main"] + d["side"]} - set(cache))
    print(f"{len(names)} cards to look up")
    for i in range(0, len(names), 75):
        chunk = names[i:i + 75]
        body = json.dumps({"identifiers": [{"name": n.split(" // ")[0]} for n in chunk]}).encode()
        req = urllib.request.Request("https://api.scryfall.com/cards/collection", data=body, headers=HEADERS)
        res = json.load(urllib.request.urlopen(req, timeout=30))
        found = {}
        for c in res.get("data", []):
            face = (c.get("card_faces") or [{}])[0]
            info = {"type": c.get("type_line") or face.get("type_line", ""),
                    "cost": c.get("mana_cost") if c.get("mana_cost") is not None else face.get("mana_cost", ""),
                    "cmc": c.get("cmc", 0),
                    "colors": "".join(x for x in "WUBRG" if x in (c.get("colors") if c.get("colors") is not None else face.get("colors", []))),
                    "legal": {f: (c.get("legalities") or {}).get(f, "") for f in ("modern", "pioneer", "pauper", "standard")}}
            found[c["name"]] = info
            found[c["name"].split(" // ")[0]] = info
        for n in chunk:
            cache[n] = found.get(n) or found.get(n.split(" // ")[0]) or {}
        time.sleep(0.12)
    # Names Scryfall didn't know: try a fuzzy lookup and keep it as an alias only when Scryfall confirms the
    # alternate name (a flavor or foreign printed name). build.py applies the aliases on its next run.
    alias_path = Path(__file__).resolve().parent.parent / "data" / "card_aliases.json"
    aliases = json.loads(alias_path.read_text(encoding="utf-8")) if alias_path.exists() else {"aliases": {}}
    for n in [n for n in names if not cache.get(n, {}).get("type") and n not in aliases["aliases"]]:
        try:
            req = urllib.request.Request("https://api.scryfall.com/cards/named?fuzzy=" + urllib.parse.quote(n), headers=HEADERS)
            c = json.load(urllib.request.urlopen(req, timeout=30))
        except Exception:
            continue
        finally:
            time.sleep(0.12)
        alts = {c["name"], c.get("printed_name") or "", c.get("flavor_name") or ""} | {f.get("flavor_name") or "" for f in c.get("card_faces") or []}
        if n.lower() in {x.lower() for x in alts if x} and n != c["name"]:
            aliases["aliases"][n] = c["name"]
            print(f"alias: {n} -> {c['name']}")
    alias_path.write_text(json.dumps(aliases, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    Path(a.cache).write_text(json.dumps(cache, indent=0, sort_keys=True), encoding="utf-8")
    missing = [n for n, t in cache.items() if not t.get("type")]
    print(f"cached {len(cache)} cards, {len(missing)} not found: {missing[:8]}")


if __name__ == "__main__":
    main()
