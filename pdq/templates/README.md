# 地点数据质量检查台

这个项目把新加坡的开放地图（OpenStreetMap）和政府公开数据逐条对照，查公交站、地铁出口、小贩中心三类地点，找出对不上的地方，排好先修哪个，再放进一个能逐条审核的离线网页。
结果列出 {{found}} 条，其中 {{official_side}} 条更像是官方数据没更新；其余 {{to_fix}} 条按「附近组屋户数和假设的轻重」排先后，先修前 100 条能覆盖 {{p100}} 的估算影响，随机修平均是 {{r100}}。
最大的局限：标准答案和抽样复核都由 AI 助手对照资料完成，没有人去过现场，所以这些是「值得查」的线索，不是已经确认的错误。

数据都是真实公开数据，{{date}} 下载后固定成快照。

![网页截图](docs/img/desk.png)

**直接看**：打开[在线网页](https://luoaini1213.github.io/place-data-quality/)，或者下载后双击 `docs/index.html`，不联网也能用。可以按问题筛选、看两边的位置和证据、选「采纳、不采纳、拿不准」，最后导出表格。

## 发现了什么

**1. 官方坐标不能直接拿来覆盖。** 有 {{position}} 条是两边都有、位置却差 50 米以上。站名里带楼号或出口号的 {{marks}} 条可以找第三个证据：看那栋楼、那个出口离哪边更近。{{mark_osm}} 条是开放地图更近，{{mark_gov}} 条是官方更近，{{mark_tie}} 条分不出。

**2. 缺的主要是地铁出口，而且成片。** 公交站的站号 {{code_share}} 两边都有。可是 {{stations}} 个官方站名里，有 {{empty}} 个在开放地图里一个对得上的出口都没有，多数是高架站和轻轨站；其中 {{empty_door}} 个站旁边画了普通入口，只是没标明是地铁出口。这更像登记习惯不同，适合按站成批补，不用一条条查。

**3. 站名对不上的多。** 列出 {{name}} 条，其中 {{name_sure}} 条规则认为不同，{{name_unsure}} 条拿不准；抽查 {{name_n}} 条，{{name_yes}} 条确实该改。比如官方已经叫 Seatrium，开放地图还写 Keppel Shipyard。另有 {{typo}} 条是拼写问题，比如 Crescent 写成 Cresent。

**4. 换号不等于缺站。** 站号 74951 在开放地图里还写 74931，位置只差 9 米。先查附近有没有同名的站，才不会又报一条缺失、又报一条停用。

## 问题清单

{{type_table}}

「站得住」指手上的证据只支持这一种解释；「可能已停用」这一类要特别小心：它站得住，只说明两张官方表都没有这个站号，而且开放地图那条更旧，这和程序挑它出来的理由几乎一样，不算独立证据。抽到的 {{sampled}} 条里（不含官方数据的问题），{{stands}} 条站得住，{{fails}} 条站不住，{{unsure}} 条判不了。抽样少，比例会有不小的出入，范围见 `results/summary.json`。事先定的线是八成：{{passing}}过线，其他类别都得逐条看过再改。

## 怎么判断是不是同一个地方

四种做法用同一批地点考。地点按 2 公里方格分成两组，门槛和模型只看开发组，下表是考试组 {{exam}} 个官方地点的结果。每格先写准确率（配上的里面对了几成），再写召回率（该配上的里面配对了几成）。

{{match_table}}

- 公交站用两边的五位站号当标准答案，考试时藏起来。地铁出口用开放地图里的「车站分组加出口号」当标准答案，只藏了车站分组，出口号没有藏。小贩中心由 AI 助手逐个看过后写答案。
- 出口号既是线索又是答案的一部分，所以地铁出口那一列对规则和小模型有利。把出口号也藏起来，规则打分只有 {{blind_p}}，{{blind_r}}，和只看距离差不多：好处主要来自出口号，不是来自打分方法。
- 小贩中心考试组只有 {{hawker_exam}} 个，差一两个就会变好几个百分点。
- 地铁出口有 {{exit_unjudged}} 对没有标准答案，没算进准确率。
- 规则打分和小模型几乎一样好，所以用规则：每一分怎么来的都说得清。

## 大模型用在哪

规则拿不准的站名有 {{names_all}} 对，试过让本机的小模型（{{llm_model}}）判断是不是一回事。考试组 {{names_exam}} 对的结果：

{{llm_table}}

大模型在考试组判对的更多（{{llm_right}} 对比 {{line_right}} 对），在开发组却更少（{{names_dev}} 对里 {{llm_dev}} 对比 {{line_dev}} 对）。关键是漏：考试组里 {{llm_verdict}}。误报只是多看一眼，放过的错会留在地图上，**所以没有用它**，这 {{names_all}} 对都留给人看。它常见的错是把 ST Marine 当成 Street Marine，也认不出机构已经改名。

## 先修哪个

影响 = 400 米内的组屋户数 × 这类问题耽误事的程度 × 复核时站得住的比例。随机修是平均数；「最久没改的先修」把开放地图里没有的地点排在最前。

{{priority_table}}

按影响排，在影响这把尺子上当然领先，这里看的是领先多少。「耽误事的程度」是假设（见 `pdq/priority.py`）：如果当作所有问题一样重，前 100 条里有 {{equal}} 条不变；把每个假设随机放大或缩小最多一倍，试 200 次，一般有 {{vary}} 条不变。户数只算组屋，没算私人住宅和上班的人；同一户住在几个问题附近会重复计。

## 没做到的

- 没有实地核对，也没有看街景和卫星图。
- 官方两张公交表来自同一个部门，互相一致不算两份独立证据。
- 「有入口但没标明是地铁出口」这一类，抽的 {{label_n}} 条里只有 {{label_yes}} 条站得住，只能当线索。
- 组屋的位置表和户数表没有共同编号，按每条街的楼号集合对上，{{homes_share}} 的户数找到了位置；对错只用 3 个有邮编可查的小贩中心核过。
- 公交总站和口岸占一大片场地，不检查缺失、重复、位置和名字。
- 只查了三类地点、一天的快照，没有测过真人审核要多久。

## 重算

```
pip install -r requirements.txt
python run_all.py            # 约 1 到 2 分钟，重算结果、网页和说明；不联网，不需要大模型
python run_all.py --check    # 重算后和提交的文件比
python -m pytest -q          # 测试
python scripts/mutation_check.py   # 故意改坏 {{mut_n}} 处代码，抓到 {{mut_ok}} 处
```

`scripts/download.py` 会重新下载最新数据，再用 `python -m pdq.prepare` 做成快照；数据会变，结果也会跟着变，复核结论要重做。

更多：[设计](docs/design.md)、[产品说明](docs/product.md)、[标注规则](docs/labeling.md)、[数据来源](data/sources.json)。

## 许可

代码用 MIT 许可。`data/places/`、`results/findings.csv` 和网页里的数据含 © OpenStreetMap 贡献者的数据，按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 使用和再分发。
含 LTA Bus Stop、LTA MRT Station Exit、Hawker Centres、HDB Existing Building、HDB Property Information 的信息，{{date}} 取自 [data.gov.sg](https://data.gov.sg)；公交站名和线路来自陆路交通管理局，经 [SG Bus Data](https://github.com/cheeaun/sgbusdata) 整理。以上按 [Singapore Open Data Licence 1.0](https://data.gov.sg/open-data-licence) 提供。本项目与这些机构无关。

## English summary

An offline review tool that compares OpenStreetMap with Singapore government open data for bus stops, station exits and hawker centres, using real public data downloaded on {{date}}. It lists {{found}} disagreements, {{official_side}} of which look like stale official data. Fixing the top 100 by nearby public-housing homes covers {{p100}} of the estimated impact, against {{r100}} for a random order. Where a stop's name gives a landmark to check against, OpenStreetMap was closer in {{mark_osm}} cases and the official layer in {{mark_gov}}, so official coordinates should not be copied over blindly. A small local language model was tested on ambiguous names and rejected. Reference answers and sample reviews were made by an AI assistant from documents, with no site visits.
