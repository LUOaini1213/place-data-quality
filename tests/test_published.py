"""发布出去的文件：数字和结果一致，网页自带全部数据，标注能对上快照。"""
import json
import re

from pdq import data, readme

load = lambda n: json.loads((data.ROOT / n).read_text("utf-8"))


def test_docs_match_results():
    v = readme.values()
    assert (data.ROOT / "README.md").read_text("utf-8") == readme.fill("README.md", v)
    assert (data.ROOT / "docs" / "product.md").read_text("utf-8") == readme.fill("product.md", v)


def test_label_ids_exist_in_snapshot():
    gov = {r["id"] for r in data.places("gov.csv")}
    osm = {r["id"] for r in data.places("osm.csv")}
    rows = data.read(data.LABELS / "hawker.csv")
    assert len(rows) == 129 and {r["gov_id"] for r in rows} <= gov
    assert not {i for r in rows for i in r["osm_ids"].split()} - osm


def test_list_adds_up():
    s, rows = load("results/summary.json"), data.read(data.RESULTS / "findings.csv")
    assert len(rows) == s["found"] == s["to_fix"] + s["official_side"] == len({r["id"] for r in rows})
    todo = [r for r in rows if r["order"]]
    impact = [float(r["impact"]) for r in todo]
    assert impact == sorted(impact, reverse=True)
    assert abs(sum(impact[:100]) / sum(impact) - s["priority"]["100"]["by_impact"]) < 1e-3
    assert s["review_not_found_any_more"] == 0


def test_all_postcode_claims_agree_with_hdb_blocks():
    """邮编不同的那几条，官方邮编里的楼号应该和地址楼号对得上（新加坡组屋邮编后三位是楼号）。"""
    gov = {r["id"]: r for r in data.places("gov.csv")}
    for r in data.read(data.RESULTS / "findings.csv"):
        if r["type"] == "postcode":
            g = gov[r["gov_id"]]
            assert int(re.search(r"\d+", g["house"])[0]) == int(g["postcode"][-3:])


def test_page_is_self_contained():
    html = (data.ROOT / "docs" / "index.html").read_text("utf-8")
    assert not re.search(r"<(script|link|img)[^>]+(src|href)=", html)
    payload = json.loads(re.search(r'<script id="data"[^>]*>(.*?)</script>', html, re.S)[1])
    assert len(payload["rows"]) == load("results/summary.json")["found"]
    assert "OpenStreetMap 贡献者" in html and "opendatacommons.org/licenses/odbl" in html


def test_every_planted_break_was_caught():
    m = load("results/mutation.json")
    assert m["planted"] == m["caught"] >= 12
