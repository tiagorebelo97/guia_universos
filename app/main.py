import asyncio
import logging
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import clients as C
from . import engine as G
from . import store

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("guia")
logging.getLogger("httpx").setLevel(logging.WARNING)
app = FastAPI(title="Guia de Universos")
HERE = os.path.dirname(__file__)

_cache = {"states": None, "W": None}
_lock = asyncio.Lock()


async def states(force=False):
    async with _lock:
        if force or _cache["states"] is None:
            _cache["states"], _cache["W"] = await G.universe_states(force=force)
        return _cache["states"], _cache["W"]


async def _warm():
    try:
        st, _ = await states(force=True)
        await G.check_arrivals(st)
        log.info("warm-up done")
    except Exception as ex:
        log.warning("warm-up failed: %s", ex)


async def _refresher():
    while True:
        await asyncio.sleep(900)
        await _warm()


@app.on_event("startup")
async def startup():
    asyncio.create_task(_warm())
    asyncio.create_task(_refresher())


@app.get("/")
async def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"))


app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")


@app.get("/api/health")
async def health():
    out = {}
    for name, coro in (("scrob", C.scrob_next_up(force=True)), ("seerr", C.seerr("/status", max_age=0)),
                       ("free_gb", C.free_space_gb())):
        try:
            r = await coro
            out[name] = r if name == "free_gb" else "ok"
        except Exception as ex:
            out[name] = f"erro: {ex}"
    return out


@app.get("/api/universes")
async def api_universes(refresh: bool = False):
    s, _ = await states(force=refresh)
    return {"universes": s, "scope": store.setting("scope", "er"), "seerr": C.SEERR_PUBLIC,
            "excluded": store.setting("excluded_universes", [])}


class Toggle(BaseModel):
    id: str
    enabled: bool


@app.post("/api/universe-toggle")
async def api_toggle(b: Toggle):
    ex = set(store.setting("excluded_universes", []))
    (ex.discard if b.enabled else ex.add)(b.id)
    store.set_setting("excluded_universes", sorted(ex))
    return {"ok": True}


@app.post("/api/refresh")
async def api_refresh():
    store.x("DELETE FROM cache WHERE k LIKE 'scrob:%' OR k='maint' OR k LIKE 'seerr:/movie/%' "
            "OR k LIKE 'seerr:/tv/%' OR k LIKE 'seerr:/discover/%'")
    st, _ = await states(force=True)
    await G.check_arrivals(st)
    return {"ok": True}


class Filters(BaseModel):
    max_minutes: int | None = None
    end_by: str | None = None  # "23:30" -> computed client-side into max_minutes
    kind: str | None = None
    only_plex: bool = True
    universe: str | None = None
    genre: str | None = None


@app.post("/api/draw")
async def api_draw(f: Filters):
    s, W = await states()
    scope = store.setting("scope", "er")
    cands = await G.candidates(s, W, scope)
    pool = G.filter_cands(cands, f.model_dump())
    c = G.pick(pool)
    if not c:
        return {"result": None, "pool": 0, "total": len(cands)}
    G.record_draw(c)
    return {"result": c, "pool": len(pool), "total": len(cands)}


@app.get("/api/candidates")
async def api_candidates():
    s, W = await states()
    cands = await G.candidates(s, W, store.setting("scope", "er"))
    genres = sorted({g for c in cands for g in c["genres"] if g})
    return {"candidates": cands, "genres": genres}


class Snooze(BaseModel):
    ukey: str
    days: int = 3


@app.post("/api/snooze")
async def api_snooze(b: Snooze):
    G.snooze(b.ukey, b.days)
    return {"ok": True}


@app.get("/api/draws")
async def api_draws():
    return store.q("SELECT id, ts, label FROM draws ORDER BY ts DESC LIMIT 50")


class DrawDel(BaseModel):
    id: int | None = None  # None = apagar todos


@app.post("/api/draws/delete")
async def api_draws_delete(b: DrawDel):
    if b.id is None:
        store.x("DELETE FROM draws")
    else:
        store.x("DELETE FROM draws WHERE id=?", (b.id,))
    return {"ok": True}


@app.get("/api/continue")
async def api_continue():
    s, W = await states()
    cands = await G.candidates(s, W, store.setting("scope", "er"))
    return [c for c in cands if "A meio" in c["reasons"]]


@app.get("/api/catchup")
async def api_catchup():
    s, _ = await states()
    return G.catchup_targets(s)


class Catchup(BaseModel):
    ids: list[str]


@app.post("/api/catchup")
async def api_catchup_set(b: Catchup):
    store.set_setting("catchup", b.ids)
    return {"ok": True}


class Scope(BaseModel):
    scope: str


@app.post("/api/scope")
async def api_scope(b: Scope):
    if b.scope not in ("e", "er", "all"):
        raise HTTPException(400, "scope")
    store.set_setting("scope", b.scope)
    _cache["states"] = None
    return {"ok": True}


@app.get("/api/abandoned")
async def api_abandoned():
    return await G.abandoned()


class Drop(BaseModel):
    tmdb: int


@app.post("/api/abandoned/keep")
async def api_keep(b: Drop):
    G.snooze(f"abandon:{b.tmdb}", G.ABANDON_DAYS)
    return {"ok": True}


@app.post("/api/abandoned/drop")
async def api_drop(b: Drop):
    await C.scrob_drop_show(b.tmdb)
    return {"ok": True}


@app.get("/api/calendar")
async def api_calendar():
    s, _ = await states()
    return await G.calendar(s)


@app.get("/calendar.ics")
async def api_ics():
    s, _ = await states()
    return PlainTextResponse(G.ics(await G.calendar(s, days=365)), media_type="text/calendar")


@app.get("/api/request-plan/{uid}")
async def api_request_plan(uid: str, scope: str = "e"):
    s, _ = await states()
    u = next((x for x in s if x["id"] == uid), None)
    if not u:
        raise HTTPException(404)
    return await G.plan_request(u, scope)


class Req(BaseModel):
    media_type: str
    tmdb: int
    seasons: list[int] | None = None
    title: str | None = None


@app.post("/api/request")
async def api_request(b: Req):
    try:
        await C.seerr_request(b.media_type, b.tmdb, b.seasons)
    except Exception as ex:
        raise HTTPException(502, str(ex))
    G.record_request(b.media_type, b.tmdb, b.seasons, b.title)
    return {"ok": True}


class Match(BaseModel):
    item_id: str
    media_type: str
    tmdb: int


@app.get("/api/search")
async def api_search(q: str):
    d = await C.seerr("/search", {"query": q, "page": 1, "language": "en"}, max_age=3600)
    return [{"tmdb": r["id"], "media_type": r["mediaType"], "title": r.get("title") or r.get("name"),
             "year": (r.get("releaseDate") or r.get("firstAirDate") or "")[:4]}
            for r in d.get("results", []) if r.get("mediaType") in ("movie", "tv")]


@app.post("/api/match")
async def api_match(b: Match):
    store.x("INSERT OR REPLACE INTO match VALUES (?,?,?,1,NULL)", (b.item_id, b.media_type, b.tmdb))
    _cache["states"] = None
    return {"ok": True}


@app.get("/api/alerts")
async def api_alerts():
    rows = store.q("SELECT id, ts, title, detail, plex, read FROM alerts ORDER BY ts DESC LIMIT 60")
    return {"alerts": rows, "unread": sum(1 for r in rows if not r["read"])}


@app.post("/api/alerts/read")
async def api_alerts_read():
    store.x("UPDATE alerts SET read=1 WHERE read=0")
    return {"ok": True}


@app.get("/api/stats")
async def api_stats(year: str | None = None):
    hist = await C.scrob_history()
    return G.stats(hist, year)


@app.get("/api/achievements")
async def api_achievements():
    s, _ = await states()
    return G.achievements(s)
