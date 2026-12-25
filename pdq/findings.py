"""把两边对不上的地方整理成一张问题清单，每条带证据和把握程度。"""
import collections
import json
import re

from . import data, match, text

TYPES = {
    "missing": "开放地图里没有",
    "label": "有入口但没标明是地铁出口",
    "code": "站号过期或没填",
    "closed": "可能已停用",
    "duplicate": "重复登记",
    "position": "位置对不上",
    "name": "名字对不上现名",
    "typo": "名字拼写",
    "postcode": "邮编不同",
    "official": "官方图层可能没更新",
}
FAR = 50.0        # 站牌位置差多少米算对不上
CLOSE = 20.0      # 官方两张表差多少米以内算互相印证
DOOR = 30.0       # 多少米内有普通入口点，就当作可能已登记
HUB = re.compile(r"\b(interchange|terminal|temporary|checkpoint)\b")


def is_hub(*names):
    """公交总站是一大片场地，一个站号有很多个车位，不能按一个点来比。"""
    return any(HUB.search(text.clean(n)) for n in names)


def other_table(g):
    """同一个站在官方站名表里的位置。"""
    if not g["lat2"]:
        return None
    return dict(x=float(g["lon2"]) * data.LON_M, y=float(g["lat2"]) * data.LAT_M)


def find_all(gov, osm, floors):
    rows = []

    def add(kind, g, o, level, why, **kw):
        base = g or o
        rows.append(dict(id=f"{kind}|{base['id']}" + (f"|{o['id']}" if g and o else ""), type=kind, kind=base["kind"],
                         gov_id=g["id"] if g else "", osm_id=o["id"] if o else "",
                         gov_name=(g["name"] or g["code"]) if g else "", osm_name=o["name"] if o else "",
                         code=(g or o)["code"], level=level, why=why,
                         meters=round(data.meters(g, o)) if g and o else "",
                         lat=base["lat"], lon=base["lon"], osm_lat=o["lat"] if o else "", osm_lon=o["lon"] if o else "",
                         osm_edited=o["updated"] if o else "", services=g["services"] if g else "", **kw))

    # 公交站：先按站号对
    bus = {g["code"]: g for g in gov if g["kind"] == "bus"}
    listed = {r["code"]: r for r in data.read(data.PLACES / "bus_only_in_name_table.csv")}
    by_code = collections.defaultdict(list)
    for o in osm:
        if o["kind"] == "bus":
            by_code[o["code"]].append(o)
    left = [g for c, g in bus.items() if c not in by_code]
    loose = [o for o in osm if o["kind"] == "bus" and o["code"] not in bus and o["code"] not in listed]
    near = match.pick([(match.rule_score(f), g["id"], o["id"]) for g, o, f in match.candidates(left, loose)
                       if f[0] <= FAR], 0.6)
    of = {o["id"]: o for o in osm}
    renumbered = {o for o, _ in near.values()}
    for g in left:
        if g["id"] in near:
            o = of[near[g["id"]][0]]
            add("code", g, o, "高", f"同一位置有这个站，但开放地图写的站号是「{o['code'] or '没填'}」，官方现在是 {g['code']}")
            renumbered |= {q["id"] for q in by_code[o["code"]] if o["code"]}
        elif not 1.2 < float(g["lat"]) < 1.46 or re.search(r"Johor|Larkin|JB ", g["name"]):
            continue    # 新山的站不在下载范围内
        elif is_hub(g["name"]):
            continue    # 总站在开放地图里常按场地登记，没下载那一类，不能说它缺
        else:
            add("missing", g, None, "中" if g["services"] else "低", "官方清单有这个站号，开放地图没有，附近也没有位置和名字都像的站")
    for code, g in bus.items():
        found = by_code.get(code, [])
        if not found:
            continue
        o = min(found, key=lambda q: data.meters(g, q))
        far, hub = data.meters(g, o), is_hub(g["name"], o["name"])
        if len(found) > 1 and not hub:
            names = {text.clean(q["name"]) for q in found}
            add("duplicate", g, max(found, key=lambda q: data.meters(g, q)), "高" if len(names) == 1 else "中",
                f"站号 {code} 在开放地图里登记了 {len(found)} 次")
        if far > FAR and not hub:
            second = other_table(g)
            if second and data.meters(g, second) > FAR and data.meters(o, second) <= CLOSE:
                add("official", g, o, "中", "官方站名表的位置和开放地图一致，反而是官方图层离得远")
            else:
                agree = second and data.meters(g, second) <= CLOSE
                newer = o["updated"] > g["updated"]
                add("position", g, o, "中" if agree and not newer else "低",    # 地标核对显示官方不见得更准，所以不给「高」
                    f"相差 {far:.0f} 米；官方两张表{'互相印证' if agree else '自己也不一致'}；"
                    f"开放地图这条{'比官方更新得晚，可能更准' if newer else '最后修改早于官方更新'}")
        if g["name"]:
            verdict, why = text.compare_names(g["name"], o["name"])
            if why.startswith("只差"):
                add("typo", g, o, "高", why)
            elif verdict != "same" and not hub:
                add("name", g, o, "高" if verdict == "different" else "待定", why)
    old_places = []
    for code, found in sorted(by_code.items()):    # 数字站号在前，N 开头的旧站号在后
        if not code or code in bus:
            continue
        o = found[0]
        if code in listed:
            add("official", None, o, "高", "开放地图和官方站名表都有这个站，官方图层没有")
        elif not renumbered & {q["id"] for q in found} and re.fullmatch(r"[N\d]\d{4}", code):
            if any(q["name"] and q["name"] == o["name"] and data.meters(q, o) <= CLOSE for q in old_places):
                continue    # 同一个站牌写过两个旧站号，只列一条
            old_places.append(o)
            add("closed", None, o, "中", "开放地图里的站号，官方图层和官方站名表都没有"
                + ("；备注写明因施工停用" if "closed" in o["note"].lower() else ""))

    # 出口和小贩中心：按规则打分配对
    rest = [g for g in gov if g["kind"] != "bus"]
    scored = [(match.rule_score(f), g["id"], o["id"]) for g, o, f in match.candidates(rest, osm)]
    doors = data.Grid(data.places("entrances.csv"))
    subway = data.Grid([o for o in osm if o["kind"] == "exit"])
    pairs = {}
    for k in ("exit", "hawker"):
        pairs.update(match.pick([s for s in scored if s[1].startswith(k + ":")], floors[k]))
    for g in rest:
        if g["status"] == "Under Construction":
            continue
        if g["id"] not in pairs:
            if g["kind"] == "exit":
                if re.match(r"(Dt|Cc|Te|Ew|Ns|Ne)\d", g["name"]):
                    add("official", g, None, "中", "官方图层用线路代号当站名，可能是还没开通的车站，不算开放地图漏了")
                    continue
                if any(re.fullmatch(re.escape(g["code"]) + r"\d", o["code"]) for _, o in subway.near(g, 100)):
                    continue    # 开放地图把这个出口拆成了 B1、B2 两个，不算缺
                door = doors.near(g, DOOR)
                if door:
                    add("label", g, None, "中", f"{door[0][0]:.0f} 米内有一个普通入口点（{door[0][1]['id']}），没写明是地铁出口")
                    continue
            add("missing", g, None, "中", "官方清单有，开放地图附近没有对得上的")
            continue
        o = of[pairs[g["id"]][0]]
        if g["kind"] == "exit":
            if not o["code"]:
                add("code", g, o, "中", f"位置对得上，开放地图没填出口号，官方是 {g['code']}")
            elif data.meters(g, o) > FAR:
                add("position", g, o, "中", f"站名和出口号对得上，位置相差 {data.meters(g, o):.0f} 米")
        elif o["postcode"] and o["postcode"] != g["postcode"]:
            add("postcode", g, o, "中", f"官方邮编 {g['postcode']}，开放地图 {o['postcode']}")
    food = [o for o in osm if o["kind"] == "hawker" and o["category"] in match.FOOD and o["name"]]
    grid, seen = data.Grid(food), set()
    matched = {of[pairs[g["id"]][0]]["id"]: g for g in rest if g["kind"] == "hawker" and g["id"] in pairs}
    for o in food:
        for d, q in grid.near(o, 100):
            pair = tuple(sorted((o["id"], q["id"])))
            if q["id"] != o["id"] and pair not in seen and text.clean(o["name"]) == text.clean(q["name"]) \
                    and o["category"] == q["category"] and (o["id"] in matched or q["id"] in matched):
                seen.add(pair)
                g = matched.get(o["id"]) or matched[q["id"]]
                add("duplicate", g, q if o["id"] in matched else o, "高", f"同名同类的两条，相距 {d:.0f} 米")
    rows.sort(key=lambda r: r["id"])
    return rows, pairs


def landmark_check(rows, gov, osm):
    """站名里带「几号楼」或「几号出口」的站，看那栋楼、那个出口离哪边标的位置更近。

    这是不依赖两边坐标的第三个证据。相差不到 20 米算分不出。
    """
    homes, exits = data.Grid(data.places("homes.csv")), {}
    gid, oid = {g["id"]: g for g in gov}, {o["id"]: o for o in osm}
    for g in gov:
        if g["kind"] == "exit":
            exits.setdefault((text.clean(g["name"]), g["code"]), g)
    count = collections.Counter()
    for r in rows:
        r["landmark"] = ""
        if r["type"] != "position" or r["kind"] != "bus":
            continue
        g, o, mark = gid[r["gov_id"]], oid[r["osm_id"]], None
        name = text.clean(g["name"])
        block = re.search(r"\bblock (\d+[a-z]?)\b", name)
        door = re.search(r"(?:opposite |before |after )?(.+) station exit (\w+)", name)
        if block:
            mark = next((h for _, h in homes.near(g, 600) if h["block"].lower() == block[1]), None)
        elif door:
            mark = exits.get((door[1], door[2].upper()))
        if mark:
            a, b = data.meters(g, mark), data.meters(o, mark)
            r["landmark"] = "离官方位置更近" if b - a > 20 else "离开放地图位置更近" if a - b > 20 else "分不出"
            count[r["landmark"]] += 1
            r["why"] += f"；站名里的地标离官方位置 {a:.0f} 米、离开放地图位置 {b:.0f} 米"
            if a - b > 20:
                r["level"] = "低"
    return dict(count)


def run():
    gov, osm = data.places("gov.csv"), data.places("osm.csv")
    floors = json.loads((data.RESULTS / "matching.json").read_text("utf-8"))["floors"]["规则打分"]
    return find_all(gov, osm, floors)


if __name__ == "__main__":
    rows, pairs = run()
    print(len(rows), len(pairs))
    c = collections.Counter((r["type"], r["kind"], r["level"]) for r in rows)
    for k in sorted(c):
        print(k, c[k])
    for r in rows:
        if r["type"] not in ("position", "name", "typo"):
            print(r["type"], r["level"], r["gov_id"], r["gov_name"], "|", r["osm_id"], r["osm_name"], "|", r["why"], r["meters"])
