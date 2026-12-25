"""让本机大模型看规则拿不准的站名，和两种不用模型的做法比。

python -m pdq.llm ask 开发|考试     调本机模型，每条回答立刻存盘，断了能接着跑
python -m pdq.llm score            用存下的回答算分，不需要模型
"""
import json
import sys
import time

from . import data, text

MODEL = "qwen3.5:4b"
SAVED = data.ROOT / "data" / "llm" / "names.jsonl"
PROMPT = """You check bus stop names in Singapore. The official table uses heavy abbreviations.
Decide whether the map name still says the same thing as the official name.

Answer same=true when the only differences are abbreviations, spelling, word order, or one side leaving out a detail.
Answer same=false when they name different places or an institution's older name, when a number contradicts, or when a
position word (Opp, Bef, Aft, Bet = Opposite, Before, After, Between) is different or present on only one side.

Official name: {official}
Map name: {mapped}"""
SCHEMA = {"type": "object", "properties": {"reason": {"type": "string", "maxLength": 160}, "same": {"type": "boolean"}},
          "required": ["reason", "same"]}


def saved():
    if not SAVED.exists():
        return {}
    return {r["code"]: r for r in map(json.loads, SAVED.read_text("utf-8").splitlines())}


def ask(group):
    import httpx
    SAVED.parent.mkdir(parents=True, exist_ok=True)
    done = saved()
    for r in data.read(data.LABELS / "names.csv"):
        if r["group"] != group or r["code"] in done:
            continue
        t = time.time()
        msg = PROMPT.format(official=r["official"], mapped=r["mapped"] or "(empty)")
        a = httpx.post("http://127.0.0.1:11434/api/chat", timeout=120, json=dict(
            model=MODEL, stream=False, think=False, format=SCHEMA, options=dict(temperature=0, seed=0, num_predict=200),
            messages=[dict(role="user", content=msg)])).json()["message"]["content"]
        try:
            ans = json.loads(a)
            same, reason = bool(ans["same"]), ans["reason"]
        except (ValueError, KeyError):
            same, reason = None, a[:160]
        with open(SAVED, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(dict(code=r["code"], same=same, reason=reason, seconds=round(time.time() - t, 1)),
                               ensure_ascii=False) + "\n")


def tally(rows, says_same):
    """放过 = 该改却说一回事（错误留在地图上）；误报 = 一回事却说要改（白让人看一次）。"""
    miss = sum(says_same(r) and r["answer"] == "要改" for r in rows)
    extra = sum(not says_same(r) and r["answer"] == "一回事" for r in rows)
    return dict(names=len(rows), right=len(rows) - miss - extra, missed=miss, false_alarm=extra,
                still_to_review=sum(not says_same(r) for r in rows))


def score():
    rows, ans = data.read(data.LABELS / "names.csv"), saved()
    dev, exam = ([r for r in rows if r["group"] == g] for g in ("开发", "考试"))
    sim = lambda r: text.similarity(r["official"], r["mapped"])
    best = max((i / 100 for i in range(50, 101)), key=lambda t: (tally(dev, lambda r: sim(r) >= t)["right"], -t))
    ways = {"全部交给人看": lambda r: False, "相似度过线就算一回事": lambda r: sim(r) >= best,
            "本机大模型": lambda r: ans.get(r["code"], {}).get("same") is True}
    exam_secs = sorted(ans[r["code"]]["seconds"] for r in exam if r["code"] in ans)
    out = dict(model=MODEL, answered=sum(r["code"] in ans for r in rows), similarity_line=best,
               median_seconds=exam_secs[len(exam_secs) // 2] if exam_secs else None,
               dev={n: tally(dev, f) for n, f in ways.items()}, exam={n: tally(exam, f) for n, f in ways.items()},
               exam_missed=[dict(code=r["code"], official=r["official"], mapped=r["mapped"],
                                 reason=ans[r["code"]]["reason"])
                            for r in exam if r["answer"] == "要改" and ans.get(r["code"], {}).get("same")])
    (data.RESULTS / "names_llm.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    return out


if __name__ == "__main__":
    if sys.argv[1] == "ask":
        ask(sys.argv[2])
    else:
        print(json.dumps(score(), ensure_ascii=False, indent=1))
