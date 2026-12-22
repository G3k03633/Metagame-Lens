"""Card prices for every game, written to data/prices.json for the site.

Keys match the card image index: "Name" for Magic, "ptcg:Name SET", "ygo:Name", "rb:Name", "op:Name (SET-NUM)".
Prices are stored in USD with the Bank of Canada USD/CAD rate under "fx"; the site shows Canadian dollars.
Each value is [usd, tix]: usd is the cheapest TCGplayer market price across printings that play the same, tix is the
cheapest MTGO price (Magic only, else null).

Sources:
  Magic      Scryfall default-cards bulk file (cheapest paper USD and MTGO tix across printings)
  Pokemon    tcgcsv.com (TCGplayer category 3), matched by set code and collector number; Trainers and Energy
             take the cheapest printing among the sets the card was seen in
  Yu-Gi-Oh!  YGOPRODeck card_prices.tcgplayer_price
  Riftbound  tcgcsv.com (category 89), matched by card name
  One Piece  tcgcsv.com (category 68), matched by card number, cheapest version
"""
import argparse, gzip, io, json, re, sys, time, unicodedata, urllib.request

UA = {"User-Agent": "MetagameLens/1.0 (private metagame site)", "Accept": "application/json"}


def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"retrying {url}: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))


def getj(url):
    return json.loads(get(url))


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def fnum(x):
    try:
        v = float(x)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def lo(a, b):
    return b if a is None else a if b is None else min(a, b)


def magic(types_path, aliases_path):
    names = set(json.load(open(types_path)))
    want = {}
    for n in names:
        want.setdefault(n, set()).add(n)
        want.setdefault(n.split(" // ")[0], set()).add(n)
    bulk = next(b for b in getj("https://api.scryfall.com/bulk-data")["data"] if b["type"] == "default_cards")
    url = bulk.get("jsonl_download_uri") or bulk.get("download_uri")
    print("Scryfall bulk:", url)
    raw = get(url)
    out = {}
    fh = gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") if url.endswith(".gz") else io.StringIO(raw.decode())
    for line in fh:
        line = line.strip().rstrip(",")
        if not line.startswith("{"):
            continue
        c = json.loads(line)
        if c.get("layout") in ("token", "emblem", "art_series", "double_faced_token"):
            continue
        keys = want.get(c["name"], set()) | want.get(c["name"].split(" // ")[0], set())
        if not keys:
            continue
        p = c.get("prices") or {}
        usd = None if c.get("digital") else (fnum(p.get("usd")) or fnum(p.get("usd_foil")) or fnum(p.get("usd_etched")))
        tix = fnum(p.get("tix"))
        for key in keys:
            e = out.setdefault(key, [None, None])
            e[0], e[1] = lo(e[0], usd), lo(e[1], tix)
    return {k: v for k, v in out.items() if v[0] or v[1]}


def tcgcsv_groups(cat):
    return getj(f"https://tcgcsv.com/tcgplayer/{cat}/groups")["results"]


def tcgcsv_group(cat, gid):
    prods = getj(f"https://tcgcsv.com/tcgplayer/{cat}/{gid}/products")["results"]
    prices = getj(f"https://tcgcsv.com/tcgplayer/{cat}/{gid}/prices")["results"]
    best = {}
    for p in prices:
        v = fnum(p.get("marketPrice")) or fnum(p.get("midPrice")) or fnum(p.get("lowPrice"))
        best[p["productId"]] = lo(best.get(p["productId"]), v)
    time.sleep(0.3)
    for pr in prods:
        ext = {e["name"]: e["value"] for e in pr.get("extendedData", [])}
        yield pr, ext, best.get(pr["productId"])


def pokemon(cards_path):
    cards = json.load(open(cards_path))
    groups = {}
    for g in tcgcsv_groups(3):
        if g.get("abbreviation"):
            groups.setdefault(g["abbreviation"].upper(), []).append(g["groupId"])
    sets = set()
    for v in cards.values():
        sets.update(s.upper() for s in (v.get("sets") or [v.get("set")]) if s)
    by_num, by_name = {}, {}
    for s in sorted(sets):
        if s not in groups:
            continue
        for gid in groups[s]:
            for pr, ext, v in tcgcsv_group(3, gid):
                num = (ext.get("Number") or "").split("/")[0].lstrip("0")
                if not v or not num:
                    continue
                by_num[(s, num)] = lo(by_num.get((s, num)), v)
                k = (norm(pr["name"].split(" - ")[0]), s)
                by_name[k] = lo(by_name.get(k), v)
    out = {}
    for key, v in cards.items():
        s, num = (v.get("set") or "").upper(), str(v.get("number") or "").lstrip("0")
        usd = by_num.get((s, num))
        if not v.get("type", "").startswith("Pokémon"):
            nm = norm(key[: -len(s) - 1] if s and key.upper().endswith(" " + s) else key)
            for s2 in (v.get("sets") or [s]):
                usd = lo(usd, by_name.get((nm, s2.upper())))
        if usd:
            out["ptcg:" + key] = [usd, None]
    return out


def yugioh(*cards_paths):
    cards = {}
    for path in cards_paths:  # TCG and Genesys cards share the same "ygo:" price keys
        if __import__("os").path.exists(path): cards.update(json.load(open(path)))
    ids = {v["id"]: k for k, v in cards.items() if str(v.get("id") or "").isdigit()}
    out, idl = {}, list(ids)
    for i in range(0, len(idl), 80):
        try:
            data = getj("https://db.ygoprodeck.com/api/v7/cardinfo.php?id=" + ",".join(idl[i:i + 80]))["data"]
        except Exception as e:
            print("ygo batch failed:", e, file=sys.stderr)
            continue
        for c in data:
            k = ids.get(str(c["id"]))
            pr = (c.get("card_prices") or [{}])[0]
            usd = fnum(pr.get("tcgplayer_price"))
            if k and usd:
                out["ygo:" + k] = [usd, None]
        time.sleep(0.2)
    return out


def riftbound(cards_path):
    cards = json.load(open(cards_path))
    best = {}
    for g in tcgcsv_groups(89):
        for pr, ext, v in tcgcsv_group(89, g["groupId"]):
            if v and ext.get("Number"):
                k = norm(pr["name"])
                best[k] = lo(best.get(k), v)
    out = {}
    for key in cards:
        v = best.get(norm(key))
        if v:
            out["rb:" + key] = [v, None]
    return out


def onepiece(cards_path):
    cards = json.load(open(cards_path))
    best = {}
    for g in tcgcsv_groups(68):
        for pr, ext, v in tcgcsv_group(68, g["groupId"]):
            num = (ext.get("Number") or "").upper()
            if v and num:
                best[num] = lo(best.get(num), v)
    out = {}
    for key, c in cards.items():
        v = best.get((c.get("id") or "").upper())
        if v:
            out["op:" + key] = [v, None]
    return out


def usd_cad(old):
    """Bank of Canada daily USD/CAD rate; keeps the previous rate if the fetch fails."""
    try:
        o = getj("https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json?recent=1")["observations"][-1]
        return {"CAD": float(o["FXUSDCAD"]["v"]), "date": o["d"], "source": "Bank of Canada"}
    except Exception as e:
        print("exchange rate fetch failed:", e, file=sys.stderr)
        return old or {"CAD": 1.40, "date": "", "source": "fallback"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../data")
    ap.add_argument("--out", default="../data/prices.json")
    ap.add_argument("--only", nargs="*", help="games to refresh (mtg ptcg ygo rb op); others keep their old prices")
    a = ap.parse_args()
    d = a.data
    try:
        old = json.load(open(a.out))
    except Exception:
        old = {"cards": {}}
    jobs = {
        "mtg": ("", lambda: magic(f"{d}/card_types.json", f"{d}/card_aliases.json")),
        "ptcg": ("ptcg:", lambda: pokemon(f"{d}/ptcg_cards.json")),
        "ygo": ("ygo:", lambda: yugioh(f"{d}/ygo_cards.json", f"{d}/ygg_cards.json", f"{d}/yge_cards.json", f"{d}/ygc_cards.json")),
        "rb": ("rb:", lambda: riftbound(f"{d}/rb_cards.json")),
        "op": ("op:", lambda: onepiece(f"{d}/op_cards.json")),
    }
    cards = dict(old.get("cards", {}))
    for g, (pre, fn) in jobs.items():
        if a.only and g not in a.only:
            continue
        try:
            got = fn()
        except Exception as e:
            print(f"{g}: price fetch failed ({e}); keeping old prices", file=sys.stderr)
            continue
        is_g = (lambda k: not re.match(r"^(ptcg|ygo|rb|op):", k)) if pre == "" else (lambda k, pre=pre: k.startswith(pre))
        cards = {k: v for k, v in cards.items() if not is_g(k)}
        cards.update({k: [round(v[0], 2) if v[0] else None, round(v[1], 2) if v[1] else None] for k, v in got.items()})
        print(f"{g}: {len(got)} cards priced")
    fx = usd_cad(old.get("fx"))
    print(f"USD/CAD {fx['CAD']} ({fx['date']})")
    json.dump({"currency": "USD", "fx": fx, "updated": time.strftime("%Y-%m-%d", time.gmtime()), "cards": cards},
              open(a.out, "w"), separators=(",", ":"), ensure_ascii=False)
    print(f"{len(cards)} prices -> {a.out}")


if __name__ == "__main__":
    main()
