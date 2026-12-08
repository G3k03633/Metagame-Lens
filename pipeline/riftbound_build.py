"""Turn cached BoundRift events into the raw build format used by site_data.py.

Usage: python3 -I riftbound_build.py --cache ../data/cache/rb --since 2026-06-08 --until 2026-11-28 \
           --cards ../data/rb_cards.json --out ../data/rb.raw.json
Every player with a known legend becomes a deck (the legend is the archetype); only some players publish a
decklist, so most decks carry a record but no cards. Matchups come from BoundRift's per-event legend tallies.
Card types, domains, costs, rules text and images come from Riot's card gallery (playriftbound.com), with Riftcodex
(https://riftcodex.com) as a fallback, cached next to --cards.
"""
import argparse, gzip, html as htmllib, json, re, time, urllib.request
from collections import Counter
from pathlib import Path

DOMAIN = {"Fury": "R", "Calm": "G", "Mind": "U", "Body": "F", "Order": "L", "Chaos": "P"}
ORDER = "RGUFLP"
ZONE = {"Champion": "Champion", "Battlefields": "Battlefield", "Main Deck": None, "Rune Pool": "Rune"}


def norm(name):
    return re.sub(r"\s*\((Signature|Alternate Art|Overnumbered|Showcase|Promo|Foil)[^)]*\)\s*$", "", name).replace(" - ", ", ").strip().lower()


def rules_text(rich):
    """Card HTML -> plain text with line breaks; icon tokens such as :rb_might: are kept for the site to draw."""
    t = re.sub(r"<br\s*/?>|</p>|</li>", "\n", rich or "")
    t = re.sub(r"<li>", "\u2022 ", t)
    t = htmllib.unescape(re.sub(r"<[^>]+>", "", t))
    return "\n".join(x.strip() for x in t.split("\n") if x.strip())


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} Place"


def riftcodex(path):
    cards = json.loads(Path(path).read_text()) if Path(path).exists() and Path(path).stat().st_size > 2 else None
    if cards and time.time() - Path(path).stat().st_mtime < 3 * 86400:
        return cards
    items, page = [], 1
    while True:
        d = json.load(urllib.request.urlopen(urllib.request.Request(f"https://api.riftcodex.com/cards?size=100&page={page}", headers={"User-Agent": "MetagameLens/0.1"}), timeout=60))
        items += d.get("items") or []
        if page >= d.get("pages", 1): break
        page += 1; time.sleep(0.3)
    Path(path).write_text(json.dumps(items, separators=(",", ":"), ensure_ascii=False))
    return items


def riot_gallery(path):
    """Riot's official card gallery (riftbound.leagueoflegends.com) in the same shape as Riftcodex items.
    It has the newest sets first, so it is the main source; cached for 3 days."""
    if Path(path).exists() and time.time() - Path(path).stat().st_mtime < 3 * 86400:
        cached = json.loads(Path(path).read_text())
        if cached and "text" in cached[0]:  # older caches have no rules text
            return cached
    html = urllib.request.urlopen(urllib.request.Request("https://playriftbound.com/en-us/card-gallery/", headers={"User-Agent": "MetagameLens/0.1"}), timeout=90).read().decode("utf-8")
    data = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S).group(1))
    found = []
    def walk(x):
        if isinstance(x, dict):
            if "collectorNumber" in x and "name" in x and "set" in x: found.append(x); return
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(data)
    items = []
    for c in found:
        types = [t.get("label") for t in ((c.get("cardType") or {}).get("type") or [])]
        energy = (((c.get("energy") or {}).get("value") or {}).get("label"))
        val = lambda k: (((c.get(k) or {}).get("value") or {}).get("label"))
        rich = "".join(((c.get(k) or {}).get("richText") or {}).get("body", "") for k in ("text", "effect"))
        items.append({"name": c["name"], "riftbound_id": c.get("id", ""),
                      "classification": {"type": types[-1] if types else "", "domain": [d.get("label") for d in ((c.get("domain") or {}).get("values") or [])]},
                      "attributes": {"energy": int(energy) if (energy or "").isdigit() else None, "might": val("might"), "power": val("power")},
                      "text": {"rich": rich}, "tags": (c.get("tags") or {}).get("tags") or [],
                      "media": {"image_url": (c.get("cardImage") or {}).get("url", "")}})
    Path(path).write_text(json.dumps(items, separators=(",", ":"), ensure_ascii=False))
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--cards", required=True, help="Riftcodex card dump cache (refreshed every 3 days)")
    ap.add_argument("--types", required=True, help="output: card details keyed by deck card name, for site_data.py")
    ap.add_argument("--bans", default=str(Path(__file__).resolve().parent.parent / "data" / "bans" / "riftbound.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        gallery = riot_gallery(str(Path(a.cards).with_name("riot_gallery.json")))
    except Exception as e:
        print("Riot card gallery unavailable, using Riftcodex only:", e); gallery = []
    items = gallery + riftcodex(a.cards)  # gallery first: it wins ties below
    by_code, by_name, by_sub = {}, {}, {}
    for c in items:  # gallery first, then Riftcodex; within each, first printing wins
        by_code.setdefault(c["riftbound_id"].lower(), c)
        by_name.setdefault(norm(c["name"]), c)
        if (c.get("classification") or {}).get("type") == "Legend":  # Riot names legends by subtitle only ("Heart of the Tempest")
            by_sub.setdefault(norm(c["name"]), c)
    def find(code, name):
        return by_code.get((code or "").lower().replace("/", "-")) or by_name.get(norm(name))
    text_code, text_name = {}, {}
    for c in items:
        if ((c.get("text") or {}).get("rich") or "").strip():
            text_code.setdefault(c["riftbound_id"].lower(), c)
            text_name.setdefault(norm(c["name"]), c)
    def find_text(code, name):
        return text_code.get((code or "").lower().replace("/", "-")) or text_name.get(norm(name))

    types, legend_colors, code_name = {}, {}, {}
    # Chinese printings of runes carry Chinese names ("混沌符文", code "RAD·R05b·P·SC"); use the English rune name.
    rune_by_num = {}
    for c in items:
        m = re.search(r"-(r\d\d)", c["riftbound_id"].lower())
        if m and (c.get("classification") or {}).get("type") == "Rune":
            rune_by_num.setdefault(m.group(1), re.sub(r"\s*\(.*\)$", "", c["name"]))
    def english(c):
        if not re.search(r"[\u3000-\u9fff]", c["name"]): return c["name"]
        m = re.search(r"\b(R\d\d)", c.get("code") or "")
        return rune_by_num.get(m.group(1).lower(), c["name"]) if m else c["name"]
    def meta(key, c, zone):
        if key in types: return
        cl = (c or {}).get("classification") or {}
        kind = cl.get("type") or ""
        group = {"Champion": "Champion", "Battlefield": "Battlefields", "Rune": "Runes"}.get(zone) or {"Unit": "Units", "Spell": "Spells", "Gear": "Gear", "Battlefield": "Battlefields", "Rune": "Runes"}.get(kind, "Other")
        en = ((c or {}).get("attributes") or {}).get("energy")
        types[key] = {"type": f"{group} — {kind or zone or 'Card'}", "cost": f"{{{en}}}" if en is not None else "", "cmc": en or 0,
                      "colors": "".join(DOMAIN.get(x, "") for x in cl.get("domain") or []), "img": ((c or {}).get("media") or {}).get("image_url", "")}
        tc = find_text(*code_name.get(key, ("", "")))
        if tc:
            types[key]["text"] = rules_text(tc["text"]["rich"])
            might = ((c or {}).get("attributes") or {}).get("might") or (tc.get("attributes") or {}).get("might")
            if might not in (None, ""): types[key]["might"] = str(might)
            tags = (c or {}).get("tags") or tc.get("tags") or []
            if tags: types[key]["tags"] = [t for t in tags if isinstance(t, str)][:4]

    events, decks, matches = [], [], []
    for f in sorted(Path(a.cache).glob("*.json.gz")):
        d = json.loads(gzip.decompress(f.read_bytes()))
        e = d["event"]; day = e["startDatetime"][:10]
        if not (a.since <= day <= a.until): continue
        eid = len(events); etype = "league" if e["eventCategory"] == "skirmish" else "challenge"  # Skirmishes / Showdowns & Regionals
        n = 0
        for r in d["standings"]:
            leg = r.get("legendName")
            if not leg: continue
            if leg not in legend_colors:
                lc = by_name.get(norm(leg)) or (by_sub.get(norm(leg.split(", ", 1)[1])) if ", " in leg else None) or {}
                legend_colors[leg] = "".join(x for x in ORDER if x in "".join(DOMAIN.get(y, "") for y in (lc.get("classification") or {}).get("domain") or []))
            main_, side_ = [], []
            for sec in d["decks"].get(str(r["playerId"])) or []:
                zone = sec["zone"]
                for c in sec["cards"]:
                    if zone == "Legend": continue
                    c = dict(c, name=english(c))
                    key = c["name"] + (" (Champion)" if zone == "Champion" else "")
                    code_name.setdefault(key, (c.get("code"), c["name"]))
                    meta(key, find(c.get("code"), c["name"]), ZONE.get(zone))
                    (side_ if zone == "Sideboard" else main_).append([c["n"], key])
            rank = r.get("rank")
            decks.append({"event": eid, "date": day, "type": etype, "player": r.get("username") or str(r["playerId"]),
                          "result": ordinal(rank) if rank else "", "record": [r.get("wins") or 0, r.get("losses") or 0, r.get("draws") or 0],
                          "archetype": leg.split(",")[0], "colors": legend_colors[leg],
                          "matched": "rule", "main": main_, "side": side_, "legend": leg})
            n += 1
        events.append({"id": eid, "name": e["name"], "date": day, "type": etype, "url": f"https://boundrift.com/events/{e['id']}", "decks": n})
        for m in d["matchups"]:
            for _ in range(m["legend1Wins"]): matches.append({"event": eid, "a": m["legend1"], "b": m["legend2"], "games": [1, 0]})
            for _ in range(m["legend2Wins"]): matches.append({"event": eid, "a": m["legend1"], "b": m["legend2"], "games": [0, 1]})
    # A champion can have several legends ("Irelia, Blade Dancer"); keep the full name only when the short one is ambiguous.
    full = Counter((d["archetype"], d["legend"]) for d in decks)
    clash = {s for s in {x for x, _ in full} if len({l for x, l in full if x == s}) > 1}
    for d in decks:
        if d["archetype"] in clash: d["archetype"] = d["legend"]
    short = lambda leg: leg if leg.split(",")[0] in clash else leg.split(",")[0]
    known = {d["archetype"] for d in decks}
    matches = [{**m, "a": short(m["a"]), "b": short(m["b"])} for m in matches]
    matches = [m for m in matches if m["a"] in known and m["b"] in known]
    for d in decks: d.pop("legend")
    bans = {b["name"].lower(): b["date"] for b in json.loads(Path(a.bans).read_text())["bans"]} if Path(a.bans).exists() else {}
    for key, t in types.items():
        date = bans.get(key.replace(" (Champion)", "").lower())
        if date: t["ban"], t["banDate"] = "banned", date
    Path(a.types).write_text(json.dumps(types, separators=(",", ":"), ensure_ascii=False))
    out = {"format": "Riftbound", "since": a.since, "until": a.until, "events": events, "decks": decks, "matches": matches}
    Path(a.out).write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    lists = sum(1 for d in decks if d["main"])
    print(f"{len(events)} events, {len(decks)} decks ({lists} with lists), {len(matches)} matches, {len(types)} cards, {sum(1 for t in types.values() if t['img'])} with images")
    for arch, k in Counter(d["archetype"] for d in decks).most_common(8):
        print(f"  {arch:24} {k / len(decks) * 100:5.1f}%")


if __name__ == "__main__":
    main()
