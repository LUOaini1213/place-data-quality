"""下载原始数据到 data/raw/（不进仓），并把网址、时间、大小、SHA-256 记进 data/sources.json。

公开数据会更新，重新下载得到的内容和仓里的结果会不同；复现仓里的数字用 data/places/ 里的固定快照即可。
"""
import datetime
import hashlib
import json
import pathlib
import time

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
GOV = {
    "gov_bus_stop.geojson": ("d_3f172c6feb3f4f92a2f47d93eed2908a", "LTA Bus Stop", "Land Transport Authority"),
    "gov_mrt_exit.geojson": ("d_b39d3a0871985372d7e1637193335da5", "LTA MRT Station Exit", "Land Transport Authority"),
    "gov_hawker.geojson": ("d_4a086da0a5553be1d89383cd90d07ecd", "Hawker Centres", "National Environment Agency"),
    "gov_hdb_building.geojson": ("d_16b157c52ed637edd6ba1232e026258d", "HDB Existing Building", "Housing & Development Board"),
    "gov_hdb_property.csv": ("d_17f5382f26140b1fdae0ba2ef6239d2f", "HDB Property Information", "Housing & Development Board"),
}
OVERPASS = "https://overpass-api.de/api/interpreter"
BUS = {
    "bus_names.json": "https://data.busrouter.sg/v1/stops.min.json",
    "bus_services.json": "https://data.busrouter.sg/v1/services.min.json",
}
BOX = "(area.sg)"
QUERY = f"""[out:json][timeout:170];
area["ISO3166-1"="SG"][admin_level=2]->.sg;
(
 node["highway"="bus_stop"]{BOX};
 node["railway"~"^(subway_entrance|train_station_entrance)$"]{BOX};
 nwr["amenity"~"^(food_court|marketplace|hawker_centre|hawker_center)$"]{BOX};
 nwr["name"~"hawker|food cent|market",i]{BOX};
 nwr["disused:amenity"~"^(food_court|marketplace)$"]{BOX};
 nwr["disused:highway"="bus_stop"]{BOX};
);
out meta center;"""
COAST = f"""[out:json][timeout:170];
area["ISO3166-1"="SG"][admin_level=2]->.sg;
(way["natural"="coastline"](1.15,103.59,1.48,104.10);
 way["railway"~"^(subway|light_rail)$"](area.sg);
 way["highway"~"^(motorway|trunk)$"](area.sg););
out geom;"""


STATION = """[out:json][timeout:170];
area["ISO3166-1"="SG"][admin_level=2]->.sg;
node["railway"~"^(subway_entrance|train_station_entrance)$"](area.sg);
rel(bn)["public_transport"="stop_area"];
out body;"""


def near_hawker():
    """官方小贩中心 150 米内所有有名字的 OSM 要素：有些小贩中心在 OSM 里只标成一栋楼。"""
    pts = [f["geometry"]["coordinates"] for f in json.loads((RAW / "gov_hawker.geojson").read_text("utf-8"))["features"]]
    parts = "".join(f'nwr["name"](around:150,{y:.6f},{x:.6f});' for x, y in pts)
    return f"[out:json][timeout:170];({parts});out meta center;"


def near_exit():
    """官方出口 60 米内的普通入口点：高架站的出口在 OSM 里常按建筑入口登记，不带地铁标签。"""
    pts = [f["geometry"]["coordinates"] for f in json.loads((RAW / "gov_mrt_exit.geojson").read_text("utf-8"))["features"]]
    parts = "".join(f'node["entrance"](around:60,{p[1]:.6f},{p[0]:.6f});' for p in pts)
    return f"[out:json][timeout:170];({parts});out meta;"


def save(name, body, rec, log):
    (RAW / name).write_bytes(body)
    rec.update(file=name, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(),
               downloaded_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
    log[name] = rec
    (ROOT / "data" / "sources.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    print(name, len(body))


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    path = ROOT / "data" / "sources.json"
    log = json.loads(path.read_text("utf-8")) if path.exists() else {}
    c = httpx.Client(timeout=180, transport=httpx.HTTPTransport(retries=3), follow_redirects=True, headers={"User-Agent": "place-data-quality/1.0"})
    for name, (did, title, owner) in GOV.items():
        if (RAW / name).exists():
            continue
        meta = c.get(f"https://api-production.data.gov.sg/v2/public/api/datasets/{did}/metadata").json()["data"]
        for _ in range(12):
            r = c.get(f"https://api-open.data.gov.sg/v1/public/api/datasets/{did}/poll-download").json()
            url = (r.get("data") or {}).get("url")
            if url:
                break
            time.sleep(4)
        save(name, c.get(url).content, dict(
            title=title, owner=owner, page=f"https://data.gov.sg/datasets/{did}/view",
            dataset_updated=meta.get("lastUpdatedAt"),
            licence="Singapore Open Data Licence", licence_url="https://data.gov.sg/open-data-licence"), log)
    for name, url in BUS.items():
        if (RAW / name).exists():
            continue
        r = c.get(url)
        r.raise_for_status()
        save(name, r.content, dict(
            title="LTA bus stop names and bus services, republished by SG Bus Data", owner="Land Transport Authority",
            page="https://github.com/cheeaun/sgbusdata", dataset_updated=r.headers.get("last-modified"),
            licence="Singapore Open Data Licence",
            licence_url="https://datamall.lta.gov.sg/content/datamall/en/SingaporeOpenDataLicence.html"), log)
    for name, q in (("osm_places.json", QUERY), ("osm_base.json", COAST), ("osm_station_groups.json", STATION),
                    ("osm_near_hawker.json", near_hawker()),
                    ("osm_near_exit.json", near_exit())):
        if (RAW / name).exists():
            continue
        r = c.post(OVERPASS, data={"data": q})
        r.raise_for_status()
        body = r.json()
        save(name, r.content, dict(
            title="OpenStreetMap via Overpass API", owner="OpenStreetMap contributors", page=OVERPASS, query=q,
            dataset_updated=body["osm3s"]["timestamp_osm_base"],
            licence="ODbL 1.0", licence_url="https://opendatacommons.org/licenses/odbl/1-0/"), log)


if __name__ == "__main__":
    main()
