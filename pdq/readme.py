"""把 results/ 里的数字填进说明文件。说明里的数都从这里来，不手写。"""
import json
import re

from . import data, findings
from .page import DATE

PCT = lambda v: f"{v * 100:.1f}%"


def table(head, rows):
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in [head, ["---"] * len(head), *rows])


def values():
    load = lambda n: json.loads((data.RESULTS / n).read_text("utf-8"))
    s, m, l, mut = load("summary.json"), load("matching.json"), load("names_llm.json"), load("mutation.json")
    p, rt, tt = s["priority"], s["review_total"], s["type_total"]
    order = [t for t in findings.TYPES if t != "official"]
    rule = m["exam"]["规则打分"]
    passed = all(v[k] >= 0.95 for v in rule.values() for k in ("precision", "recall"))
    model, line = l["exam"]["本机大模型"], l["exam"]["相似度过线就算一回事"]
    assert model["missed"] > line["missed"]    # 说明里「不用大模型」的理由；重跑后不成立就要改说明
    dev = l["dev"]
    should = sum(1 for r in data.read(data.LABELS / "names.csv") if r["group"] == "考试" and r["answer"] == "要改")
    verdict = f"{should} 个该改的名字，它放过了 {model['missed']} 个，只比文字相似度放过 {line['missed']} 个"
    marked = [r for r in data.read(data.RESULTS / "findings.csv") if r["type"] == "name"]
    rows = []
    for t in order:
        r = s["review"].get(t)
        rows.append([findings.TYPES[t], tt[t]] + ([r["sampled"], r["stands"], r["fails"], r["unsure"]] if r else
                                                  ["用地标核对，见上文", "", "", ""]))
    ok = [findings.TYPES[t] for t in order if t in s["review"] and s["review"][t]["rate"] >= 0.8]
    blind = m["exit_letter_hidden"]["exam"]
    return dict(
        passing="只有" + "和".join(f"「{t}」" for t in ok), empty_door=s["stations"]["some_have_plain_door"],
        blind_p=PCT(blind["precision"]), blind_r=PCT(blind["recall"]),
        date=DATE, found=s["found"], official_side=s["official_side"], to_fix=s["to_fix"],
        p100=PCT(p["100"]["by_impact"]), r100=PCT(p["100"]["random_mean"]), position=tt["position"], name=tt["name"],
        typo=tt["typo"], code=tt["code"], marks=sum(s["landmark"].values()), mark_osm=s["landmark"]["离开放地图位置更近"],
        mark_gov=s["landmark"]["离官方位置更近"], mark_tie=s["landmark"]["分不出"], code_share=PCT(s["bus_code_share"]),
        stations=s["stations"]["total"], empty=s["stations"]["no_exit_matched"], **rt, exam=m["split"]["exam"],
        type_table=table(["问题", "清单里", "抽了", "站得住", "站不住", "判不了"], rows),
        match_table=table(["做法", *data.KINDS.values()], [[n] + [f"{PCT(v[k]['precision'])}，{PCT(v[k]['recall'])}"
                                                             for k in data.KINDS] for n, v in m["exam"].items()]),
        hawker_exam=rule["hawker"]["places"], exit_unjudged=rule["exit"]["cannot_judge"],
        names_all=l["answered"], names_exam=model["names"], llm_model=l["model"], llm_verdict=verdict, llm_right=model["right"], line_right=line["right"],
        llm_dev=dev["本机大模型"]["right"], line_dev=dev["相似度过线就算一回事"]["right"], names_dev=dev["本机大模型"]["names"],
        name_sure=sum(r["level"] == "高" for r in marked), name_unsure=sum(r["level"] == "待定" for r in marked),
        name_n=s["review"]["name"]["sampled"], name_yes=s["review"]["name"]["stands"],
        llm_table=table(["做法", "判对", "放过该改的", "误报", "还要人看"],
                        [[n, v["right"], v["missed"], v["false_alarm"], v["still_to_review"]] for n, v in l["exam"].items()]),
        priority_table=table(["修多少条", "按影响排", "随机修", "最久没改的先修", "按问题类别挨个修"],
                             [[f"前 {n} 条"] + [PCT(p[n][k]) for k in ("by_impact", "random_mean", "oldest_first",
                                                                     "type_by_type")] for n in p]),
        equal=s["top100_same_if_equal_harm"], vary=s["top100_same_if_harm_varies"]["median"],
        label_n=s["review"]["label"]["sampled"], label_yes=s["review"]["label"]["stands"],
        homes_share=f"{s['homes']['located_share'] * 100:.2f}%", mut_n=mut["planted"], mut_ok=mut["caught"],
        accept="达到" if passed else "没有全部达到")


def fill(name, v):
    t = (data.ROOT / "pdq" / "templates" / name).read_text("utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda q: str(v[q[1]]), t)


def run():
    v = values()
    (data.ROOT / "README.md").write_text(fill("README.md", v), "utf-8", newline="\n")
    (data.ROOT / "docs" / "product.md").write_text(fill("product.md", v), "utf-8", newline="\n")


if __name__ == "__main__":
    run()
