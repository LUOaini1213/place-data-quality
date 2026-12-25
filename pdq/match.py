"""判断两边哪条记录说的是同一个地方，并用标准答案给四种做法打分。

考试时，公交站的五位站号对所有做法都藏起来，只用来判对错；地铁出口所属的车站（来自 OSM 的车站分组）也藏起来。
"""
import collections
import json

import numpy as np

from . import data, text

RADIUS = {"bus": 400.0, "exit": 400.0, "hawker": 300.0}
FOOD = {"food_court", "marketplace", "hawker_centre"}
FEATURES = ["距离", "距离排第几", "名字相似度", "OSM 没有名字", "门牌一样", "邮编一样", "出口号一样", "出口号不同",
            "方位词冲突", "号码冲突", "是餐饮或市场", "是地铁出口", "是小贩中心"]


def name_score(g, o):
    if g["kind"] == "exit":
        return text.similarity(g["name"], text.exit_name(o["name"]))
    if g["kind"] == "hawker":
        return text.best_similarity(g["name"], o["name"], o["alt"])
    return text.similarity(g["name"], o["name"])


def describe(g, o, d, rank):
    gt, ot = set(text.tokens(g["name"])), set(text.tokens(o["name"]))
    gd, od = gt & text.DIRECTION, ot & text.DIRECTION
    gn, on = ({t for t in s if any(c.isdigit() for c in t)} for s in (gt, ot))
    is_exit, is_food = g["kind"] == "exit", g["kind"] == "hawker"
    if is_exit or is_food:
        gd = od = gn = on = set()
    return [d, rank, name_score(g, o), float(not o["name"]),
            float(is_food and bool(g["house"]) and text.house(g["house"]) == text.house(o["house"])),
            float(is_food and bool(g["postcode"]) and g["postcode"] == o["postcode"]),
            float(is_exit and bool(o["code"]) and g["code"] == o["code"]),
            float(is_exit and bool(o["code"]) and g["code"] != o["code"]),
            float(gd != od and g["kind"] == "bus" and bool(ot)), float(bool(gn and on) and not gn & on),
            float(o["category"] in FOOD), float(is_exit), float(is_food)]


def candidates(gov, osm):
    grids = {k: data.Grid([o for o in osm if o["kind"] == k]) for k in data.KINDS}
    pairs = []
    for g in gov:
        for rank, (d, o) in enumerate(grids[g["kind"]].near(g, RADIUS[g["kind"]])[:25]):
            pairs.append((g, o, describe(g, o, d, rank)))
    return pairs


def rule_score(f):
    """写死的打分：距离占一半，名字占一半，再按门牌、邮编、编号加减分。"""
    d, rank, sim, unnamed, house, post, code, conflict, way, number, food, is_exit, is_food = f
    s = 0.5 * max(0.0, 1 - d / 200) + 0.5 * (0.5 if unnamed else sim)
    s += 0.15 * house + 0.25 * post + 0.3 * code - 0.5 * conflict - 0.25 * way - 0.35 * number
    return s + 0.15 * food * is_food - 0.15 * (1 - food) * is_food


def pick(scored, floor=float("-inf")):
    """分数从高到低，一条官方记录最多配一条 OSM，一条 OSM 也只用一次。返回 官方编号: (OSM 编号, 分数)。"""
    out, used = {}, set()
    for s, g, o in sorted(scored, key=lambda t: (-t[0], t[1], t[2])):
        if s < floor:
            break
        if g not in out and o not in used:
            out[g] = (o, s)
            used.add(o)
    return out


def name_only(gov, osm):
    """只看名字：全岛范围内找名字最像的，不看距离。"""
    by_word = collections.defaultdict(set)
    words = {}
    for i, o in enumerate(osm):
        n = text.exit_name(o["name"]) if o["kind"] == "exit" else o["name"]
        words[i] = set(text.tokens(n)) | ({"#" + o["code"]} if o["kind"] == "exit" and o["code"] else set())
        for w in words[i]:
            by_word[o["kind"], w].add(i)
    scored = []
    for g in gov:
        w = set(text.tokens(g["name"])) | ({"#" + g["code"]} if g["kind"] == "exit" else set())
        hits = collections.Counter(i for t in w if len(by_word[g["kind"], t]) < 1500 for i in by_word[g["kind"], t])
        top = sorted(hits, key=lambda i: (-hits[i] / len(w | words[i]), osm[i]["id"]))[:5]
        for i in top:
            scored.append((hits[i] / len(w | words[i]), g["id"], osm[i]["id"]))
    return scored


def truth(gov, osm, labels):
    """返回两样：每条官方记录的正确答案集合；每条 OSM 能不能用来判对错。"""
    right, usable = {g["id"]: set() for g in gov}, {}
    codes, exits = {}, collections.defaultdict(list)
    for g in gov:
        if g["kind"] == "bus":
            codes[g["code"]] = g["id"]
        elif g["kind"] == "exit":
            exits[text.clean(g["name"]), g["code"]].append(g)
    for r in labels:
        right[r["gov_id"]] = set(r["osm_ids"].split())
    for o in osm:
        if o["kind"] == "bus":
            usable[o["id"]] = o["code"] in codes
            if o["code"] in codes:
                right[codes[o["code"]]].add(o["id"])
        elif o["kind"] == "exit":
            station = text.clean(text.exit_name(o["station_group"]))
            known = station in {k[0] for k in exits} if station else False
            usable[o["id"]] = bool(known and o["code"])
            for g in exits.get((station, o["code"]), ()) if usable[o["id"]] else ():
                if data.meters(g, o) <= 400:
                    right[g["id"]].add(o["id"])
        else:
            usable[o["id"]] = True
    return right, usable


def score(picked, gov, right, usable, floor=float("-inf")):
    """准确率：配上的里面对了几成。召回率：该配上的里面配对了几成。没法判对错的那几对不计入。"""
    tp = fp = unsure = need = 0
    for g in gov:
        need += bool(right[g["id"]])
        o, s = picked.get(g["id"], (None, 0))
        if o is None or s < floor:
            continue
        if not usable[o]:
            unsure += 1
        elif o in right[g["id"]]:
            tp += 1
        else:
            fp += 1
    p, r = tp / max(tp + fp, 1), tp / max(need, 1)
    return dict(precision=round(p, 4), recall=round(r, 4), f1=round(2 * p * r / max(p + r, 1e-9), 4),
                right=tp, wrong=fp, should_match=need, cannot_judge=unsure, places=len(gov))


def by_kind(scored, gov, right, usable, floors):
    return {k: score(pick([s for s in scored if s[1].startswith(k + ":")], floors[k]),
                     [g for g in gov if g["kind"] == k], right, usable) for k in data.KINDS}


def tune(scored, gov, right, usable, grid):
    """每类地点各选一个门槛，只看开发组。"""
    floors = {}
    for k in data.KINDS:
        picked = pick([s for s in scored if s[1].startswith(k + ":")])    # 先配完，再看各个门槛留下哪些
        sub = [g for g in gov if g["kind"] == k]
        floors[k] = max(grid, key=lambda t: (score(picked, sub, right, usable, t)["f1"], -abs(t)))
    return floors


def new_model():
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced"))


def new_trees():
    from sklearn.ensemble import GradientBoostingClassifier
    return GradientBoostingClassifier(n_estimators=120, max_depth=3, random_state=0)


def run():
    gov, osm = data.places("gov.csv"), data.places("osm.csv")
    right, usable = truth(gov, osm, data.read(data.LABELS / "hawker.csv"))
    pairs = candidates(gov, osm)
    dev, exam = [g for g in gov if not data.in_exam(g)], [g for g in gov if data.in_exam(g)]
    dev_ids = {g["id"] for g in dev}
    part = {True: [p for p in pairs if p[0]["id"] in dev_ids], False: [p for p in pairs if p[0]["id"] not in dev_ids]}

    def scored(which, fn):
        return [(fn(f), g["id"], o["id"]) for g, o, f in part[which]]

    methods, floors = {}, {}
    steps = [-float(m) for m in range(5, 401, 5)]
    d = lambda f: -f[0]
    methods["只看距离"] = (scored(True, d), scored(False, d), steps)
    methods["只看名字"] = (name_only(dev, osm), name_only(exam, osm), [i / 20 for i in range(4, 21)])
    methods["规则打分"] = (scored(True, rule_score), scored(False, rule_score), [i / 40 for i in range(0, 48)])

    fit = [(f, float(o["id"] in right[g["id"]]), int(g["x"] // 2000)) for g, o, f in part[True]
           if usable[o["id"]]]
    x, y, grp = np.array([a[0] for a in fit]), np.array([a[1] for a in fit]), np.array([a[2] for a in fit])
    trials = {}
    for name, make in (("逻辑回归", new_model), ("小型决策树组", new_trees)):
        xa = np.array([f for _, _, f in part[True]])
        ga = np.array([int(g["x"] // 2000) for g, _, _ in part[True]])
        held = np.zeros(len(xa))
        for k in range(4):    # 开发组内部再分四份，轮流留一份来选模型
            m = make().fit(x[grp % 4 != k], y[grp % 4 != k])
            held[ga % 4 == k] = m.predict_proba(xa[ga % 4 == k])[:, 1]
        s = [(float(v), g["id"], o["id"]) for v, (g, o, _) in zip(held, part[True])]
        fl = tune(s, dev, right, usable, [i / 40 for i in range(1, 40)])
        res = by_kind(s, dev, right, usable, fl)
        trials[name] = (sum(r["f1"] for r in res.values()) / 3, make, s, fl)
    best = max(trials, key=lambda n: trials[n][0])
    model = trials[best][1]().fit(x, y)
    prob = model.predict_proba(np.array([f for _, _, f in part[False]]))[:, 1]
    methods["训练的小模型"] = (trials[best][2], [(float(v), g["id"], o["id"]) for v, (g, o, _) in
                                          zip(prob, part[False])], [i / 40 for i in range(1, 40)])

    out = dict(split=dict(dev=len(dev), exam=len(exam)), model_choice={n: round(t[0], 4) for n, t in trials.items()},
               model_used=best, train_pairs=len(y), train_positive=int(y.sum()), floors={}, dev={}, exam={})
    for name, (s_dev, s_exam, grid) in methods.items():
        fl = trials[best][3] if name == "训练的小模型" else tune(s_dev, dev, right, usable, grid)
        out["floors"][name] = fl
        out["dev"][name] = by_kind(s_dev, dev, right, usable, fl)
        out["exam"][name] = by_kind(s_exam, exam, right, usable, fl)
    # 出口号本身是标准答案的一部分，规则又看得见它。所以另外报一遍：把出口号也藏起来，还剩多准。
    blind = lambda f: rule_score([*f[:6], 0.0, 0.0, *f[8:]])
    fl = tune(scored(True, blind), dev, right, usable, [i / 40 for i in range(0, 48)])
    out["exit_letter_hidden"] = dict(floor=fl["exit"], exam=by_kind(scored(False, blind), exam, right, usable, fl)["exit"])
    out["answer_quality"] = dict(
        osm_exits=sum(o["kind"] == "exit" for o in osm),
        osm_exits_judgeable=sum(usable[o["id"]] for o in osm if o["kind"] == "exit"))
    data.RESULTS.mkdir(exist_ok=True)
    (data.RESULTS / "matching.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    return out


if __name__ == "__main__":
    r = run()
    for part in ("dev", "exam"):
        for m, v in r[part].items():
            print(part, m, {k: (q["precision"], q["recall"], q["right"], q["wrong"], q["should_match"],
                                q["cannot_judge"]) for k, q in v.items()})
    print(r["floors"], r["model_choice"], r["answer_quality"])
