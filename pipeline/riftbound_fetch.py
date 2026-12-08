"""Fetch Riftbound tournaments from BoundRift's public JSON API (https://boundrift.com/llms.txt) into a cache.

Usage: python3 -I riftbound_fetch.py --cache ../data/cache/rb --since 2026-06-08 [--min-players 32] [--deck-rank 32]
Per event: standings (every player's legend and record), legend-vs-legend match tallies, and the published
decklists of players ranked within --deck-rank (plus every published list at events under 64 players).
Since 2026-10-16 store events (PlayRiftbound) publish no decklists; Chinese events (source "loltcg") publish placements
and decklists but no match results, so they add decklists only. Events still marked in progress 3 days after they
started are taken as finished (organizers often never close them). Cached events are not fetched again.
"""
import argparse, gzip, json, time, urllib.error, urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://boundrift.com/api"
UA = {"User-Agent": "MetagameLens/0.1", "Accept": "application/json"}


def get(path):
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers=UA), timeout=60) as res:
                if res.headers.get("ratelimit-remaining") and int(res.headers["ratelimit-remaining"]) < 20:
                    time.sleep(int(res.headers.get("ratelimit-reset") or 30) + 1)
                time.sleep(0.12)
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code == 429:
                time.sleep(int(e.headers.get("retry-after") or 30) + 1); continue
            time.sleep(3 * (attempt + 1))
        except Exception:
            time.sleep(3 * (attempt + 1))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--since", required=True)
    ap.add_argument("--min-players", type=int, default=32)
    ap.add_argument("--deck-rank", type=int, default=32)
    ap.add_argument("--cn-deck-rank", type=int, default=64, help="lists to fetch per large Chinese event (they have no match data)")
    a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True)
    # The aggregate endpoint echoes at most the 100 largest events per query: ask a week at a time, and day by day
    # for any week that holds more.
    events, d = {}, date.fromisoformat(a.since)
    end = date.today() - timedelta(days=1)
    stale = (date.today() - timedelta(days=3)).isoformat()
    def window(lo, hi):
        res = get(f"/stats/aggregate?event_category=regional,showdown,skirmish&min_players={a.min_players}"
                  f"&start_date_after={lo.isoformat()}&start_date_before={hi.isoformat()}") or {}
        return res.get("events") or [], res.get("totalResolved") or 0
    while d <= end:
        nxt = min(d + timedelta(days=7), end + timedelta(days=1))
        evs, total = window(d, nxt)
        if total > len(evs):
            evs, day = [], d
            while day < nxt:
                evs += window(day, day + timedelta(days=1))[0]
                day += timedelta(days=1)
        for e in evs:
            st = e.get("lifecycleStatus")
            if st == "EVENT_FINISHED" or (st == "EVENT_IN_PROGRESS" and e["startDatetime"][:10] < stale):
                events[e["id"]] = e
        d = nxt
    todo = [e for e in events.values() if not (cache / f"{e['id']}.json.gz").exists()]
    print(f"{len(events)} finished events, {len(todo)} new", flush=True)
    for i, e in enumerate(sorted(todo, key=lambda e: e["startDatetime"], reverse=True)):
        st = get(f"/events/{e['id']}/standings") or {}
        rows = st.get("standings") or []
        cn = e.get("source") == "loltcg"
        mu = [] if cn else (get(f"/stats/matchups?event_id={e['id']}") or {}).get("matchups") or []
        decks, cap = {}, (a.cn_deck_rank if cn else a.deck_rank) if e["playerCount"] >= 64 else 999
        for r in rows:
            if r.get("hasDeck") and (r.get("rank") or 999) <= cap:
                dk = get(f"/events/{e['id']}/players/{r['playerId']}/deck")
                if dk: decks[str(r["playerId"])] = [{"zone": s["name"], "cards": [{"code": c.get("code"), "name": c["name"], "n": c["quantity"]} for c in s.get("cards") or []]} for s in dk.get("sections") or [] if s.get("cards")]
        keep = [{k: r.get(k) for k in ("rank", "wins", "losses", "draws", "playerId", "username", "legendName")} for r in rows]
        (cache / f"{e['id']}.json.gz").write_bytes(gzip.compress(json.dumps({"event": e, "standings": keep, "matchups": mu, "decks": decks}, separators=(",", ":")).encode()))
        print(f"[{i + 1}/{len(todo)}] {e['startDatetime'][:10]} {e['playerCount']}p {e['name'][:50]} - {len(decks)} lists", flush=True)


if __name__ == "__main__":
    main()
