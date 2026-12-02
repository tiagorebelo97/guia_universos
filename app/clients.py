"""Thin async clients for Scrob, Seerr, Radarr, Sonarr and Maintainerr."""
import asyncio
import logging
import os
import re
import unicodedata
from urllib.parse import quote

import httpx

from . import store

log = logging.getLogger("guia")
E = os.environ.get
SCROB_URL = E("SCROB_URL", "http://192.168.0.11:7330/api/proxy").rstrip("/")
SCROB_KEY = E("SCROB_API_KEY", "")
SEERR_URL = E("SEERR_URL", "http://192.168.0.5:5055").rstrip("/")
SEERR_PUBLIC = E("SEERR_PUBLIC_URL", SEERR_URL).rstrip("/")
SEERR_KEY = E("SEERR_API_KEY", "")
RADARR_URL = E("RADARR_URL", "http://192.168.0.7:7878").rstrip("/")
RADARR_KEY = E("RADARR_API_KEY", "")
SONARR_URL = E("SONARR_URL", "http://192.168.0.9:8989").rstrip("/")
SONARR_KEY = E("SONARR_API_KEY", "")
MAINT_URL = E("MAINTAINERR_URL", "http://192.168.0.21:6246").rstrip("/")

_http = httpx.AsyncClient(timeout=20)
_sem = asyncio.Semaphore(int(E("SEERR_CONCURRENCY", "4")))

DAY = 86400


async def _get(url, headers=None, params=None):
    r = await _http.get(url, headers=headers, params=params)
    r.raise_for_status()
    return r.json()


# ---------------- Scrob ----------------
def _scrob_params(extra=None):
    p = {"api_key": SCROB_KEY}
    p.update(extra or {})
    return p


async def scrob_history(force=False):
    """All completed watch events, compacted. Cached 15 min."""
    if not force:
        c = store.cache_get("scrob:history", 900)
        if c is not None:
            return c
    out, page = [], 1
    while True:
        d = await _get(f"{SCROB_URL}/history", params=_scrob_params({"page": page, "page_size": 100}))
        for ev in d.get("results", []):
            m = ev.get("media", {})
            out.append({
                "t": m.get("type"), "tmdb": m.get("tmdb_id"), "s": m.get("season_number"), "e": m.get("episode_number"),
                "show_tmdb": m.get("show_tmdb_id"), "show_tvdb": m.get("show_tvdb_id"), "show": m.get("show_title"),
                "title": m.get("title"), "runtime": m.get("runtime"), "at": ev.get("watched_at"),
            })
        if page >= d.get("total_pages", 1):
            break
        page += 1
    store.cache_set("scrob:history", out)
    return out


async def scrob_next_up(force=False):
    if not force:
        c = store.cache_get("scrob:nextup", 900)
        if c is not None:
            return c
    d = await _get(f"{SCROB_URL}/history/next-up", params=_scrob_params())
    items = d.get("next_up", [])
    store.cache_set("scrob:nextup", items)
    return items


async def scrob_drop_show(tmdb_id):
    r = await _http.post(f"{SCROB_URL}/history/drop/show", params=_scrob_params(), json={"tmdb_id": tmdb_id})
    r.raise_for_status()
    store.x("DELETE FROM cache WHERE k='scrob:nextup'")


# ---------------- Seerr ----------------
def _sh():
    return {"X-Api-Key": SEERR_KEY}


async def seerr(path, params=None, max_age=int(E("SEERR_CACHE_HOURS", "2")) * 3600):
    k = "seerr:" + path + ("?" + str(sorted(params.items())) if params else "")
    c = store.cache_get(k, max_age)
    if c is not None:
        return c
    url = SEERR_URL + "/api/v1" + path
    if params:  # Seerr rejects '+' for spaces: encode with %20 (encodeURIComponent style)
        url += "?" + "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items())
    async with _sem:
        try:
            d = await _get(url, headers=_sh())
        except Exception as ex:  # keep serving stale data if Seerr hiccups
            stale = store.cache_get_any(k)
            if stale is not None:
                return stale
            raise ex
    store.cache_set(k, d)
    return d


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", "and")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _year(r):
    d = r.get("releaseDate") or r.get("firstAirDate") or ""
    return int(d[:4]) if d[:4].isdigit() else None


async def seerr_search_best(query, year, mtype):
    """Pick the best TMDB match for a universe item."""
    d = await seerr("/search", {"query": query, "page": 1, "language": "en"}, max_age=30 * DAY)
    best, best_score = None, -1
    nq = norm(query)
    for i, r in enumerate(d.get("results", [])):
        if r.get("mediaType") not in ("movie", "tv"):
            continue
        name = norm(r.get("title") or r.get("name"))
        score = 0
        if name == nq:
            score += 50
        elif nq in name or name in nq:
            score += 20
        if r.get("mediaType") == mtype:
            score += 25
        y = _year(r)
        if year and y:
            if y == year:
                score += 30
            elif abs(y - year) <= 1:
                score += 15
            elif abs(y - year) > 3:
                score -= 20
        score -= i  # TMDB popularity order as tiebreak
        if score > best_score:
            best, best_score = r, score
    return best


async def seerr_movie(tmdb):
    return await seerr(f"/movie/{tmdb}")


async def seerr_tv(tmdb):
    return await seerr(f"/tv/{tmdb}")


async def seerr_season(tmdb, n):
    return await seerr(f"/tv/{tmdb}/season/{n}")


async def seerr_watchlist():
    out, page = [], 1
    while page <= 10:
        try:
            d = await seerr("/discover/watchlist", {"page": page}, max_age=3600)
        except Exception:
            break
        out += d.get("results", [])
        if page >= d.get("totalPages", 1):
            break
        page += 1
    return out


async def seerr_request(media_type, tmdb, seasons=None):
    body = {"mediaType": media_type, "mediaId": tmdb}
    if media_type == "tv":
        body["seasons"] = seasons or "all"
    r = await _http.post(SEERR_URL + "/api/v1/request", headers=_sh(), json=body)
    if r.status_code >= 400:
        raise RuntimeError(f"Seerr {r.status_code}: {r.text[:200]}")
    store.x("DELETE FROM cache WHERE k LIKE ?", (f"seerr:/{media_type}/{tmdb}%",))
    return r.json()


# ---------------- *arr / Maintainerr ----------------
async def free_space_gb():
    for url, key in ((RADARR_URL, RADARR_KEY), (SONARR_URL, SONARR_KEY)):
        if not key:
            continue
        try:
            d = await _get(url + "/api/v3/rootfolder", headers={"X-Api-Key": key})
            if d:
                return round(min(f.get("freeSpace", 0) for f in d) / 1e9)
        except Exception as ex:
            log.warning("free space: %s", ex)
    return None


async def sonarr_calendar(start, end):
    if not SONARR_KEY:
        return []
    try:
        return await _get(SONARR_URL + "/api/v3/calendar", headers={"X-Api-Key": SONARR_KEY},
                          params={"start": start, "end": end, "includeSeries": "true"})
    except Exception as ex:
        log.warning("sonarr calendar: %s", ex)
        return []


async def radarr_calendar(start, end):
    if not RADARR_KEY:
        return []
    try:
        return await _get(RADARR_URL + "/api/v3/calendar", headers={"X-Api-Key": RADARR_KEY},
                          params={"start": start, "end": end})
    except Exception as ex:
        log.warning("radarr calendar: %s", ex)
        return []


async def maintainerr_leaving():
    """tmdb ids (movie or show) that Maintainerr collections will delete, with days left."""
    c = store.cache_get("maint", 3600)
    if c is not None:
        return {int(k): v for k, v in c.items()}
    out = {}
    try:
        cols = await _get(MAINT_URL + "/api/collections")
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc)
        for col in cols or []:
            days = col.get("deleteAfterDays")
            for m in col.get("media", []) or []:
                tid = m.get("tmdbId")
                if not tid:
                    continue
                left = None
                if days and m.get("addDate"):
                    try:
                        added = dt.datetime.fromisoformat(m["addDate"].replace("Z", "+00:00"))
                        left = max(0, days - (now - added).days)
                    except Exception:
                        pass
                out[int(tid)] = left if left is not None else 30
    except Exception as ex:
        log.warning("maintainerr: %s", ex)
    store.cache_set("maint", out)
    return out
