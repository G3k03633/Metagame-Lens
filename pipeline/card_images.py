"""Download small card images from Scryfall and pack them into sprite sheets for the page.

Usage: python3 -I card_images.py --raw ../data/modern.raw.json ../data/pauper.raw.json ... \
           --cache <image cache dir> --out ../data/cards
Writes sheet-NN.jpg files (10 x 10 cards each, 244 x 340 px per card) and index.json,
which maps each card name to [sheet, slot]. The page shows a drawn tile for any card missing here.
"""
import argparse, json, time, urllib.request, urllib.parse
from io import BytesIO
from pathlib import Path
from PIL import Image

UA = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json"}
COLS, ROWS = 10, 10
W, H = 244, 340  # cached size; sheets are written at SHEET_W x SHEET_H
SHEET_W, SHEET_H, QUALITY = 210, 293, 62  # matches repack_images.py


def fetch_json(url, body=None):
    req = urllib.request.Request(url, data=body, headers={**UA, **({"Content-Type": "application/json"} if body else {})})
    return json.load(urllib.request.urlopen(req, timeout=30))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", nargs="+", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--urls", help="JSON file mapping card name -> {img: url} (Pokémon/Yu-Gi-Oh! card files) instead of Scryfall")
    ap.add_argument("--prefix", default="", help="index key prefix for this game, e.g. ptcg: or ygo:")
    ap.add_argument("--append", action="store_true",
                    help="keep the existing index.json in --out and only add sheets for cards it lacks (daily updates)")
    ap.add_argument("--min-decks", type=int, default=1, help="only cards in at least this many decks (saves space for big casual pools)")
    a = ap.parse_args()
    cache, out = Path(a.cache), Path(a.out)
    cache.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)

    # Cards ordered by how often they appear, so the most used cards share the first sheets.
    counts = {}
    for p in a.raw:
        for d in json.loads(Path(p).read_text(encoding="utf-8"))["decks"]:
            for _, n in d["main"] + d["side"]:
                counts[n] = counts.get(n, 0) + 1
    counts = {a.prefix + n: k for n, k in counts.items() if k >= a.min_decks}
    names = sorted(counts, key=lambda n: -counts[n])
    old = {}
    if a.append and (out / "index.json").exists():
        old = json.loads((out / "index.json").read_text())["cards"]
        names = [n for n in names if n not in old]
        print(f"append mode: {len(old)} cards already packed")

    urls_path = cache / "urls.json"
    urls = json.loads(urls_path.read_text()) if urls_path.exists() else {}
    if a.urls:
        given = json.loads(Path(a.urls).read_text(encoding="utf-8"))
        urls.update({a.prefix + k: (v.get("img") or "") for k, v in given.items()})
    todo = [] if a.urls else [n for n in names if n not in urls]
    print(f"{len(names)} cards, {len(todo)} need image links")
    for i in range(0, len(todo), 75):
        chunk = todo[i:i + 75]
        res = fetch_json("https://api.scryfall.com/cards/collection", json.dumps({"identifiers": [{"name": n.split(" // ")[0]} for n in chunk]}).encode())
        found = {}
        for c in res.get("data", []):
            iu = c.get("image_uris") or (c.get("card_faces") or [{}])[0].get("image_uris") or {}
            found[c["name"]] = found[c["name"].split(" // ")[0]] = iu.get("small", "")
        for n in chunk:
            urls[n] = found.get(n) or found.get(n.split(" // ")[0]) or ""
        time.sleep(0.12)
    urls_path.write_text(json.dumps(urls))

    have = []
    for n in names:
        u = urls.get(n)
        if not u: continue
        f = cache / (urllib.parse.quote(n, safe="") + ".jpg")
        if not f.exists():
            try:
                src = u.replace("cards.scryfall.io/small/", "cards.scryfall.io/normal/")
                data = urllib.request.urlopen(urllib.request.Request(src, headers=UA), timeout=30).read()
                Image.open(BytesIO(data)).convert("RGB").resize((W, H), Image.LANCZOS).save(f, quality=85)
                time.sleep(0.05)
            except Exception as e:
                print("skip", n, e); continue
        have.append((n, f))
    print(f"{len(have)} images available")

    index = dict(old)
    per = COLS * ROWS
    first = (max(v[0] for v in old.values()) + 1) if old else 0
    for s in range(0, len(have), per):
        sheet = Image.new("RGB", (SHEET_W * COLS, SHEET_H * ROWS), (20, 20, 20))
        for j, (n, f) in enumerate(have[s:s + per]):
            try:
                im = Image.open(f).convert("RGB").resize((SHEET_W, SHEET_H), Image.LANCZOS)
            except Exception:
                continue
            sheet.paste(im, ((j % COLS) * SHEET_W, (j // COLS) * SHEET_H))
            index[n] = [first + s // per, j]
        sheet.save(out / f"sheet-{first + s // per:02d}.jpg", quality=QUALITY, optimize=True, progressive=True)
        print(f"wrote sheet-{first + s // per:02d}.jpg")
    (out / "index.json").write_text(json.dumps({"cols": COLS, "rows": ROWS, "cards": index}, separators=(",", ":")))
    total = sum(p.stat().st_size for p in out.glob("sheet-*.jpg"))
    print(f"{len(index)} cards in {len(list(out.glob('sheet-*.jpg')))} sheets, {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
