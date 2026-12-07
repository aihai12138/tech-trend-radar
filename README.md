# Tech Trend Radar

用公开数据判断一项技术处在生命周期的哪个阶段：萌芽、早期、爆发、成熟，还是衰退。

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## 为什么做这个

想回答一个具体问题：只靠公开数据，能不能看出一项技术现在的真实状态？

"star 涨得快"不等于"用的人多"，"提问变少"也不等于"技术凉了"。单一指标经常给出相反的结论，所以这里把几个信号放在一起看，并用历史数据检验判断准不准。

## 当前结果

对 10 项技术、60 个月历史数据做阶段判定（部分节选）：

| 技术 | 阶段 | 置信度 | 增长动能 | 信号一致度 |
|---|---|---|---|---|
| Svelte | 爆发 | 95% | +15.1% | 100% |
| Vue | 爆发 | 95% | +9.2% | 100% |
| Docker | 早期 | 80% | +8.8% | 100% |
| React | 成熟 | 64% | +2.1% | 33% |
| LangChain | 成熟 | 66% | -3.0% | 33% |

回测（520 个观测点，其中 87 个是双方都可判定、非代理的配对样本）：

| 方法 | 命中率 |
|---|---|
| 多信号融合 | 59.8% |
| 单信号 baseline | 64.4% |

**结论是：在这批数据上，多信号融合没有胜过单信号。** 这不是预期的答案，但比一个漂亮的假数字有用。旧版报告曾显示"融合 63.6% vs 单信号 47.1%，提升 16.5pp"，那个数字是错的——原因见[验证与局限](#验证与局限)。

## 数据信号

| 信号源 | 采集指标 | 代表维度 |
|---|---|---|
| GitHub API | star / fork / open issues / 贡献者数 | 关注度 |
| Stack Overflow API | 按月提问量 | 采用痛点 |
| npm API | 包下载量 | 真实采用 |
| Hacker News API | 讨论提交数 | 社区热度 |

四个都是公开 API，不需要爬虫或付费 key。历史按月回填 60 个月，每条记录带采集时间戳。数据集在 [`data/dataset_history.csv`](data/dataset_history.csv)，共 1051 条：HN 600 条（10 项技术满覆盖）、npm 227 条、SO 224 条（受 API 每日配额限制，部分技术覆盖较短）。

## 架构

```
   公开 API                采集层              存储层           分析层           展示层
┌──────────┐         ┌─────────────┐      ┌─────────┐     ┌─────────────┐    ┌──────────┐
│ GitHub   │────────▶│ 4 个采集器   │      │         │     │ 特征工程     │    │ Streamlit│
│ StackOver│────────▶│ 限流+重试    │─────▶│ SQLite  │────▶│ z-score归一化│───▶│ 阶段地图  │
│ npm      │────────▶│ 注册表调度   │      │ 幂等写入│     │ 信号融合判定 │    │ 趋势曲线  │
│ HN       │────────▶│ 历史回填     │      │         │     │ 证据链输出   │    │ 回测报告  │
└──────────┘         └─────────────┘      └─────────┘     └─────────────┘    └──────────┘
```

模型关心的是 `adoption / pain / attention` 三种角色，不直接绑定平台名。换数据源时判定逻辑不用改，加一个采集器注册进去就行。

## 运行

Docker：

```bash
docker compose run --rm history    # 历史回填，约 4 分钟
docker compose run --rm backtest   # 回测，生成实验报告
docker compose up dashboard        # 看板 → http://localhost:8501
```

本地：

```bash
pip install -r requirements.txt
python run_collector.py --history
python experiments/backtest.py
streamlit run web/app.py
```

可选：复制 `.env.example` 为 `.env`，填 GitHub token 提高 API 限额，不填也能跑。

## 项目结构

```
tech-trend-radar/
├── config/              # 追踪技术清单、各平台标识符映射
│   ├── settings.py
│   └── technologies.yaml
├── collector/           # 每个平台一个采集器，共用基类
│   ├── base.py          # 限流 / 指数退避重试 / 失败留痕
│   ├── github.py / stackoverflow.py / npm.py / hackernews.py
│   └── registry.py      # 注册表：加平台只改这里
├── storage/database.py  # SQLite：UNIQUE + INSERT OR REPLACE 幂等写入
├── analyzer/
│   ├── features.py      # 时间对齐 / 对数增长率 / 技术内 z-score / 防未来函数
│   └── model.py         # 五阶段规则判定 + 置信度 + 证据链
├── experiments/
│   ├── backtest.py      # 滚动回测 / baseline 对照
│   └── results/         # 实验报告（CSV + JSON）
├── web/app.py           # Streamlit 看板
├── data/                # dataset_history.csv（1051 条静态数据集）
├── docs/blog.md         # 完整过程记录
├── run_collector.py
└── README.md
```

## 跑数据时遇到的几个问题

**小基数信号会制造假增长。** Vue 的 SO 提问只有个位数，从 1 变成 3 就是 +200%。所以证据链里同时显示原始值和增长率，不让增长率单独下结论。

**提问变少不等于技术凉了。** Vue 的 SO 提问从 104 跌到 3，同期 npm 下载从 1861 万涨到 1.08 亿，更可能是文档完善了、提问转移了。模型里因此加了硬约束：判衰退必须采用度自己也跌。

**V1 的假设被回测推翻。** 最初把"成熟"定义为采用度未来 3 个月波动在 ±15% 内，结果判"成熟"后采用度中位数仍 +23%——成熟期采用度还在涨，只是增速放缓。按数据修正为 V2。V1 的结果保留在 [`experiments/results/backtest_summary.json`](experiments/results/backtest_summary.json) 的 `v1_initial_expectation` 字段里，没删。

**命中率统计口径错了，修了。** 旧版把 baseline 无法判定（没有采用度信号时返回 `unknown`）算成"判错"，人为压低了单信号命中率；同时把代理样本混进主结论——那些样本用 HN 讨论数既做判定输入又做验证标签，等于自己判自己。修正后只统计双方都能判定、且非代理的配对样本，融合优势消失。旧口径的数字保留在报告的 `fusion_accuracy_all` / `proxy_fusion_accuracy` 字段里，方便对照。

**数据集里没有真正的衰退样本。** V2 判出 5 个"衰退"，查下来 4 个在判定日前 12 个月的采用度其实在涨 +18% 到 +148%，是高速增长中的短期回调。V3 加了一条约束：判衰退必须近 12 个月也在跌。结果衰退判定变成 0 个——不是规则太严，而是当前追踪的 10 项技术近 12 月采用度全在 +234% 到 +418%，本来就没有衰退样本。更麻烦的是，抽样查了 CoffeeScript、Bower 这些公认过时的技术，npm 下载量也在涨——老项目还在构建、CI 反复拉包，下载量是"存量维护"指标，测不出"新增采用"的衰退。

**月份窗口对齐。** 最初用"当前时间往前推 30 天×N"算历史月份，但 30 天不等于一个自然月，60 个月累积漂移近一个月，period 会跨月错位。扩数据前改成自然月边界（月初到次月月初），保证了回测的月份严格对应。

完整过程写在 [`docs/blog.md`](docs/blog.md)。

## 验证与局限

- 第 t 月只用 t 及之前的数据判定，`extract(..., upto=...)` 强制截断时间轴，再看 t+3 月的真实变化，避免未来函数
- 同一批样本跑单信号 baseline（只看采用度增长率）。baseline 无采用度信号时返回 `unknown` 算弃权，不计入分母；主结论只在双方都能判定、且非代理的配对样本上算
- 无 npm 包的技术用 HN 讨论数作为采用度代理。这 29 个样本的命中率（82.8%）单列在报告里，**不进主结论**——判定输入和验证标签都是 HN 讨论数，是循环论证
- 样本外分层：阈值在 2024-12 之后的数据上校准，之前回填的 36 个月作为准样本外。主样本上样本外融合 74.5% vs 单信号 74.5%（打平），样本内 42.5% vs 52.5%

**已知局限：**

- 主样本只有 87 个配对观测点，10 项技术里只有 4 项有 npm 采用度数据，结论是方向性的，不是统计显著
- 多信号融合在这批数据上没有跑赢单信号。这是 current result，不是调参没调好——继续调阈值只会变成样本内拟合
- 衰退阶段没有有效样本：追踪的技术全在增长期，且 npm 下载量对过时技术也测不出衰退（存量维护需求）。当前 V3 规则宁可漏判不误判，衰退判定数为 0
- SO API 有每日 300 次配额，60 月 × 10 技术需要 600 次，只能采 34 个月 × 前几项技术，后几项（PyTorch / FastAPI）没有 SO 数据
- 阈值仍是看过 V1 结果后调的，严格来说不是完全盲测

## Roadmap

- [x] 多源采集器（GitHub / SO / npm / HN）与 SQLite 存储
- [x] 特征工程、信号融合判定、Streamlit 看板
- [x] 历史回测验证与 baseline 对照、样本外分层
- [x] 扩到 60 个月历史
- [x] 修正命中率统计口径，剔除循环论证的代理样本
- [ ] 找能反映"新增采用"的数据源（npm 下载量测不出衰退）
- [ ] 接入 PyPI 下载量，给 Rust / Go 补采用度信号
- [ ] 补 SO API key 或分多日采集，补齐后几项技术的痛点信号

## License

MIT © 2026 aihai12138
