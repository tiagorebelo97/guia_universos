import json, re, sys
raw = json.load(open(sys.argv[1]))
KIND = {"F":"filme","S":"série","A":"animação","E":"especial","D":"documentário"}
A_MOVIES = {"The War of the Rohirrim","Predator: Killer of Killers","The Legend of Aang: The Last Airbender"}
OVR = {  # base title -> (query, year, type)
 "Star Wars: A New Hope": ("Star Wars", 1977, "movie"),
 "Dune|David Lynch": ("Dune", 1984, "movie"),
 "The Last Airbender|Shyamalan": ("The Last Airbender", 2010, "movie"),
 "Daredevil|Netflix": ("Daredevil", 2015, "tv"),
 "Harry Potter|série HBO": ("Harry Potter", 2026, "tv"),
 "Avatar: The Last Airbender|Netflix": ("Avatar: The Last Airbender", 2024, "tv"),
 "Avatar: The Last Airbender": ("Avatar: The Last Airbender", 2005, "tv"),
 "Lawmen: Bass Reeves": ("Lawmen: Bass Reeves", 2023, "tv"),
 "Harry Potter 20th Anniversary: Return to Hogwarts": ("Harry Potter 20th Anniversary: Return to Hogwarts", 2022, "movie"),
}
QFIX = {"Camp Cretaceous":"Jurassic World: Camp Cretaceous","Chaos Theory":"Jurassic World: Chaos Theory",
 "The Clone Wars":"Star Wars: The Clone Wars","The Bad Batch":"Star Wars: The Bad Batch","Tales of the Jedi":"Star Wars: Tales of the Jedi",
 "The Continental":"The Continental: From the World of John Wick","Maul: Shadow Lord":"Maul"}
AFTER = {("mcu","Echo"):"Hawkeye"}
out = []
for u in raw:
    items = []; section = None; first_year = {}
    for x in u["L"]:
        if x[0] == "§": section = x[1]; continue
        t, y, k, g = x[0], x[1], x[2], x[3]
        note = x[4] if len(x) > 4 else ""
        soon = bool(x[5]) if len(x) > 5 else False
        m = re.match(r"^(.*?)\s*\((.*)\)$", t)
        base, par = (m.group(1), m.group(2)) if m else (t, "")
        seasons = episodes = None
        sm = re.search(r"T(\d+)(?:–T?(\d+))?", par)
        if sm: seasons = [int(sm.group(1)), int(sm.group(2) or sm.group(1))]
        em = re.search(r"ep\. (\d+)–(\d+)", par)
        if em: episodes = [int(em.group(1)), int(em.group(2))]
        tag = par.split(",")[0].strip() if par and not re.match(r"^(T\d|[IVX]+$)", par) else ""
        key = base + ("|" + tag if tag else "")
        yr = int(re.search(r"\d{4}", str(y)).group()) if re.search(r"\d{4}", str(y)) else None
        if k in ("F","E","D"): mtype = "movie"
        elif k == "A": mtype = "movie" if base in A_MOVIES else "tv"
        else: mtype = "tv"
        q, qy = base, yr
        if key in OVR: q, qy, mtype = OVR[key]
        elif base in OVR: q, qy, mtype = OVR[base]
        elif mtype == "tv":
            fy = first_year.setdefault(key, yr); qy = fy
        q = QFIX.get(q, q)
        iid = u["id"] + "-" + re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
        it = {"id": iid, "title": t, "year": y, "kind": k, "grade": g, "type": mtype,
              "query": q, "query_year": qy, "section": section}
        if note: it["note"] = note
        if soon: it["upcoming"] = True
        if seasons: it["seasons"] = seasons
        if episodes: it["episodes"] = episodes
        items.append(it)
    for it in items:
        a = AFTER.get((u["id"], it["title"]))
        if a: it["after"] = next(i["id"] for i in items if i["title"].startswith(a))
    out.append({"id": u["id"], "name": u["n"], "color": u["c"], "subtitle": u["s"], "why": u["why"], "items": items})
json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
print(sum(len(u["items"]) for u in out), "items")
