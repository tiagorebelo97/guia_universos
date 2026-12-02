"""Mock Scrob + Seerr + Radarr + Maintainerr for local testing."""
import json, os
from fastapi import FastAPI, Request

app = FastAPI()
U = json.load(open(os.path.join(os.path.dirname(__file__), "..", "app", "universes.json")))
SHOWS, MOVIES = {}, {}
nid = 1000
for u in U:
    for it in u["items"]:
        key = (it["query"], it["type"])
        tgt = SHOWS if it["type"] == "tv" else MOVIES
        if key not in tgt:
            nid += 1
            tgt[key] = {"id": nid, "title": it["query"], "year": it.get("query_year") or 2027, "seasons": 1,
                        "upcoming": bool(it.get("upcoming"))}
        if it.get("seasons"):
            tgt[key]["seasons"] = max(tgt[key]["seasons"], it["seasons"][1])
        if not it.get("upcoming"):
            tgt[key]["upcoming"] = False
SHOWS[("Severance", "tv")] = {"id": 5001, "title": "Severance", "year": 2022, "seasons": 2, "upcoming": False}
MOVIES[("Sinners", "movie")] = {"id": 5002, "title": "Sinners", "year": 2025, "seasons": 0, "upcoming": False}
BY_ID = {v["id"]: (k[1], v) for k, v in list(SHOWS.items()) + list(MOVIES.items())}
NOT_IN_PLEX = {"Andor", "Star Wars: The Clone Wars"}


def sid(title):
    return SHOWS[(title, "tv")]["id"]


def mid(title):
    return MOVIES[(title, "movie")]["id"]


def eps(title):
    return 14 if title == "Yellowstone" else 8


HIST = []
def mv(t): HIST.append({"media": {"type": "movie", "tmdb_id": mid(t), "title": t}, "watched_at": "2026-10-01T20:00:00"})
def ep(t, s, e, when="2026-11-20T21:00:00"): HIST.append({"media": {"type": "episode", "tmdb_id": 1, "season_number": s, "episode_number": e, "show_tmdb_id": sid(t), "show_title": t}, "watched_at": when})

mcu = [it["query"] for it in U[0]["items"]]
for t in mcu[: mcu.index("Captain Marvel") + 1]:
    if ("" + t, "movie") in MOVIES:
        mv(t)
    elif (t, "tv") in SHOWS:
        pass
for t in ("Star Wars", "The Empire Strikes Back", "Return of the Jedi"):
    mv(t)
for e in (1, 2, 3):
    ep("Star Wars: The Clone Wars", 1, e)
for s in (1, 2, 3, 4):
    for e in range(1, 9):
        ep("Yellowstone", s, e)
for e in range(1, 9):
    ep("Yellowstone", 5, e)
ep("Severance", 2, 1); ep("Severance", 2, 2)
for s in (1, 2):
    for e in range(1, 9):
        ep("Breaking Bad", s, e, "2026-06-01T21:00:00")


@app.get("/scrob/history")
def history(page: int = 1, page_size: int = 20, api_key: str = ""):
    assert api_key == "SK"
    tp = max(1, -(-len(HIST) // page_size))
    return {"page": page, "total_pages": tp, "results": HIST[(page - 1) * page_size: page * page_size]}


@app.get("/scrob/history/next-up")
def nextup(api_key: str = ""):
    return {"next_up": [
        {"show_tmdb_id": sid("Yellowstone"), "show_title": "Yellowstone", "season_number": 5, "episode_number": 9, "title": "Ep 9", "runtime": 50, "last_watched_at": "2026-11-20T21:00:00"},
        {"show_tmdb_id": 5001, "show_title": "Severance", "season_number": 2, "episode_number": 3, "title": "Who Is Alive?", "runtime": 50, "last_watched_at": "2026-11-20T21:00:00"},
        {"show_tmdb_id": sid("Breaking Bad"), "show_title": "Breaking Bad", "season_number": 3, "episode_number": 1, "title": "No Más", "runtime": 47, "last_watched_at": "2026-06-01T21:00:00", "episodes_left": 46},
    ]}


@app.post("/scrob/history/drop/show")
async def drop(r: Request):
    return {"ok": True, "body": await r.json()}


@app.get("/seerr/api/v1/search")
def search(query: str, page: int = 1, language: str = "en"):
    res = []
    for (t, mt), v in list(SHOWS.items()) + list(MOVIES.items()):
        if query.lower() in t.lower():
            d = f"{v['year']}-05-01"
            res.append({"id": v["id"], "mediaType": mt, ("title" if mt == "movie" else "name"): t,
                        ("releaseDate" if mt == "movie" else "firstAirDate"): d})
    return {"results": res}


def info(v, mt):
    st = 1 if v["upcoming"] or v["title"] in NOT_IN_PLEX else 5
    mi = {"status": st, "plexUrl": f"https://app.plex.tv/desktop#!/x/{v['id']}"}
    if mt == "tv":
        mi["seasons"] = [{"seasonNumber": n, "status": st} for n in range(1, v["seasons"] + 1)]
    return mi


@app.get("/seerr/api/v1/movie/{i}")
def movie(i: int):
    mt, v = BY_ID[i]
    d = "2027-12-18" if v["upcoming"] else f"{v['year']}-05-01"
    return {"id": i, "title": v["title"], "runtime": 130 if v["title"] != "Ant-Man" else 95, "releaseDate": d,
            "genres": [{"name": "Action"}], "overview": "Sinopse do filme", "posterPath": "/p.jpg", "mediaInfo": info(v, mt)}


@app.get("/seerr/api/v1/tv/{i}")
def tv(i: int):
    mt, v = BY_ID[i]
    return {"id": i, "name": v["title"], "episodeRunTime": [50], "firstAirDate": f"{v['year']}-01-01",
            "seasons": [{"seasonNumber": 0}] + [{"seasonNumber": n} for n in range(1, v["seasons"] + 1)],
            "genres": [{"name": "Drama"}], "externalIds": {"tvdbId": i + 90000}, "mediaInfo": info(v, mt)}


@app.get("/seerr/api/v1/tv/{i}/season/{n}")
def season(i: int, n: int):
    mt, v = BY_ID[i]
    date = "2027-06-01" if v["upcoming"] else f"{v['year']}-02-01"
    return {"episodes": [{"episodeNumber": e, "seasonNumber": n, "name": f"{v['title']} {n}x{e}", "airDate": date,
                          "overview": "SPOILER sinopse"} for e in range(1, eps(v["title"]) + 1)]}


@app.get("/seerr/api/v1/discover/watchlist")
def wl(page: int = 1):
    return {"totalPages": 1, "results": [{"tmdbId": 5002, "mediaType": "movie", "title": "Sinners"}]}


@app.get("/seerr/api/v1/status")
def status():
    return {"version": "mock"}


@app.post("/seerr/api/v1/request")
async def req(r: Request):
    return {"id": 1, "body": await r.json()}


@app.get("/radarr/api/v3/rootfolder")
def rf():
    return [{"freeSpace": 3.3e12}]


@app.get("/radarr/api/v3/calendar")
def rc(start: str, end: str):
    return [{"title": "Avengers: Doomsday", "inCinemas": "2026-12-18"}]


@app.get("/sonarr/api/v3/calendar")
def sc(start: str, end: str, includeSeries: str = ""):
    return [{"airDateUtc": "2026-12-05T02:00:00Z", "seasonNumber": 2, "episodeNumber": 6, "title": "Ep", "series": {"title": "Severance"}}]


@app.get("/maint/api/collections")
def mc():
    return [{"deleteAfterDays": 30, "media": [{"tmdbId": 5001, "addDate": "2026-11-20T00:00:00Z"}]}]
