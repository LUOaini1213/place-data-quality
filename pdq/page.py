"""把问题清单和底图装进一个网页文件 docs/index.html，双击就能开，不联网也能用。"""
import hashlib
import json

from . import data, findings

DATE = "2026-12-25"


def day(s):
    return f"{s[:4]}-{s[4:6]}-{s[6:]}" if len(s) == 8 else ""


def number(s):
    return float(s) if s not in ("", None) else ""


def run():
    gov, osm = {g["id"]: g for g in data.places("gov.csv")}, {o["id"]: o for o in data.places("osm.csv")}
    summary = json.loads((data.RESULTS / "summary.json").read_text("utf-8"))
    rows, near = [], {}
    grid = data.Grid([o for o in osm.values() if o["kind"] != "hawker" or o["category"] in ("food_court", "marketplace")])
    for r in data.read(data.RESULTS / "findings.csv"):
        g, o = gov.get(r["gov_id"]), osm.get(r["osm_id"])
        rows.append(dict(
            {k: r[k] for k in ("id", "type", "kind", "level", "gov_name", "osm_name", "code", "why", "services",
                               "gov_id", "osm_id")},
            order=int(r["order"]) if r["order"] else 0, homes=int(r["homes"]), meters=r["meters"],
            lat=number(r["lat"]), lon=number(r["lon"]), osm_lat=number(r["osm_lat"]), osm_lon=number(r["osm_lon"]),
            osm_code=o["code"] if o else "", osm_edited=day(o["updated"]) if o else "",
            gov_date=day(g["updated"]) if g else ""))
        for _, q in grid.near(g or o, 260):
            if q["id"] != r["osm_id"]:
                near[q["id"]] = [float(q["lon"]), float(q["lat"]), (q["code"] or q["name"])[:18]]
    order = list(findings.TYPES)
    p = summary["priority"]["100"]
    pct = lambda v: f"{v * 100:.0f}%"
    payload = dict(
        rows=rows, near=list(near.values()), types=findings.TYPES, kinds=data.KINDS,
        base=json.loads((data.PLACES / "basemap.json").read_text("utf-8")),
        marks=dict(osm=summary["landmark"]["离开放地图位置更近"], gov=summary["landmark"]["离官方位置更近"],
                   total=sum(summary["landmark"].values())),
        review=[[findings.TYPES[t], summary["type_total"][t], v["sampled"], v["stands"], v["fails"], v["unsure"]]
                for t in order if (v := summary["review"].get(t)) and t != "official"],
        prio="影响 = 400 米内组屋户数，乘这类问题耽误事的程度，再乘复核时站得住的比例。",
        prioRows=[["按影响从大到小", pct(p["by_impact"])], ["随机修（平均）", pct(p["random_mean"])],
                  ["最久没改的先修（开放地图里没有的排最前）", pct(p["oldest_first"])], ["按问题类别挨个修", pct(p["type_by_type"])]],
        prioNote=f"按影响排当然会在影响这把尺子上领先，这里看的是差多少。耽误事的程度是假设；"
                 f"如果当作所有问题一样重，前 100 条里有 {summary['top100_same_if_equal_harm']} 条不变。")
    payload["version"] = hashlib.sha256(json.dumps([r["id"] for r in rows]).encode()).hexdigest()[:10]
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = (data.ROOT / "pdq" / "page.html").read_text("utf-8").replace("__DATE__", DATE).replace("__DATA__", text)
    (data.ROOT / "docs").mkdir(exist_ok=True)
    (data.ROOT / "docs" / "index.html").write_text(html, "utf-8", newline="\n")
    (data.ROOT / "docs" / ".nojekyll").write_text("")
    return len(html)


if __name__ == "__main__":
    print(run())
