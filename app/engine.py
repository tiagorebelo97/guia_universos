"""Core logic: what has been seen, what is unlocked (no spoilers), and the draw."""
import asyncio
import datetime as dt
import json
import logging
import os
import random
import re
import time

from . import clients as C
from . import store

log = logging.getLogger("guia")
HERE = os.path.dirname(__file__)
UNIVERSES_FILE = os.environ.get("UNIVERSES_FILE", os.path.join(HERE, "universes.json"))
ABANDON_DAYS = int(os.environ.get("ABANDON_DAYS", "60"))
GB_PER_HOUR = float(os.environ.get("GB_PER_HOUR", "6"))
DEFAULT_EP_MIN = 45
MONTHS = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12}


def universes():
    with open(UNIVERSES_FILE, encoding="utf-8") as f:
        return json.load(f)


def today():
    return dt.date.today()


def parse_pt_date(s):
    """'18 dez 2026' -> date; '2027' -> None (no exact day)."""
    m = re.match(r"(\d{1,2}) (\w{3}) (\d{4})", str(s))
    if m and m.group(2) in MONTHS:
        return dt.date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
    return None


def aired(date_str):
    if not date_str:
        return False
    try:
        return dt.date.fromisoformat(date_str[:10]) <= today()
    except ValueError:
        return False


# ---------------------------------------------------------------- matching
async def resolve(item):
    r = store.q("SELECT media_type, tmdb_id FROM match WHERE item_id=?", (item["id"],))
    if r:
        return r[0]["media_type"], r[0]["tmdb_id"]
    if item.get("tmdb"):
        mt, tid = item.get("type"), item["tmdb"]
    else:
        try:
            best = await C.seerr_search_best(item["query"], item.get("query_year"), item["type"])
        except Exception as ex:
            log.warning("search %s: %s", item["title"], ex)
            return None, None
        if not best:
            if not item.get("upcoming"):
                log.info("no match for %s", item["title"])
            return None, None
        mt, tid = best["mediaType"], best["id"]
        store.x("INSERT OR REPLACE INTO match VALUES (?,?,?,0,?)",
                (item["id"], mt, tid, best.get("title") or best.get("name")))
    return mt, tid


# ---------------------------------------------------------------- watched index
class Watched:
    def __init__(self, hist):
        self.movies = {}
        self.eps = {}      # show tmdb -> {(s,e): at}
        self.eps_tvdb = {}  # show tvdb -> {(s,e): at}
        self.last_show = {}
        for h in hist:
            if h["t"] == "movie" and h["tmdb"]:
                self.movies[h["tmdb"]] = h["at"]
            elif h["t"] == "episode" and h["s"] is not None:
                key = (h["s"], h["e"])
                if h["show_tmdb"]:
                    self.eps.setdefault(h["show_tmdb"], {})[key] = h["at"]
                    self.last_show[h["show_tmdb"]] = max(self.last_show.get(h["show_tmdb"]) or "", h["at"] or "")
                if h["show_tvdb"]:
                    self.eps_tvdb.setdefault(h["show_tvdb"], {})[key] = h["at"]

    def show_eps(self, tmdb, tvdb=None):
        d = dict(self.eps_tvdb.get(tvdb, {})) if tvdb else {}
        d.update(self.eps.get(tmdb, {}))
        return d


# ---------------------------------------------------------------- media detail
async def media_units(mtype, tmdb, seasons=None, episodes=None):
    """Watchable units for an item: one movie, or the aired episodes in range."""
    if mtype == "movie":
        m = await C.seerr_movie(tmdb)
        mi = m.get("mediaInfo") or {}
        return {
            "title": m.get("title"), "poster": m.get("posterPath"), "overview": m.get("overview"),
            "genres": [g["name"] for g in m.get("genres", [])], "plex": mi.get("plexUrl"),
            "status": mi.get("status", 1), "released": aired(m.get("releaseDate")) or mi.get("status") == 5,
            "release_date": m.get("releaseDate"),
            "units": [{"s": None, "e": None, "name": m.get("title"), "runtime": m.get("runtime") or 120,
                       "available": mi.get("status") in (4, 5)}],
        }
    t = await C.seerr_tv(tmdb)
    mi = t.get("mediaInfo") or {}
    season_status = {s["seasonNumber"]: s.get("status", 1) for s in mi.get("seasons", []) or []}
    rt = (t.get("episodeRunTime") or [DEFAULT_EP_MIN])[0] or DEFAULT_EP_MIN
    numbers = sorted(s["seasonNumber"] for s in t.get("seasons", []) if s["seasonNumber"] > 0)
    if seasons:
        numbers = [n for n in numbers if seasons[0] <= n <= seasons[1]]
    units, future = [], []
    for n in numbers:
        try:
            sd = await C.seerr_season(tmdb, n)
        except Exception as ex:
            log.warning("season %s/%s: %s", tmdb, n, ex)
            continue
        for ep in sd.get("episodes", []):
            e = ep.get("episodeNumber")
            if episodes and not (episodes[0] <= e <= episodes[1]):
                continue
            u = {"s": n, "e": e, "name": ep.get("name"), "air": ep.get("airDate"),
                 "runtime": ep.get("runtime") or rt, "available": season_status.get(n) in (4, 5),
                 "overview": ep.get("overview")}
            (units if aired(ep.get("airDate")) else future).append(u)
    return {
        "title": t.get("name"), "poster": t.get("posterPath"), "overview": t.get("overview"),
        "genres": [g["name"] for g in t.get("genres", [])], "plex": mi.get("plexUrl"),
        "status": mi.get("status", 1), "tvdb": (t.get("externalIds") or {}).get("tvdbId"),
        "released": bool(units), "units": units, "future": future,
        "seasons_all": numbers, "release_date": t.get("firstAirDate"),
    }


# ---------------------------------------------------------------- universe state
_state_lock = asyncio.Lock()


async def item_state(item, W):
    mt, tid = await resolve(item)
    st = {"id": item["id"], "title": item["title"], "grade": item["grade"], "kind": item["kind"],
          "year": item["year"], "note": item.get("note"), "section": item.get("section"),
          "upcoming": bool(item.get("upcoming")), "seasons": item.get("seasons"), "media_type": mt, "tmdb": tid, "matched": bool(tid)}
    if not tid:
        st.update(total=0, seen=0, done=False, started=False, next=None, runtime_left=0, available=False)
        return st
    try:
        d = await media_units(mt, tid, item.get("seasons"), item.get("episodes"))
    except Exception as ex:
        log.warning("detail %s: %s", item["title"], ex)
        st.update(total=0, seen=0, done=False, started=False, next=None, runtime_left=0, available=False, error=str(ex))
        return st
    if mt == "movie":
        seen_ids = {u for u in [tid] if tid in W.movies}
        done = bool(seen_ids)
        units_left = [] if done else d["units"]
        seen = 1 if done else 0
        total = 1
        if not d["released"]:
            units_left = []
    else:
        w = W.show_eps(tid, d.get("tvdb"))
        seen = sum(1 for u in d["units"] if (u["s"], u["e"]) in w)
        total = len(d["units"])
        units_left = [u for u in d["units"] if (u["s"], u["e"]) not in w]
        done = total > 0 and not units_left and not (st["upcoming"] and d.get("future"))
    nxt = units_left[0] if units_left else None
    st.update(
        total=total, seen=seen, done=done, started=seen > 0, next=nxt,
        runtime_left=sum(u["runtime"] for u in units_left), units_left=len(units_left),
        available=all(u["available"] for u in units_left) if units_left else d["status"] in (4, 5),
        plex=d.get("plex"), poster=d.get("poster"), genres=d.get("genres"), media_status=d["status"],
        released=d["released"], future_count=len(d.get("future", [])), name=d["title"],
        overview=d.get("overview"), tvdb=d.get("tvdb"),
    )
    if d["released"] and st["upcoming"]:
        st["upcoming"] = False
    return st


def apply_locks(items, scope):
    """Mark which items are unlocked without spoilers.

    Chain: essential (+ recommended unless scope=='e') items in order; each needs the
    previous chain item. 'Quando quiseres'/'dispensável' items (and recommended in
    'e' scope) need the nearest essential before them, or their explicit 'after'.
    Skipping is allowed: a chain item counts as satisfied once a later chain item
    has been started."""
    chain_grades = {"e"} if scope == "e" else {"e", "r"}
    chain_idx = [i for i, it in enumerate(items) if it["grade"] in chain_grades]
    by_id = {it["id"]: i for i, it in enumerate(items)}
    started_later = [False] * len(items)
    flag = False
    for i in reversed(range(len(items))):
        started_later[i] = flag
        if items[i]["grade"] in chain_grades and (items[i]["started"] or items[i]["done"]):
            flag = True

    def satisfied(j):
        return items[j]["done"] or started_later[j]

    for i, it in enumerate(items):
        pre = None
        if it.get("after") in by_id:
            pre = by_id[it["after"]]
        elif it["grade"] in chain_grades:
            prev = [j for j in chain_idx if j < i]
            pre = prev[-1] if prev else None
        else:
            prev = [j for j in range(i) if items[j]["grade"] == "e"]
            pre = prev[-1] if prev else None
        it["requires"] = items[pre]["title"] if pre is not None else None
        it["unlocked"] = pre is None or satisfied(pre)
    return items


async def universe_states(scope=None, force=False):
    scope = scope or store.setting("scope", "er")
    hist = await C.scrob_history(force=force)
    W = Watched(hist)
    out = []
    raw = universes()
    for u in raw:
        sts = await asyncio.gather(*[item_state(it, W) for it in u["items"]])
        for s, it in zip(sts, u["items"]):
            if it.get("after"):
                s["after"] = it["after"]
        apply_locks(sts, scope)
        counted = [s for s in sts if s["grade"] != "x" and not s["upcoming"]]
        out.append({
            "id": u["id"], "name": u["name"], "color": u["color"], "subtitle": u["subtitle"], "why": u["why"],
            "items": sts, "done": sum(1 for s in counted if s["done"]), "count": len(counted),
        })
    return out, W


# ---------------------------------------------------------------- catch-up
def catchup_targets(states):
    sel = set(store.setting("catchup", []))
    out = []
    for u in states:
        for i, it in enumerate(u["items"]):
            d = parse_pt_date(it["year"])
            if not it["upcoming"] or not d or d <= today():
                continue
            before = [x for x in u["items"][:i] if not x["upcoming"] and not x["done"]]
            ess = sum(x["runtime_left"] for x in before if x["grade"] == "e")
            allm = sum(x["runtime_left"] for x in before if x["grade"] in ("e", "r"))
            days = (d - today()).days
            out.append({"id": it["id"], "title": it["title"], "universe": u["name"], "color": u["color"],
                        "date": d.isoformat(), "days": days, "essential_min": ess, "all_min": allm,
                        "per_day_essential": round(ess / max(days, 1)), "selected": it["id"] in sel,
                        "universe_id": u["id"], "index": i})
    # drop expired selections
    valid = {t["id"] for t in out}
    if sel - valid:
        store.set_setting("catchup", sorted(sel & valid))
    return sorted(out, key=lambda t: t["date"])


# ---------------------------------------------------------------- candidates & draw
def _snoozed():
    now = time.time()
    return {r["ukey"] for r in store.q("SELECT ukey FROM snooze WHERE until>?", (now,))}


def _recent_draws(days=7):
    since = time.time() - days * 86400
    return store.q("SELECT ukey, item_id, ts FROM draws WHERE ts>?", (since,))


async def candidates(states, W, scope):
    draw_grades = {"e"} if scope == "e" else ({"e", "r", "q"} if scope == "er" else {"e", "r", "q", "x"})
    leaving = await C.maintainerr_leaving()
    targets = [t for t in catchup_targets(states) if t["selected"]]
    cands, universe_shows, universe_movies = [], set(), set()
    excluded = set(store.setting("excluded_universes", []))
    chain_grades = {"e"} if scope == "e" else {"e", "r"}
    chain_taken = set()
    for u in states:
        for i, it in enumerate(u["items"]):
            if it["tmdb"]:
                (universe_shows if it["media_type"] == "tv" else universe_movies).add(it["tmdb"])
            if u["id"] in excluded:
                continue
            if not (it["unlocked"] and not it["done"] and it["next"] and it["grade"] in draw_grades):
                continue
            # Follow the order: from the main chain only the first unseen title is offered
            # (plus anything already started). Titles skipped earlier come back in order.
            if it["grade"] in chain_grades and not it["started"]:
                if u["id"] in chain_taken:
                    continue
                chain_taken.add(u["id"])
            n = it["next"]
            reasons, w = [], 1.0
            if it["started"]:
                w *= 3
                reasons.append("A meio")
            for t in targets:
                if t["universe_id"] == u["id"] and i < t["index"]:
                    w *= 5
                    reasons.append(f"Para {t['title']} · faltam {t['days']} dias")
            if it["tmdb"] in leaving and leaving[it["tmdb"]] <= 14:
                w *= 3
                reasons.append(f"Sai do Plex em {leaving[it['tmdb']]} dias")
            cands.append({
                "ukey": it["id"], "item_id": it["id"], "kind": "movie" if it["media_type"] == "movie" else "episode",
                "title": it["name"] or it["title"], "item_title": it["title"], "s": n["s"], "e": n["e"],
                "ep_name": n["name"] if n["s"] is not None else None, "runtime": n["runtime"],
                "available": n["available"], "plex": it.get("plex"), "poster": it.get("poster"),
                "genres": it.get("genres") or [], "overview": n.get("overview") if n["s"] is not None else it.get("overview"),
                "universe": {"id": u["id"], "name": u["name"], "color": u["color"]},
                "tmdb": it["tmdb"], "media_type": it["media_type"], "weight": w, "reasons": reasons,
            })
    # shows in progress outside universes (Scrob next-up)
    try:
        nu = await C.scrob_next_up()
    except Exception as ex:
        log.warning("next-up: %s", ex)
        nu = []
    for n in nu:
        st = n.get("show_tmdb_id")
        if not st or st in universe_shows:
            continue
        w, reasons = 3.0, ["A meio"]
        if st in leaving and leaving[st] <= 14:
            w *= 3
            reasons.append(f"Sai do Plex em {leaving[st]} dias")
        avail, plex, genres = False, None, n.get("genres") or []
        try:
            t = await C.seerr_tv(st)
            mi = t.get("mediaInfo") or {}
            avail = any(s.get("seasonNumber") == n.get("season_number") and s.get("status") in (4, 5)
                        for s in mi.get("seasons", []) or [])
            plex = mi.get("plexUrl")
            genres = [g["name"] for g in t.get("genres", [])]
        except Exception:
            pass
        cands.append({
            "ukey": f"show:{st}", "item_id": None, "kind": "episode", "title": n.get("show_title"),
            "item_title": None, "s": n.get("season_number"), "e": n.get("episode_number"), "ep_name": n.get("title"),
            "runtime": n.get("runtime") or DEFAULT_EP_MIN, "available": avail, "plex": plex,
            "poster": n.get("show_poster_path"), "genres": [g if isinstance(g, str) else g.get("name") for g in genres],
            "overview": n.get("overview"), "universe": None, "tmdb": st, "media_type": "tv",
            "weight": w, "reasons": reasons, "last_watched_at": n.get("last_watched_at"),
            "episodes_left": n.get("episodes_left"),
        })
    # not started yet: Plex watchlist via Seerr
    try:
        wl = await C.seerr_watchlist()
    except Exception:
        wl = []
    for x in wl:
        tid, mt = x.get("tmdbId"), x.get("mediaType")
        if not tid or (mt == "tv" and (tid in universe_shows or tid in W.eps)) or (mt == "movie" and (tid in universe_movies or tid in W.movies)):
            continue
        try:
            d = await media_units(mt, tid, [1, 1] if mt == "tv" else None)
        except Exception:
            continue
        if not d["units"]:
            continue
        u0 = d["units"][0]
        w, reasons = 1.0, ["Na tua watchlist"]
        if tid in leaving and leaving[tid] <= 14:
            w *= 3
            reasons.append(f"Sai do Plex em {leaving[tid]} dias")
        cands.append({
            "ukey": f"{mt}:{tid}", "item_id": None, "kind": "movie" if mt == "movie" else "episode",
            "title": d["title"], "item_title": None, "s": u0["s"], "e": u0["e"],
            "ep_name": u0["name"] if mt == "tv" else None, "runtime": u0["runtime"], "available": u0["available"],
            "plex": d.get("plex"), "poster": d.get("poster"), "genres": d.get("genres") or [],
            "overview": u0.get("overview") if mt == "tv" else d.get("overview"), "universe": None, "tmdb": tid,
            "media_type": mt, "weight": w, "reasons": reasons,
        })
    # repetition penalties
    recent = _recent_draws()
    now = time.time()
    for c in cands:
        hits = [r for r in recent if r["ukey"] == c["ukey"]]
        if hits:
            c["weight"] *= 0.3
        if c["universe"] and any(r["item_id"] and r["item_id"].startswith(c["universe"]["id"] + "-")
                                 and now - r["ts"] < 2 * 86400 for r in recent):
            c["weight"] *= 0.5
    snoozed = _snoozed()
    return [c for c in cands if c["ukey"] not in snoozed]


def filter_cands(cands, f):
    out = []
    for c in cands:
        if f.get("max_minutes") and c["runtime"] > f["max_minutes"]:
            continue
        if f.get("kind") in ("movie", "episode") and c["kind"] != f["kind"]:
            continue
        if f.get("only_plex", True) and not c["available"]:
            continue
        if f.get("universe") and (not c["universe"] or c["universe"]["id"] != f["universe"]):
            continue
        if f.get("genre") and f["genre"] not in c["genres"]:
            continue
        out.append(c)
    return out


def pick(cands):
    if not cands:
        return None
    total = sum(c["weight"] for c in cands)
    r = random.uniform(0, total)
    for c in cands:
        r -= c["weight"]
        if r <= 0:
            return c
    return cands[-1]


def record_draw(c):
    label = c["title"] + (f" S{c['s']:02d}E{c['e']:02d}" if c["s"] is not None else "")
    store.x("INSERT INTO draws (ts, ukey, item_id, label) VALUES (?,?,?,?)", (time.time(), c["ukey"], c["item_id"], label))


def snooze(ukey, days=3):
    store.x("INSERT OR REPLACE INTO snooze VALUES (?,?)", (ukey, time.time() + days * 86400))


# ---------------------------------------------------------------- abandoned
async def abandoned():
    nu = await C.scrob_next_up(force=False)
    out = []
    now = dt.datetime.now(dt.timezone.utc)
    for n in nu:
        lw = n.get("last_watched_at")
        if not lw:
            continue
        try:
            t = dt.datetime.fromisoformat(lw.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        days = (now - t).days
        if days >= ABANDON_DAYS and f"abandon:{n.get('show_tmdb_id')}" not in _snoozed():
            out.append({"tmdb": n.get("show_tmdb_id"), "title": n.get("show_title"), "days": days,
                        "s": n.get("season_number"), "e": n.get("episode_number"),
                        "episodes_left": n.get("episodes_left"), "poster": n.get("show_poster_path")})
    return sorted(out, key=lambda x: -x["days"])


# ---------------------------------------------------------------- calendar
async def calendar(states, days=90):
    start, end = today(), today() + dt.timedelta(days=days)
    ev = []
    for e in await C.sonarr_calendar(start.isoformat(), end.isoformat()):
        d = (e.get("airDateUtc") or e.get("airDate") or "")[:10]
        if d:
            ser = e.get("series") or {}
            ev.append({"date": d, "title": ser.get("title") or "", "detail": f"S{e.get('seasonNumber', 0):02d}E{e.get('episodeNumber', 0):02d} · {e.get('title') or ''}",
                       "kind": "episode", "source": "Sonarr"})
    for m in await C.radarr_calendar(start.isoformat(), end.isoformat()):
        for fld, lab in (("digitalRelease", "digital"), ("physicalRelease", "físico"), ("inCinemas", "cinema")):
            d = (m.get(fld) or "")[:10]
            if d and start.isoformat() <= d <= end.isoformat():
                ev.append({"date": d, "title": m.get("title"), "detail": f"Estreia {lab}", "kind": "movie", "source": "Radarr"})
    have = {(e["date"], C.norm(e["title"])) for e in ev}
    for u in states:
        for it in u["items"]:
            d = parse_pt_date(it["year"])
            if it["upcoming"] and d and start <= d <= end and (d.isoformat(), C.norm(it["title"])) not in have:
                ev.append({"date": d.isoformat(), "title": it["title"], "detail": u["name"], "kind": "universe",
                           "source": "Universo", "color": u["color"]})
    seen, out = set(), []
    for e in sorted(ev, key=lambda e: e["date"]):
        k = (e["date"], e["title"], e["detail"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def ics(events):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Guia de Universos//PT", "X-WR-CALNAME:Estreias"]
    for e in events:
        d = e["date"].replace("-", "")
        uid = re.sub(r"[^a-z0-9]", "", (e["date"] + e["title"] + e["detail"]).lower())[:60]
        summ = (e["title"] + " — " + e["detail"]).replace(",", "\\,").replace(";", "\\;")
        lines += ["BEGIN:VEVENT", f"UID:{uid}@guia", f"DTSTAMP:{d}T000000Z", f"DTSTART;VALUE=DATE:{d}",
                  f"SUMMARY:{summ}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- request universe
def missing_for_request(u, scope):
    grades = {"e"} if scope == "e" else ({"e", "r"} if scope == "er" else {"e", "r", "q", "x"})
    want = {}
    for it in u["items"]:
        if it["grade"] not in grades or not it["tmdb"] or it["done"] or not it.get("released"):
            continue
        if it.get("media_status") in (2, 3, 5):
            continue
        key = (it["media_type"], it["tmdb"])
        entry = want.setdefault(key, {"title": it["name"] or it["title"], "media_type": it["media_type"],
                                      "tmdb": it["tmdb"], "seasons": set(), "minutes": 0})
        entry["minutes"] += it["runtime_left"] if it["runtime_left"] else 0
        if it["media_type"] == "tv":
            entry["seasons"].update(range(it["next"]["s"] if it["next"] else 1, 100))
    return want


async def plan_request(u, scope):
    want = missing_for_request(u, scope)
    items = []
    for (mt, tid), e in want.items():
        seasons = None
        if mt == "tv":
            try:
                t = await C.seerr_tv(tid)
                mi = t.get("mediaInfo") or {}
                have = {s["seasonNumber"] for s in mi.get("seasons", []) or [] if s.get("status") in (2, 3, 4, 5)}
                allnums = {s["seasonNumber"] for s in t.get("seasons", []) if s["seasonNumber"] > 0}
                seasons = sorted((allnums & e["seasons"]) - have)
            except Exception:
                seasons = None
            if seasons == []:
                continue
        items.append({"title": e["title"], "media_type": mt, "tmdb": tid, "seasons": seasons,
                      "gb": round(e["minutes"] / 60 * GB_PER_HOUR, 1)})
    total = round(sum(i["gb"] for i in items), 1)
    free = await C.free_space_gb()
    return {"items": items, "total_gb": total, "free_gb": free, "gb_per_hour": GB_PER_HOUR,
            "fits": free is None or total < free * 0.9}


# ---------------------------------------------------------------- "já chegou" alerts
def _alert(k, title, detail, plex):
    recent = store.q("SELECT id FROM alerts WHERE k=? AND ts>?", (k, time.time() - 7 * 86400))
    if not recent:
        store.x("INSERT INTO alerts (ts, k, title, detail, plex) VALUES (?,?,?,?,?)", (time.time(), k, title, detail, plex))


def record_request(media_type, tmdb, seasons, title):
    k = f"{media_type}:{tmdb}:{','.join(map(str, seasons or []))}"
    store.x("INSERT OR REPLACE INTO requests VALUES (?,?,?,?,?,?,0)",
            (k, time.time(), media_type, tmdb, json.dumps(seasons), title))


async def check_arrivals(states):
    """Compare availability with the previous snapshot and log what just arrived in Plex."""
    prev = store.setting("avail_snapshot")
    snap = {}
    for u in states:
        for it in u["items"]:
            if not it["tmdb"] or it["done"] or not it.get("released"):
                continue
            snap[it["id"]] = bool(it.get("available"))
            if prev is not None and snap[it["id"]] and prev.get(it["id"]) is False:
                nxt = it.get("next") or {}
                det = f"{u['name']} · " + (f"T{nxt['s']} já disponível" if nxt.get("s") is not None else "Filme já disponível")
                _alert("item:" + it["id"], it["title"], det, it.get("plex"))
    # shows in progress outside the universes: next episode became available
    try:
        for n in await C.scrob_next_up():
            st, s = n.get("show_tmdb_id"), n.get("season_number")
            if not st or s is None:
                continue
            t = await C.seerr_tv(st)
            mi = t.get("mediaInfo") or {}
            ok = any(x.get("seasonNumber") == s and x.get("status") in (4, 5) for x in mi.get("seasons", []) or [])
            k = f"show:{st}:{s}"
            snap[k] = ok
            if prev is not None and ok and prev.get(k) is False:
                _alert(k, n.get("show_title"), f"T{s} chegou ao Plex · próximo E{n.get('episode_number')}", mi.get("plexUrl"))
    except Exception as ex:
        log.warning("arrivals next-up: %s", ex)
    # anything requested from the app
    for r in store.q("SELECT * FROM requests WHERE done=0"):
        try:
            d = await (C.seerr_movie(r["tmdb"]) if r["media_type"] == "movie" else C.seerr_tv(r["tmdb"]))
        except Exception:
            continue
        mi = d.get("mediaInfo") or {}
        seasons = json.loads(r["seasons"] or "null")
        if r["media_type"] == "movie" or not seasons:
            ok = mi.get("status") in (4, 5) if seasons else mi.get("status") == 5
        else:
            st = {x["seasonNumber"]: x.get("status") for x in mi.get("seasons", []) or []}
            ok = all(st.get(n) == 5 for n in seasons)
        if ok:
            _alert("req:" + r["k"], r["title"] or d.get("title") or d.get("name"), "O teu pedido chegou ao Plex", mi.get("plexUrl"))
            store.x("UPDATE requests SET done=1 WHERE k=?", (r["k"],))
    store.set_setting("avail_snapshot", snap)


# ---------------------------------------------------------------- stats ("Wrapped")
def stats(hist, year=None):
    import collections
    evs = [h for h in hist if h.get("at")]
    years = sorted({h["at"][:4] for h in evs}, reverse=True)
    year = str(year or (years[0] if years else today().year))
    ev = [h for h in evs if h["at"].startswith(year)]
    mins = lambda h: h.get("runtime") or (DEFAULT_EP_MIN if h["t"] == "episode" else 110)
    eps = [h for h in ev if h["t"] == "episode"]
    movies = [h for h in ev if h["t"] == "movie"]
    shows = collections.Counter(h["show"] for h in eps if h.get("show"))
    show_min = collections.Counter()
    for h in eps:
        show_min[h.get("show")] += mins(h)
    months = collections.Counter(h["at"][:7] for h in ev)
    month_min = collections.Counter()
    for h in ev:
        month_min[h["at"][:7]] += mins(h)
    days = collections.Counter(h["at"][:10] for h in ev)
    binge = collections.Counter((h["at"][:10], h.get("show")) for h in eps)
    # longest streak of consecutive days with something watched
    ds = sorted({dt.date.fromisoformat(d) for d in days})
    best = cur = 0
    prev = None
    for d in ds:
        cur = cur + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, cur)
        prev = d
    bd = binge.most_common(1)
    # import days (e.g. a TV Time import) would distort "best day": ignore days with > 40 events
    real_days = [(d, n) for d, n in days.most_common() if n <= 40]
    return {
        "year": year, "years": years,
        "hours": round(sum(mins(h) for h in ev) / 60),
        "episodes": len(eps), "movies": len(movies), "shows": len(shows),
        "top_shows": [{"title": t, "episodes": n, "hours": round(show_min[t] / 60, 1)} for t, n in shows.most_common(8)],
        "movies_list": [h["title"] for h in sorted(movies, key=lambda h: h["at"])][-12:],
        "months": [{"month": m, "count": months[m], "hours": round(month_min[m] / 60, 1)} for m in sorted(months)],
        "best_day": {"date": real_days[0][0], "count": real_days[0][1]} if real_days else None,
        "binge": {"date": bd[0][0][0], "show": bd[0][0][1], "episodes": bd[0][1]} if bd and bd[0][1] <= 40 else None,
        "streak": best, "active_days": len(days),
    }


# ---------------------------------------------------------------- achievements
def achievements(states):
    out = []
    for u in states:
        items = [i for i in u["items"] if not i["upcoming"]]
        def block(name, its, kind):
            if not its:
                return None
            done = sum(1 for i in its if i["done"])
            return {"name": name, "kind": kind, "done": done, "total": len(its), "earned": done == len(its)}
        medals = []
        started = any(i["started"] or i["done"] for i in items)
        medals.append({"name": "Primeira paragem", "kind": "start", "done": int(started), "total": 1, "earned": started})
        for sec in dict.fromkeys(i.get("section") for i in items if i.get("section")):
            m = block(sec, [i for i in items if i.get("section") == sec and i["grade"] in ("e", "r")], "section")
            if m:
                medals.append(m)
        m = block("Essenciais completos", [i for i in items if i["grade"] == "e"], "essential")
        if m:
            medals.append(m)
        m = block("Linha completa", [i for i in items if i["grade"] in ("e", "r", "q")], "all")
        if m:
            medals.append(m)
        out.append({"id": u["id"], "name": u["name"], "color": u["color"], "medals": medals,
                    "earned": sum(1 for m in medals if m["earned"]), "total": len(medals)})
    return out
