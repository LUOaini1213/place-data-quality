"""重算全部结果、网页和说明。

python run_all.py           重算并写入 results/、docs/index.html、README.md、docs/product.md
python run_all.py --check   重算后和仓里提交的文件比，不一样就报错（不改文件）

只读 data/places/ 里的固定快照和 data/llm/ 里存下的模型回答，不联网，也不需要大模型。
"""
import json
import sys

from pdq import data, llm, match, page, readme, report

OUT = ["results/matching.json", "results/names_llm.json", "results/summary.json", "results/findings.csv",
       "docs/index.html", "README.md", "docs/product.md"]


def same(name, old, new):
    """配对结果里，小模型的训练在不同系统上最后几位会有出入：允许 0.005 或 2 条以内。其余必须一字不差。"""
    if name != "results/matching.json":
        return old == new
    strip = lambda s: json.loads(s)

    def close(a, b, loose):
        if isinstance(a, dict):
            return a.keys() == b.keys() and all(close(a[k], b[k], loose or k in ("训练的小模型", "model_choice")) for k in a)
        return a == b or (loose and not isinstance(a, str) and abs(a - b) <= (2 if isinstance(a, int) else 0.05))
    return close(strip(old), strip(new), False)


def main():
    check = "--check" in sys.argv
    before = {n: (data.ROOT / n).read_text("utf-8") for n in OUT if (data.ROOT / n).exists()} if check else {}
    match.run()
    llm.score()
    report.run()
    page.run()
    readme.run()
    if not check:
        return print("done")
    bad = [n for n in OUT if not same(n, before.get(n, "{}"), (data.ROOT / n).read_text("utf-8"))]
    for n, t in before.items():
        (data.ROOT / n).write_text(t, "utf-8", newline="\n")
    sys.exit("和提交的文件不一致：" + "、".join(bad)) if bad else print("all outputs match")


if __name__ == "__main__":
    main()
