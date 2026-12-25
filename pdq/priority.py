"""把问题换算成影响，排出先修哪个。

影响 = 400 米内的组屋户数 × 这类问题耽误事的程度 × 复核时这类问题站得住的比例。
户数是公开数据；耽误事的程度是假设，所以另外算一遍「所有问题一样重」看顺序变多少。
"""
import collections
import random

from . import data

WALK = 400.0
HARM = {"missing": 1.0, "label": 0.7, "code": 0.8, "closed": 0.8, "position": 0.6, "name": 0.5, "duplicate": 0.3,
        "postcode": 0.3, "typo": 0.1, "official": 0.0}    # 假设；official 不是开放地图的错，不排进修改清单


def homes_near(rows):
    grid = data.Grid(data.places("homes.csv"))
    for r in rows:
        p = dict(x=float(r["lon"]) * data.LON_M, y=float(r["lat"]) * data.LAT_M)
        r["homes"] = sum(int(h["homes"]) for _, h in grid.near(p, WALK))


def rank(rows, holds, harm=HARM):
    for r in rows:
        r["impact"] = round(r["homes"] * harm[r["type"]] * holds.get(r["type"], 1.0), 1)
    todo = [r for r in rows if r["type"] != "official"]
    return sorted(todo, key=lambda r: (-r["impact"], r["id"]))


def share(order, n):
    total = sum(r["impact"] for r in order)
    return round(sum(r["impact"] for r in order[:n]) / total, 4)


def compare(order, sizes=(50, 100, 200)):
    """和三种不看影响的顺序比：随机、最久没改的先修、按问题类别挨个修。

    随机修平均覆盖多少就是 n / 总条数，直接算；抽 500 次只用来看上下范围。开放地图里没有的地点没有修改日期，排最前。
    """
    rnd = random.Random(0)
    old = sorted(order, key=lambda r: (r["osm_edited"] or "0", r["id"]))
    seq = list(HARM)
    kinds = sorted(order, key=lambda r: (seq.index(r["type"]), r["id"]))
    out = {}
    for n in sizes:
        draws = sorted(share(rnd.sample(order, len(order)), n) for _ in range(500))
        out[str(n)] = dict(by_impact=share(order, n), random_mean=round(n / len(order), 4),
                           random_low=draws[12], random_high=draws[487],
                           oldest_first=share(old, n), type_by_type=share(kinds, n))
    return out


def overlap(a, b, n=100):
    return len({r["id"] for r in a[:n]} & {r["id"] for r in b[:n]})


def count(rows):
    c = collections.Counter((r["type"], r["kind"]) for r in rows)
    return {t: {k: c[t, k] for k in data.KINDS if c[t, k]} for t in dict.fromkeys(r["type"] for r in rows)}
