"""把问题清单、复核结果、先后顺序汇总成 results/findings.csv 和 results/summary.json。"""
import collections
import csv
import json
import random

from . import data, findings, llm, priority

COLUMNS = ["order", "id", "type", "kind", "level", "impact", "homes", "gov_name", "osm_name", "code", "meters", "why",
           "landmark", "services", "osm_edited", "gov_id", "osm_id", "lat", "lon", "osm_lat", "osm_lon"]


def review_rates(rows):
    kind = {r["id"]: r["type"] for r in rows}
    c = collections.defaultdict(collections.Counter)
    gone = 0
    for r in data.read(data.LABELS / "review.csv"):
        if r["finding_id"] not in kind:
            gone += 1
            continue
        c[kind[r["finding_id"]]][r["verdict"]] += 1
    out = {t: dict(sampled=sum(v.values()), stands=v["yes"], fails=v["no"], unsure=v["unsure"],
                   rate=round(v["yes"] / sum(v.values()), 4)) for t, v in c.items()}
    return out, gone


def interval(k, n, z=1.96):
    """威尔逊区间：抽样少的时候，比例可能落在多大范围。"""
    if not n:
        return [0.0, 1.0]
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(mid - half, 4), round(mid + half, 4)]


def run():
    gov, osm = data.places("gov.csv"), data.places("osm.csv")
    floors = json.loads((data.RESULTS / "matching.json").read_text("utf-8"))["floors"]["规则打分"]
    rows, pairs = findings.find_all(gov, osm, floors)
    marks = findings.landmark_check(rows, gov, osm)
    rates, gone = review_rates(rows)
    for v in rates.values():
        v["range"] = interval(v["stands"], v["sampled"])
    holds = {t: v["rate"] for t, v in rates.items()}
    gov_side, osm_side = marks.get("离官方位置更近", 0), marks.get("离开放地图位置更近", 0)
    holds["position"] = round(gov_side / max(gov_side + osm_side + marks.get("分不出", 0), 1), 4)
    priority.homes_near(rows)
    order = [dict(r) for r in priority.rank(rows, holds)]
    compared = priority.compare(order)
    flat = priority.rank([dict(r) for r in rows], holds, {t: 1.0 for t in priority.HARM})
    rnd, moved = random.Random(1), []
    for _ in range(200):    # 每个「耽误事程度」随机乘 0.5 到 2，看前 100 名换掉多少
        harm = {t: v * 2 ** rnd.uniform(-1, 1) for t, v in priority.HARM.items()}
        moved.append(priority.overlap(order, priority.rank([dict(r) for r in rows], holds, harm)))
    moved.sort()
    for i, r in enumerate(order, 1):
        r["order"] = i
    side = [dict(r, order="", impact=0) for r in rows if r["type"] == "official"]
    with open(data.RESULTS / "findings.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(order + side)

    exits = collections.defaultdict(list)
    for g in gov:
        if g["kind"] == "exit":
            exits[g["name"]].append(g["id"])
    absent = {r["gov_id"] for r in rows if r["type"] in ("missing", "label") and r["kind"] == "exit"}
    door = {r["gov_id"] for r in rows if r["type"] == "label"}
    empty = sorted(s for s, v in exits.items() if all(i in absent for i in v))
    codes = {g["code"] for g in gov if g["kind"] == "bus"}
    shared = len(codes & {o["code"] for o in osm if o["kind"] == "bus"})
    top = collections.Counter(r["type"] for r in order[:100])
    out = dict(
        places={k: dict(official=sum(g["kind"] == k for g in gov), osm=sum(o["kind"] == k for o in osm)) for k in data.KINDS},
        bus_codes_shared=shared, bus_code_share=round(shared / len(codes), 4),
        found=len(rows), to_fix=len(order), official_side=len(side), by_type=priority.count(rows),
        type_total=dict(collections.Counter(r["type"] for r in rows)),
        review=rates, review_total={k: sum(v[k] for t, v in rates.items() if t != "official") for k in ("sampled", "stands", "fails", "unsure")},
        review_not_found_any_more=gone, landmark=marks, holds_used=holds,
        stations=dict(total=len(exits), no_exit_matched=len(empty),
                      some_have_plain_door=sum(any(i in door for i in exits[s]) for s in empty), names=empty),
        priority=compared, top100_types=dict(top),
        top100_same_if_equal_harm=priority.overlap(order, flat),
        top100_same_if_harm_varies=dict(median=moved[100], low=moved[5], high=moved[194]),
        homes=json.loads((data.PLACES / "homes_info.json").read_text("utf-8")))
    (data.RESULTS / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    return out


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=1))
