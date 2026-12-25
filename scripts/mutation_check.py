"""故意改坏关键代码，看测试会不会变红。每处只改一行，在临时副本里跑，不动仓里的文件。

python scripts/mutation_check.py           跑完写 results/mutation.json
python scripts/mutation_check.py --check   有一处没抓到就报错
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
BREAKS = [
    ("text.py", "x == y:\n        return \"same\"", "x & y:\n        return \"same\"", "有一个词相同就当同名"),
    ("text.py", "if nx and ny and not nx & ny:", "if False:", "不看楼号不同"),
    ("text.py", "if (x & DIRECTION) != (y & DIRECTION) and", "if False and", "不看对面、前、后"),
    ("text.py", 'if re.search(r"\\d", p + q) or', "if", "数字差一位也当拼写错"),
    ("text.py", "opp=opposite ", "", "缩写表少一项"),
    ("data.py", "a[\"y\"] - b[\"y\"]", "0", "算距离漏了南北方向"),
    ("data.py", "n = int(radius // self.size) + 1", "n = 0", "只找自己那一格"),
    ("data.py", "// 2000", "// 2", "分组方格太小，邻居被拆开"),
    ("match.py", "- 0.5 * conflict", "- 0.0 * conflict", "出口号不同不扣分"),
    ("match.py", "- 0.25 * way", "- 0.0 * way", "站在对面不扣分"),
    ("match.py", "0.25 * post", "0.0 * post", "不看邮编"),
    ("match.py", "if g not in out and o not in used:", "if g not in out:", "一条 OSM 重复用"),
    ("match.py", "need += bool(right[g[\"id\"]])", "need += 1", "召回率分母算错"),
    ("match.py", "if not usable[o]:", "if False:", "没法判的也算错"),
    ("match.py", "if data.meters(g, o) <= 400:", "if True:", "同名出口不限距离"),
    ("findings.py", "FAR = 50.0", "FAR = 70.0", "位置门槛改大"),
    ("findings.py", "if far > FAR and not hub:", "if far > FAR:", "总站也按一个点比"),
    ("findings.py", "if len(found) > 1 and not hub:", "if len(found) > 2 and not hub:", "两条重复不报"),
    ("findings.py", "elif not renumbered & {q[\"id\"] for q in found} and", "elif", "换号的站又报成停用"),
    ("findings.py", "newer = o[\"updated\"] > g[\"updated\"]", "newer = False", "不看谁更新得晚"),
    ("findings.py", "if g[\"status\"] == \"Under Construction\":", "if False:", "没建好的也报缺失"),
    ("findings.py", "if door:", "if False:", "有入口点也报缺失"),
    ("findings.py", "if a - b > 20:\n", "if False:\n", "地标反证不降把握"),
    ("findings.py", "elif is_hub(g[\"name\"]):", "elif False:", "总站也报缺失"),
    ("findings.py", "if any(q[\"name\"] and", "if False and any(q[\"name\"] and", "同一个站牌的旧站号列两遍"),
    ("findings.py", "data.meters(o, second) <= CLOSE", "True", "三处位置都不同也怪官方图层"),
    ("findings.py", "elif data.meters(g, o) > FAR:\n                add(\"position\"", "elif False:\n                add(\"position\"", "出口位置差得远不报"),
    ("findings.py", "if not o[\"code\"]:\n                add", "if False:\n                add", "出口没填编号不报"),
    ("findings.py", "and (o[\"id\"] in matched or q[\"id\"] in matched)", "", "和小贩中心无关的重复也报"),
    ("findings.py", "if far > FAR and", "if far > FAR + 5 and", "位置门槛差几米"),
    ("llm.py", "[\"right\"], -t)", "[\"right\"], t)", "相似度线取错一头"),
    ("priority.py", "WALK = 400.0", "WALK = 500.0", "影响范围改大"),
    ("priority.py", "if r[\"type\"] != \"official\"]", "]", "官方的问题排进修改清单"),
    ("priority.py", "* holds.get(r[\"type\"], 1.0)", "", "不看复核结果"),
    ("llm.py", "says_same(r) and r[\"answer\"] == \"要改\"", "says_same(r) and r[\"answer\"] == \"一回事\"", "放过的错数反了"),
    ("report.py", "z * z / (2 * n)", "0", "区间公式少一项"),
]


def main():
    rows = []
    for name, old, new, what in BREAKS:
        src = (ROOT / "pdq" / name).read_text("utf-8")
        assert src.count(old) >= 1, (name, old)
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            shutil.copytree(ROOT / "pdq", t / "pdq", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "tests", t / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            (t / "pdq" / name).write_text(src.replace(old, new, 1), "utf-8")
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "tests/test_core.py"],
                               cwd=t, capture_output=True, text=True, encoding="utf-8", errors="replace")
        # 1 = 有测试没过；其他代码说明没跑起来，不能算抓到
        rows.append(dict(file=name, what=what, caught=r.returncode == 1 and " failed" in r.stdout))
        print("抓到" if rows[-1]["caught"] else "漏掉", name, what, flush=True)
    out = dict(planted=len(rows), caught=sum(r["caught"] for r in rows), details=rows)
    if "--check" in sys.argv:
        sys.exit(0 if out["planted"] == out["caught"] else 1)
    (ROOT / "results" / "mutation.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    print(out["caught"], "/", out["planted"])


if __name__ == "__main__":
    main()
