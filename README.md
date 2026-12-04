# Tech Trend Radar

用公开数据判断一项技术处在生命周期的哪个阶段：萌芽、早期、爆发、成熟，还是衰退。

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## 为什么做这个

想回答一个具体问题：只靠公开数据，能不能看出一项技术现在的真实状态？

"star 涨得快"不等于"用的人多"，"提问变少"也不等于"技术凉了"。单一指标经常给出相反的结论，所以这里把几个信号放在一起看，并用历史数据检验判断准不准。

## 当前结果

对 5 项技术、24 个月历史数据做阶段判定：

| 技术 | 阶段 | 置信度 | 增长动能 | 信号一致度 |
|---|---|---|---|---|
| Vue | 爆发 | 95% | +11.7% | 100% |
| Docker | 早期 | 83% | +11.4% | 100% |
| Svelte | 早期 | 82% | +7.9% | 50% |
| LangChain | 早期 | 67% | -3.6% | 33% |
| Rust | 早期 | 55% | +3.5% | 50% |

回测（80 个观测点，22 个可判定）：

| 方法 | 命中率 |
|---|---|
| 多信号融合 | 50.0% |
| 单信号 baseline | 36.4% |

样本量小，这个结果只能说明方向，不能说明统计显著。局限见[验证与局限](#验证与局限)。

## 数据信号

| 信号源 | 采集指标 | 代表维度 |
|---|---|---|
| GitHub API | star / fork / open issues / 贡献者数 | 关注度 |
| Stack Overflow API | 按月提问量 | 采用痛点 |
| npm API | 包下载量 | 真实采用 |
| Hacker News API | 讨论提交数 | 社区热度 |

四个都是公开 API，不需要爬虫或付费 key。历史按月回填 24 个月，每条记录带采集时间戳。数据集在 [`data/dataset_history.csv`](data/dataset_history.csv)。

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
├── data/                # dataset_history.csv（309 条静态数据集）
├── docs/blog.md         # 完整过程记录
├── run_collector.py
└── README.md
```

## 跑数据时遇到的几个问题

**小基数信号会制造假增长。** Vue 的 SO 提问只有个位数，从 1 变成 3 就是 +200%。所以证据链里同时显示原始值和增长率，不让增长率单独下结论。

**提问变少不等于技术凉了。** Vue 的 SO 提问从 104 跌到 3，同期 npm 下载从 1861 万涨到 1.08 亿，更可能是文档完善了、提问转移了。模型里因此加了硬约束：判衰退必须采用度自己也跌。

**V1 的假设被回测推翻。** 最初把"成熟"定义为采用度未来 3 个月波动在 ±15% 内，结果判"成熟"后采用度中位数仍 +23%——成熟期采用度还在涨，只是增速放缓。V1 融合命中率 27.3%，和单信号打平。按数据修正为 V2 后，融合 50.0% vs 单信号 36.4%。V1 的结果保留在 [`experiments/results/backtest_summary.json`](experiments/results/backtest_summary.json) 的 `v1_initial_expectation` 字段里，没删。

完整过程写在 [`docs/blog.md`](docs/blog.md)。

## 验证与局限

- 第 t 月只用 t 及之前的数据判定，`extract(..., upto=...)` 强制截断时间轴，再看 t+3 月的真实变化，避免未来函数
- 同一批样本跑单信号 baseline（只看采用度增长率），衡量多信号融合的净收益
- 无 npm 包的技术用 HN 讨论数作为采用度代理，结果标 `PROXY`，不与真实采用度混用
- 5 项技术、24 个月、22 个可判定观测点，样本量小；V2 阈值是看过 V1 结果后调的，存在样本内拟合的可能。结论是方向性的，不是统计显著

## Roadmap

- [x] 多源采集器（GitHub / SO / npm / HN）与 SQLite 存储
- [x] 特征工程、信号融合判定、Streamlit 看板
- [x] 历史回测验证与 baseline 对照
- [ ] 接入 PyPI 下载量，给 Rust / Go 补采用度信号
- [ ] 扩到 36 个月历史，做严格样本外盲测

## License

MIT © 2026 aihai12138
