"""Rebuild every card image sheet smaller, keeping only cards that appear in the current data.

Usage: python3 -I repack_images.py --cache <image cache dir> --out ../data/cards_new \
           --raw "":../data/modern.raw.json "":../data/pauper.raw.json "":../data/standard.raw.json \
                 ptcg:../data/ptcg.raw.json ygo:../data/ygo.raw.json rb:../data/rb.raw.json
Each --raw entry is <index prefix>:<raw build>. Cards are ordered by how often they appear, so the most
used ones share the first sheets. The page scales sheets by percentage, so any cell size works.
"""
import argparse, json, urllib.parse
from pathlib import Path
from PIL import Image

COLS, ROWS = 10, 10
W, H, QUALITY = 210, 293, 62


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--raw", nargs="+", required=True)
    a = ap.parse_args()
    counts = {}
    for spec in a.raw:
        prefix, path = spec.split(":", 1) if ":" in spec else ("", spec)
        prefix = prefix + ":" if prefix else ""
        for d in json.loads(Path(path).read_text(encoding="utf-8"))["decks"]:
            for _, n in d["main"] + d["side"]:
                counts[prefix + n] = counts.get(prefix + n, 0) + 1
    cache, out = Path(a.cache), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    have = [(k, cache / (urllib.parse.quote(k, safe="") + ".jpg")) for k in sorted(counts, key=lambda k: -counts[k])]
    have = [(k, f) for k, f in have if f.exists()]
    index, per = {}, COLS * ROWS
    for s in range(0, len(have), per):
        sheet = Image.new("RGB", (W * COLS, H * ROWS), (20, 20, 20))
        for j, (k, f) in enumerate(have[s:s + per]):
            try:
                sheet.paste(Image.open(f).convert("RGB").resize((W, H), Image.LANCZOS), ((j % COLS) * W, (j // COLS) * H))
                index[k] = [s // per, j]
            except Exception:
                pass
        sheet.save(out / f"sheet-{s // per:02d}.jpg", quality=QUALITY, optimize=True, progressive=True)
    (out / "index.json").write_text(json.dumps({"cols": COLS, "rows": ROWS, "cards": index}, separators=(",", ":")))
    total = sum(p.stat().st_size for p in out.glob("sheet-*.jpg"))
    print(f"{len(index)} cards in {len(list(out.glob('sheet-*.jpg')))} sheets, {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
