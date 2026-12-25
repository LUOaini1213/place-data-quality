"""AI 助手对抽样问题的复核结论。抽样用固定种子，每类最多 20 条，名单在 data/labels/review_sample.json。

yes 站得住，no 站不住，unsure 凭手上的资料判不了。复核规则见 docs/labeling.md。
没列在 NO 和 UNSURE 里的都是 yes。
"""
import csv
import json
import pathlib

L = pathlib.Path(__file__).resolve().parent.parent / "data" / "labels"
NO = {
    "missing|bus:67401": "4 米外就有这个站，只是站号误填成对面站的 67409；该归到站号错",
    "label|exit:Choa_Chu_Kang-A": "4 米外已有登记好的 A 出口",
    "code|exit:Clarke_Quay-E": "34 米外另有登记好的 E 出口，规则配错了",
    "code|exit:Serangoon-G": "备注问的是 B 出口，不是 G，而且差 53 米",
    "duplicate|bus:92041": "备注写明这里确实有两个同名同号的站",
    "name|bus:13063": "只是缩写", "name|bus:14109": "只是缩写", "name|bus:92081": "只是少写了 Secondary",
    "name|bus:84079": "开放地图多写了一个地标，不算错", "name|bus:84701": "少写了一个楼号，意思没变",
    "typo|bus:20131": "Ind 就是 Industries 的缩写，不是拼写错",
    "postcode|hawker:119397": "这个小贩中心占 160、162 两栋，两个邮编都对",
    "postcode|hawker:119416": "占 2、3 两栋，开放地图把两个邮编都写了",
}
UNSURE = {
    "missing|bus:67708": "只有官方图层有这个站号，站名表里没有",
    "missing|exit:Bukit_Batok-B": "38 米外有普通入口点", "missing|exit:Khatib-C": "43 米外有普通入口点",
    "missing|exit:Nibong-A": "41 米外有普通入口点", "missing|exit:Queenstown-B": "30 米外有普通入口点",
    "missing|exit:Samudera-B": "51 米外有普通入口点", "missing|exit:Canberra-B": "55 米外有没写编号的出口",
    "missing|exit:Expo-A#2": "官方把 A 出口登记了两次，开放地图有一个 A",
    "code|bus:47009": "47008 可能是下客区的编号", "code|exit:Canberra-E": "15 米外的出口没名字没编号，只有位置一项证据",
    "closed|node/14453252563": "开放地图这条比官方图层新，可能是新站",
    "closed|node/4426007140": "开放地图这条比官方图层新，可能是新站",
    "closed|node/410467190": "备注写明是施工期间临时停用，不能当成永久取消",
    "closed|node/410467215": "备注写明是施工期间临时停用，不能当成永久取消",
    "closed|node/410467220": "备注写明是施工期间临时停用，不能当成永久取消",
    "duplicate|bus:10017": "两条同一天编辑，可能是两个停靠点", "duplicate|bus:51071": "两条同一天编辑，可能是两个停靠点",
    "duplicate|bus:65191": "可能是临时站和原站", "duplicate|bus:65199": "两条同一天编辑，可能是两个停靠点",
    "duplicate|bus:84061": "两条同一天编辑，可能是两个停靠点",
}
NEAR_DOOR = {"exit:Boon_Lay-D", "exit:Bukit_Gombak-B", "exit:Kembangan-B", "exit:Kallang-A", "exit:Kallang-B"}


def verdict(i):
    for table, v in ((NO, "no"), (UNSURE, "unsure")):
        for k, why in table.items():
            if i == k or i.startswith(k + "|"):
                return v, why
    if i.startswith("label|") and i.split("|")[1] not in NEAR_DOOR:
        return "unsure", "附近的入口点超过 16 米或属于商场，光凭位置认不出是不是这个出口"
    return "yes", ""


if __name__ == "__main__":
    ids = json.loads((L / "review_sample.json").read_text("utf-8"))
    used = [k for k in (*NO, *UNSURE) if not any(i == k or i.startswith(k + "|") for i in ids)]
    assert not used, used
    with open(L / "review.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["finding_id", "verdict", "why", "reviewed_by"])
        w.writerows((i, *verdict(i), "AI 助手") for i in ids)
    print(len(ids))
