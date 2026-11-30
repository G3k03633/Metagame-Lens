"""Fetch Pokémon TCG (or One Piece, with --game OP) tournaments from the Limitless platform API into a cache.

Usage: python3 -I pokemon_fetch.py --cache ../data/cache/ptcg --since 2026-09-01 [--min-players 64]
Each tournament is saved once as <id>.json.gz with its details, standings (with decklists and
Limitless' deck labels) and pairings. Already cached tournaments are skipped, so daily runs are cheap.
The API allows 50 requests per 5 minutes without a key; this script waits whenever the limit is near.
"""
import argparse, gzip, json, re, sys, time, urllib.request
from pathlib import Path

API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json"}


def get(path):
    while True:
        req = urllib.request.Request(API + path, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                data = json.load(res)
                rl = res.headers.get("ratelimit", "")
                m = re.search(r"r=(\d+);\s*t=(\d+)", rl)
                if m and int(m[1]) <= 1:
                    wait = int(m[2]) + 2
                    print(f"  rate limit reached, waiting {wait}s", flush=True)
                    time.sleep(wait)
                return data
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = int(e.headers.get("retry-after") or 60) + 2
                print(f"  429, waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--min-players", type=int, default=64)
    ap.add_argument("--game", default="PTCG", help="Limitless game id: PTCG, OP, ...")
    ap.add_argument("--format", default="STANDARD", help="Limitless format id; 'standard-or-none' accepts One Piece's unlabelled Standard events")
    a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True)

    todo, page = [], 1
    while True:
        fq = "" if a.format == "standard-or-none" else f"&format={a.format}"
        batch = get(f"/tournaments?game={a.game}{fq}&limit=500&page={page}")
        if not batch: break
        for t in batch:
            ok_format = t.get("format") in (None, "STANDARD") if a.format == "standard-or-none" else True
            if ok_format and t["date"][:10] >= a.since and t["players"] >= a.min_players and not (cache / f"{t['id']}.json.gz").exists():
                todo.append(t)
        if batch[-1]["date"][:10] < a.since: break
        page += 1
    # Skip events that may still be running (started within the last day).
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
    todo = [t for t in todo if t["date"][:10] <= cutoff]
    print(f"{len(todo)} new tournaments to fetch", flush=True)
    for i, t in enumerate(sorted(todo, key=lambda t: t["date"])):
        standings = get(f"/tournaments/{t['id']}/standings")
        if not any(s.get("decklist") or s.get("deck") for s in standings):  # keep events with deck labels even without lists
            (cache / f"{t['id']}.json.gz").write_bytes(gzip.compress(json.dumps({"tournament": t, "skip": "no decklists"}).encode()))
            continue
        pairings = get(f"/tournaments/{t['id']}/pairings")
        keep = [{k: s.get(k) for k in ("player", "name", "placing", "record", "decklist", "deck", "drop")} for s in standings]
        (cache / f"{t['id']}.json.gz").write_bytes(gzip.compress(json.dumps(
            {"tournament": t, "standings": keep, "pairings": pairings}, separators=(",", ":")).encode()))
        print(f"[{i + 1}/{len(todo)}] {t['date'][:10]} {t['players']}p {t['name'][:60]}", flush=True)


if __name__ == "__main__":
    main()
