"""把原始下载整理成固定快照 data/places/*.csv。后面每一步只读快照，不再读原始文件。"""
import collections
import csv
import json
import pathlib
import re

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "places"
FOOD_WORDS = re.compile(r"hawker|food cent|market|makan|food village|cooked food", re.I)


def load(name):
    return json.loads((RAW / name).read_text("utf-8"))


def write(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(name, len(rows))


def station(name):
    """官方站名去掉 MRT STATION 之类的后缀。"""
    return re.sub(r"\s+(MRT|LRT)?\s*STATION$", "", name.strip(), flags=re.I).title()


def gov_places():
    names, served = load("bus_names.json"), collections.defaultdict(set)
    for no, s in load("bus_services.json").items():
        for route in s["routes"]:
            for code in route:
                served[code].add(no)
    rows = []

    def add(kind, key, f, **kw):
        x, y = f["geometry"]["coordinates"][:2]
        rows.append(dict(dict(id=f"{kind}:{key}", kind=kind, name="", code="", house="", street="", postcode="",
                              status="", services="", lat=round(y, 6), lon=round(x, 6),
                              lat2="", lon2="", updated=f["properties"]["FMEL_UPD_D"][:8]), **kw))

    for f in load("gov_bus_stop.geojson")["features"]:
        code = f["properties"]["BUS_STOP_NUM"]
        n = names.get(code)
        add("bus", code, f, code=code, name=n[2] if n else "", street=n[3] if n else "",
            services=len(served[code]) if n else "", lat2=n[1] if n else "", lon2=n[0] if n else "")
    seen = collections.Counter()
    for f in load("gov_mrt_exit.geojson")["features"]:
        p = f["properties"]
        ex = re.sub(r"^exit\s*", "", p["EXIT_CODE"].strip(), flags=re.I).upper()
        key = f"{station(p['STATION_NA'])}-{ex}".replace(" ", "_")
        seen[key] += 1
        add("exit", key + (f"#{seen[key]}" if seen[key] > 1 else ""), f, name=station(p["STATION_NA"]), code=ex)
    for f in load("gov_hawker.geojson")["features"]:
        p = f["properties"]
        full = p["NAME"] if not p["ADDRESSBUILDINGNAME"] else f"{p['NAME']} / {p['ADDRESSBUILDINGNAME']}"
        add("hawker", p["OBJECTID"], f, name=full, house=p["ADDRESSBLOCKHOUSENUMBER"], street=p["ADDRESSSTREETNAME"],
            postcode=p["ADDRESSPOSTALCODE"], status=p["STATUS"])
    return rows


def osm_places():
    rows, done = [], set()
    station_of = {}
    for r in load("osm_station_groups.json")["elements"]:
        for m in r["members"]:
            if m["type"] == "node":
                station_of.setdefault(m["ref"], r["tags"].get("name:en") or r["tags"].get("name", ""))
    for src in ("osm_places.json", "osm_near_hawker.json"):
        for e in load(src)["elements"]:
            key = f"{e['type']}/{e['id']}"
            t = e["tags"]
            name = t.get("name:en") or t.get("name", "")
            if key in done:
                continue
            if t.get("highway") == "bus_stop":
                kind = "bus"
            elif t.get("railway") in ("subway_entrance", "train_station_entrance"):
                kind = "exit"
            elif t.get("highway") or t.get("railway") or t.get("public_transport") or t.get("shop") == "supermarket":
                continue
            elif t.get("amenity") in ("food_court", "marketplace", "hawker_centre") or FOOD_WORDS.search(name):
                kind = "hawker"
            elif src == "osm_near_hawker.json" and (t.get("building") or t.get("shop") == "mall") and e["type"] != "node":
                kind = "hawker"
            else:
                continue
            done.add(key)
            c = e if e["type"] == "node" else e["center"]
            rows.append(dict(
                id=key, kind=kind, name=name, alt=t.get("alt_name") or t.get("old_name") or "",
                code=(t.get("ref") or "").strip().upper(), house=t.get("addr:housenumber", ""),
                street=t.get("addr:street", ""), postcode=t.get("addr:postcode", ""),
                category=t.get("amenity") or t.get("disused:amenity", "") or t.get("shop") or
                ("building" if t.get("building") else t.get("landuse", "")),
                network=t.get("network") or t.get("operator") or "",
                closed=int(any(k.startswith(("disused:", "abandoned:", "was:", "removed:")) for k in t)),
                note=(t.get("note") or t.get("fixme") or t.get("description") or "")[:120].replace("\n", " "),
                station_group=station_of.get(e["id"], "") if kind == "exit" else "",
                lat=round(c["lat"], 6), lon=round(c["lon"], 6), updated=e["timestamp"][:10].replace("-", "")))
    return rows


def homes():
    """组屋楼栋位置（建筑轮廓，有邮编和街道代码）接上户数（有街道名）。

    两张表没有共同编号。做法：同一条街上的楼号集合几乎是唯一的，用楼号集合的重合度把街道代码对到街道名。
    """
    polys, by_code = {}, collections.defaultdict(set)
    postal = {}
    for f in load("gov_hdb_building.geojson")["features"]:
        p, g = f["properties"], f["geometry"]
        ring = np.array(g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0])[:, :2]
        k = (p["ST_COD"], p["BLK_NO"])
        polys[k] = ring.mean(axis=0)
        postal[k] = p["POSTAL_COD"]
        by_code[p["ST_COD"]].add(p["BLK_NO"])
    units, by_street = {}, collections.defaultdict(set)
    with open(RAW / "gov_hdb_property.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            units[(r["street"], r["blk_no"])] = int(r["total_dwelling_units"])
            by_street[r["street"]].add(r["blk_no"])
    pairs = sorted(((len(a & b) / len(a | b), len(a & b), s, c) for s, a in by_street.items()
                    for c, b in by_code.items() if a & b), reverse=True)
    street_of, used = {}, set()
    for j, n, s, c in pairs:
        if s not in used and c not in street_of and (j >= 0.5 or n >= 8):
            street_of[c] = s
            used.add(s)
    rows, hit = [], 0
    for (code, blk), xy in polys.items():
        u = units.get((street_of.get(code), blk), 0)
        if u:
            hit += u
            rows.append(dict(postcode=postal[(code, blk)], block=blk, street=street_of[code], homes=u,
                             lat=round(xy[1], 6), lon=round(xy[0], 6)))
    total = sum(units.values())
    print(f"homes located {hit}/{total} = {hit / total:.3f}")
    rows.sort(key=lambda r: (r["postcode"], r["block"]))
    return rows, dict(homes_total=total, homes_located=hit, located_share=round(hit / total, 4))


def entrances():
    return [dict(id=f"node/{e['id']}", ref=e["tags"].get("ref", "").upper(), lat=e["lat"], lon=e["lon"])
            for e in sorted(load("osm_near_exit.json")["elements"], key=lambda e: e["id"]) if "railway" not in e["tags"]]


def only_in_name_table():
    have = {f["properties"]["BUS_STOP_NUM"] for f in load("gov_bus_stop.geojson")["features"]}
    return [dict(code=c, name=v[2], street=v[3], lat=v[1], lon=v[0])
            for c, v in sorted(load("bus_names.json").items()) if c not in have]


def basemap():
    """网页底图：海岸线、轨道、快速路，化简到约 25 米精度，不用联网取图。"""
    from shapely.geometry import LineString, box
    from shapely.ops import linemerge
    window, groups = box(103.59, 1.21, 104.05, 1.475), collections.defaultdict(list)
    for e in load("osm_base.json")["elements"]:
        t = e["tags"]
        kind = "coast" if t.get("natural") else "rail" if t.get("railway") else "road"
        if len(e["geometry"]) > 1:
            groups[kind].append(LineString([(p["lon"], p["lat"]) for p in e["geometry"]]))
    out = {}
    for kind, lines in groups.items():
        merged = linemerge(lines)
        rows = []
        for g in getattr(merged, "geoms", [merged]):
            g = g.intersection(window).simplify(0.00022)
            for q in getattr(g, "geoms", [g]):
                if q.length > 0.002:
                    rows.append([[round(x, 4), round(y, 4)] for x, y in q.coords])
        out[kind] = rows
    path = OUT / "basemap.json"
    path.write_text(json.dumps(out, separators=(",", ":")), "utf-8", newline="\n")
    print("basemap", {k: len(v) for k, v in out.items()}, path.stat().st_size)


def main():
    basemap()
    write("bus_only_in_name_table.csv", only_in_name_table())
    write("entrances.csv", entrances())
    write("gov.csv", sorted(gov_places(), key=lambda r: r["id"]))
    write("osm.csv", sorted(osm_places(), key=lambda r: r["id"]))
    rows, info = homes()
    write("homes.csv", rows)
    (OUT / "homes_info.json").write_text(json.dumps(info, indent=1), "utf-8", newline="\n")


if __name__ == "__main__":
    main()
