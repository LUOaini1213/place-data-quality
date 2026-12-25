"""用手工造的小例子检查核心判断，答案都是手算的。"""
import math

import pytest

from pdq import data, findings, llm, match, priority, report, text

LAT0, LON0 = 1.35, 103.85


def place(id, kind="bus", north=0.0, east=0.0, **kw):
    """以一个原点为准，往北、往东多少米。"""
    r = dict(id=id, kind=kind, name="", code="", house="", street="", postcode="", status="", services="1",
             lat2="", lon2="", updated="20260826", alt="", category="", network="", closed="0", note="",
             station_group="", lat=str(LAT0 + north / data.LAT_M), lon=str(LON0 + east / data.LON_M))
    r.update(kw)
    r["x"], r["y"] = float(r["lon"]) * data.LON_M, float(r["lat"]) * data.LAT_M
    return r


def feature(g, o):
    return match.describe(g, o, data.meters(g, o), 0)


# 文字
def test_short_forms_expand():
    assert text.clean("Opp Bt Batok Stn") == "opposite bukit batok station"
    assert text.clean("Blk 105 Mkt/FC") == "block 105 market food centre"
    assert text.compare_names("Aft PIE", "After Pan Island Expressway")[0] == "same"


@pytest.mark.parametrize("a,b,want,why", [
    ("Aft Kranji Cres", "After Kranji Cresent", "same", "拼写"),
    ("Bef Senoko Ave", "After Senoko Avenue", "different", "方位词"),
    ("Blk 476", "Blk 479", "different", "号码"),
    ("Seatrium Benoi Yard", "Keppel Shipyard", "different", "差得远"),
    ("Opp SIM Campus", "Opposite SIM Headquarters", "unsure", "拿不准"),
    ("", "Blk 1", "unsure", "没有名字"),
])
def test_compare_names(a, b, want, why):
    got, reason = text.compare_names(a, b)
    assert got == want and why in reason


def test_typo_never_covers_numbers_or_directions():
    assert not text.one_typo("Block 12345", "Block 12346")
    assert not text.one_typo("Before Senoko Road", "Beforo Senoko Road")


def test_exit_name_and_house():
    assert text.exit_name("Admiralty (NSL) Exit B") == "Admiralty"
    assert text.house("Blk 469A") == "469a"


# 距离和分组
def test_distance_is_in_meters():
    a, b = place("a"), place("b", north=30, east=40)
    assert data.meters(a, b) == pytest.approx(50, abs=0.01)
    assert data.LON_M == pytest.approx(111320 * math.cos(math.radians(1.35)))


def test_grid_finds_everything_across_cells():
    pts = [place(str(i), east=i * 37, north=i * 11) for i in range(-12, 13)]
    me = place("me", east=5)
    want = sorted(p["id"] for p in pts if data.meters(me, p) <= 230)
    assert sorted(q["id"] for _, q in data.Grid(pts).near(me, 230)) == want


def test_neighbours_share_a_group():
    for cell in range(5650, 5662):    # 同一个 2 公里方格里的点必须同组；不同方格不能全在一组
        assert len({data.in_exam(dict(x=cell * 2000 + dx, y=70000 + dx)) for dx in range(5, 2000, 111)}) == 1
    assert len({data.in_exam(dict(x=c * 2000 + 9, y=70009)) for c in range(5650, 5662)}) == 2


# 配对和打分
def test_wrong_exit_letter_loses():
    g = place("g", "exit", name="Bugis", code="A")
    right, wrong = place("r", "exit", east=30, name="Bugis", code="A"), place("w", "exit", east=5, name="Bugis", code="B")
    assert match.rule_score(feature(g, right)) > match.rule_score(feature(g, wrong)) + 0.5


def test_opposite_stop_loses_even_when_nearer():
    g = place("g", name="Opp Blk 5")
    right, wrong = place("r", east=40, name="Opposite Blk 5"), place("w", east=15, name="Blk 5")
    assert match.rule_score(feature(g, right)) > match.rule_score(feature(g, wrong)) + 0.25


def test_postcode_and_market_tag_help():
    g = place("g", "hawker", name="Empress Market", house="7", postcode="260007")
    a = place("a", "hawker", name="Empress Market", house="7", postcode="260007", category="marketplace")
    b = place("b", "hawker", name="Empress Market", category="building")
    assert match.rule_score(feature(g, a)) - match.rule_score(feature(g, b)) == pytest.approx(0.7)


def test_each_osm_place_used_once():
    got = match.pick([(0.9, "g1", "o1"), (0.8, "g2", "o1"), (0.7, "g2", "o2"), (0.1, "g3", "o3")], 0.5)
    assert got == {"g1": ("o1", 0.9), "g2": ("o2", 0.7)}


def test_score_counts():
    gov = [place(i) for i in "abcd"]
    right = {"a": {"1"}, "b": {"2"}, "c": {"3"}, "d": set()}
    picked = {"a": ("1", 1.0), "b": ("9", 1.0), "d": ("8", 1.0)}
    s = match.score(picked, gov, right, {"1": True, "9": True, "8": False})
    assert (s["right"], s["wrong"], s["should_match"], s["cannot_judge"]) == (1, 1, 3, 1)
    assert s["precision"] == 0.5 and s["recall"] == pytest.approx(0.3333)


def test_answers_come_from_hidden_codes():
    gov = [place("bus:1", code="11111"), place("exit:1", "exit", name="Bugis", code="A")]
    osm = [place("o1", code="11111"), place("o2", code=""), place("o3", "exit", code="A", station_group="Bugis"),
           place("o4", "exit", code="A"), place("o5", "exit", code="A", station_group="Bugis", north=900)]
    right, usable = match.truth(gov, osm, [])
    assert right == {"bus:1": {"o1"}, "exit:1": {"o3"}}
    assert [usable[f"o{i}"] for i in range(1, 6)] == [True, False, True, False, True]


# 找问题
@pytest.fixture
def quiet(monkeypatch):
    """不读仓里的小表，换成空的或给定的。"""
    tables = dict(names=[], doors=[])
    monkeypatch.setattr(findings.data, "read", lambda p: tables["names"])
    monkeypatch.setattr(findings.data, "places", lambda n: tables["doors"])
    return tables


def find(gov, osm):
    rows, _ = findings.find_all(gov, osm, dict(exit=0.5, hawker=0.5))
    return {(r["type"], r["level"]) for r in rows}


def at(north):
    return dict(lat2=str(LAT0 + north / data.LAT_M), lon2=str(LON0))


def test_position_needs_fifty_meters(quiet):
    g = place("g", code="11111", name="Blk 1", **at(0))
    assert find([g], [place("o", code="11111", name="Blk 1", north=45, updated="20250101")]) == set()
    assert find([g], [place("o", code="11111", name="Blk 1", north=60, updated="20250101")]) == {("position", "中")}
    assert find([g], [place("o", code="11111", name="Blk 1", north=60, updated="20261201")]) == {("position", "低")}


def test_official_layer_is_blamed_when_other_table_agrees_with_map(quiet):
    g = place("g", code="11111", name="Blk 1", **at(150))
    assert find([g], [place("o", code="11111", name="Blk 1", north=148)]) == {("official", "中")}


def test_interchange_is_not_one_point(quiet):
    g = place("g", code="11111", name="Bedok Int")
    osm = [place("o1", code="11111", name="Bedok Interchange", north=90),
           place("o2", code="11111", name="Bedok Interchange", north=120)]
    assert find([g], osm) == set()


def test_duplicate_stop(quiet):
    g = place("g", code="11111", name="Blk 1")
    assert find([g], [place("o1", code="11111", name="Blk 1"), place("o2", code="11111", name="Blk 1", north=20)]) \
        == {("duplicate", "高")}


def test_renumbered_is_not_reported_as_missing_or_closed(quiet):
    g = place("g", code="74951", name="Blk 962A")
    assert find([g], [place("o", code="74931", name="Blk 962A", north=9)]) == {("code", "高")}


def test_missing_and_closed(quiet):
    g = place("g", code="11111", name="Blk 1")
    assert find([g], [place("o", code="22222", name="Blk 900", north=1500)]) == {("missing", "中"), ("closed", "中")}
    quiet["names"] = [dict(code="22222")]
    assert find([g], [place("o", code="22222", name="Blk 900", north=1500)]) == {("missing", "中"), ("official", "高")}


def test_far_edges_and_three_way_disagreement(quiet):
    g = place("g", code="11111", name="Blk 1", **at(0))
    assert find([g], [place("o", code="11111", name="Blk 1", north=52, updated="20250101")]) == {("position", "中")}
    g = place("g", code="11111", name="Blk 1", **at(150))    # 三个位置各说各的，不能怪官方图层
    assert find([g], [place("o", code="11111", name="Blk 1", north=-150)]) == {("position", "低")}


def test_exit_far_away_or_without_letter(quiet):
    g = place("exit:g", "exit", name="Bugis", code="A")
    assert find([g], [place("o", "exit", name="Bugis", code="A", north=70)]) == {("position", "中")}
    assert find([g], [place("o", "exit", name="Bugis", north=5)]) == {("code", "中")}


def test_duplicate_food_place_must_touch_a_hawker_centre(quiet):
    twins = [place(i, "hawker", name="Empress Market", category="marketplace", north=n) for i, n in (("o1", 0), ("o2", 30))]
    assert find([place("hawker:g", "hawker", name="Empress Market")], twins) == {("duplicate", "高")}
    assert find([], twins) == set()


def test_similarity_line_takes_the_lowest_of_equal_choices(monkeypatch, tmp_path):
    rows = [dict(code=str(i), official=a, mapped=b, group=g, answer=w) for i, (a, b, g, w) in enumerate(
        [("Blk 1", "Blk 1", "开发", "一回事"), ("Blk 1", "Zoo", "开发", "要改"), ("Blk 1", "Blk 1", "考试", "一回事")])]
    monkeypatch.setattr(llm.data, "read", lambda p: rows)
    monkeypatch.setattr(llm.data, "RESULTS", tmp_path)
    monkeypatch.setattr(llm, "saved", dict)
    assert llm.score()["similarity_line"] == 0.5


def test_old_number_at_same_pole_listed_once(quiet):
    osm = [place("o1", code="67581", name="Blk 319A"), place("o2", code="N6709", name="Blk 319A", north=3),
           place("o3", code="N6710", name="Blk 319A", north=60)]
    rows, _ = findings.find_all([], osm, dict(exit=0.5, hawker=0.5))
    assert [r["code"] for r in rows] == ["67581", "N6710"]


def test_interchange_is_never_called_missing(quiet):
    assert find([place("g", code="22009", name="Boon Lay Int")], []) == set()
    assert find([place("g", code="22009", name="Boon Lay Pl")], []) == {("missing", "中")}


def test_exit_with_plain_door_split_or_future_station(quiet):
    g = place("g", "exit", name="Boon Lay", code="A")
    assert find([g], []) == {("missing", "中")}
    quiet["doors"] = [place("d", north=25)]
    assert find([g], []) == {("label", "中")}
    quiet["doors"] = [place("d", north=40)]
    assert find([g], []) == {("missing", "中")}
    assert find([place("g", "exit", name="Boon Lay", code="B")],
                [place("o", "exit", name="Elsewhere", code="B1", north=60)]) == set()
    assert find([place("g", "exit", name="Dt36", code="1")], []) == {("official", "中")}


def test_hawker_under_construction_and_postcode(quiet):
    g = place("hawker:g", "hawker", name="Empress Market", postcode="260007", status="Existing")
    o = place("o", "hawker", name="Empress Market", postcode="280007", category="marketplace")
    assert find([g], [o]) == {("postcode", "中")}
    assert find([g], []) == {("missing", "中")}
    assert find([dict(g, status="Under Construction")], []) == set()


def test_landmark_is_a_third_witness(monkeypatch):
    block = place("h", north=100, block="541", homes="100")
    monkeypatch.setattr(findings.data, "places", lambda n: [block])
    g, near, far = place("g", code="1", name="Blk 541"), place("o", north=95), place("o", north=-80)
    row = dict(type="position", kind="bus", gov_id="g", osm_id="o", why="", level="中")
    assert findings.landmark_check([r := dict(row)], [g], [near]) == {"离开放地图位置更近": 1} and r["level"] == "低"
    assert findings.landmark_check([r := dict(row)], [g], [far]) == {"离官方位置更近": 1} and r["level"] == "中"


# 先后顺序
def test_homes_within_walking_distance(monkeypatch):
    monkeypatch.setattr(priority.data, "places",
                        lambda n: [place("a", north=390, homes="100"), place("b", north=410, homes="999")])
    rows = [dict(lat=LAT0, lon=LON0)]
    priority.homes_near(rows)
    assert rows[0]["homes"] == 100


def test_rank_and_share():
    rows = [dict(id=str(i), type=t, homes=h, osm_edited="") for i, (t, h) in
            enumerate([("typo", 1000), ("missing", 300), ("name", 1000), ("official", 9999)])]
    order = priority.rank(rows, dict(name=0.5))
    assert [r["type"] for r in order] == ["missing", "name", "typo"]
    assert [r["impact"] for r in order] == [300, 250, 100]
    assert priority.compare(order * 20, (6,))["6"]["random_mean"] == 0.1
    assert priority.share(order, 1) == pytest.approx(300 / 650, abs=1e-4)


def test_llm_tally_and_interval():
    rows = [dict(answer=a, same=s) for a, s in
            [("要改", True), ("要改", True), ("要改", False), ("一回事", True), ("一回事", False)]]
    t = llm.tally(rows, lambda r: r["same"])
    assert (t["missed"], t["false_alarm"], t["right"], t["still_to_review"]) == (2, 1, 2, 2)
    assert report.interval(11, 20) == [pytest.approx(0.342, abs=1e-3), pytest.approx(0.742, abs=1e-3)]
