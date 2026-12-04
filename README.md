<div align="center">

# 📡 Tech Trend Radar

**用公开数据判断一项技术正处在生命周期的哪个阶段。**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Data Points](https://img.shields.io/badge/Data-309%20records-brightgreen)](#dataset)
[![Signals](https://img.shields.io/badge/Signals-4%20sources-blue)](#data-signals)
[![Status](https://img.shields.io/badge/Status-Complete-success)](#roadmap)

_一个可本地一键运行、结果可复现的技术生命周期研究工具包_

</div>

---

## 🎯 一句话说清这个项目

> 给你一项技术的名字，它告诉你这项技术是在**萌芽、早期、爆发、成熟还是衰退**。
> 判断依据不是拍脑袋，是四个公开 API 的真实数据 + 可回测的判定规则。

和"又一个 chatbot"不同，这是一个**能被追问、能被证伪**的项目：
数据是真的（309 条带时间戳）、过程是透明的（V1 假设被数据打脸的记录都留着）、结论是可验证的（半年后回看现在的预测）。

---

## 📊 一眼看结果

对 5 项技术、24 个月历史数据做阶段判定，当前快照：

| 技术 | 阶段 | 置信度 | 增长动能 | 信号一致度 |
|---|---|---|---|---|
| Vue | 🔴 爆发 | 95% | +11.7% | 100% |
| Docker | 🟡 早期 | 83% | +11.4% | 100% |
| Svelte | 🟡 早期 | 82% | +7.9% | 50% |
| LangChain | 🟡 早期 | 67% | -3.6% | 33% |
| Rust | 🟡 早期 | 55% | +3.5% | 50% |

**回测结果**（80 个观测点，22 个可判定）：

| 判定方法 | 命中率 |
|---|---|
| 多信号融合 | **50.0%** |
| 单信号 baseline | 36.4% |
| 净提升 | **+13.6 pp** |

> ⚠️ 样本量小，结论是方向性的，不是统计显著。完整局限说明见 [这里](#-局限与诚实声明)。

---

## 🔬 研究问题

- **RQ1**：不同类型的信号（关注度 / 采用度 / 讨论度），在技术的不同生命周期阶段预测力是否不同？
- **RQ2**：多信号融合相比单信号，能否降低误判率？
- **RQ3**：模型能否提前 3 个月识别出一项技术进入"爆发期"的拐点？

---

## 📡 数据信号

| 信号源 | 采集指标 | 代表维度 | 模型角色 |
|---|---|---|---|
| GitHub API | star / fork / open issues / 贡献者数 | 关注度 | 辅助快照 |
| Stack Overflow API | 按月提问量 | 采用痛点 | `pain` |
| npm API | 包下载量 | 真实采用 | `adoption` |
| Hacker News API | 讨论提交数 | 社区热度 | `attention` |

四个都是公开 API，无需爬虫、无需破解反爬、无需付费 key。历史按月回填 24 个月，每条记录带采集时间戳。

---

## 🏗️ 架构

```
   公开 API                采集层              存储层           分析层           展示层
┌──────────┐         ┌─────────────┐      ┌─────────┐     ┌─────────────┐    ┌──────────┐
│ GitHub   │────────▶│ 4 个采集器   │      │         │     │ 特征工程     │    │ Streamlit│
│ StackOver│────────▶│ 限流+重试    │─────▶│ SQLite  │────▶│ z-score归一化│───▶│ 阶段地图  │
│ npm      │────────▶│ 注册表调度   │      │ 幂等写入│     │ 信号融合判定 │    │ 趋势曲线  │
│ HN       │────────▶│ 历史回填     │      │         │     │ 证据链输出   │    │ 回测报告  │
└──────────┘         └─────────────┘      └─────────┘     └─────────────┘    └──────────┘
                            │                                     │
                       run_collector.py                    experiments/backtest.py
```

**设计要点**：模型看的是 `adoption / pain / attention` 三种**角色**，不是平台名。换数据源不用改判定逻辑——加一个采集器、注册一下就行。

---

## 🚀 快速开始

**Docker 一键跑（推荐）：**

```bash
# 1. 历史回填（约 4 分钟）
docker compose run --rm history

# 2. 跑回测，生成实验报告
docker compose run --rm backtest

# 3. 启动看板 → http://localhost:8501
docker compose up dashboard
```

**本地直跑：**

```bash
pip install -r requirements.txt
python run_collector.py --history         # 历史回填
python experiments/backtest.py            # 回测
streamlit run web/app.py                  # 看板
```

可选：复制 `.env.example` 为 `.env`，填 GitHub token 提高 API 限流额度。不填也能跑。

---

## 📁 项目结构

```
tech-trend-radar/
├── config/              # 追踪技术清单、各平台标识符映射
│   ├── settings.py
│   └── technologies.yaml
├── collector/           # 采集器：每个平台一个，统一基类
│   ├── base.py          # 限流 / 指数退避重试 / 失败留痕
│   ├── github.py / stackoverflow.py / npm.py / hackernews.py
│   └── registry.py      # 注册表模式：加平台只改这里
├── storage/database.py  # SQLite：UNIQUE + INSERT OR REPLACE 幂等写入
├── analyzer/            # 分析引擎
│   ├── features.py      # 时间对齐 / 对数增长率 / 技术内 z-score / 防未来函数
│   └── model.py         # 五阶段规则判定 + 置信度 + 可解释证据链
├── experiments/
│   ├── backtest.py      # 滚动回测 / baseline 对照 / V1-V2 证伪记录
│   └── results/         # 实验报告（CSV + JSON）
├── web/app.py           # Streamlit 交互看板
├── data/                # dataset_history.csv（309 条静态数据集）
├── docs/blog.md         # 技术博客：完整研究过程
├── run_collector.py     # 采集入口
└── README.md
```

---

## 💡 研究发现的三个真实的坑

> 这部分比代码本身更值得看——都是跑数据跑出来的，不是拍脑袋想的。

### 1️⃣ 小基数信号会制造假增长

Vue 的 Stack Overflow 提问只有个位数，从 1 变成 3 就是 +200%，特征里显示 +9.6% 月均增长。单看增长率会误判成"痛点猛增"。

**应对**：证据链里同时显示原始值和历史位置，不让增长率单独说话。

### 2️⃣ "提问变少"不等于"技术凉了"

Vue 的 SO 提问从 104 跌到 3，但同期 npm 下载从 1861 万涨到 1.08 亿。真实原因更可能是文档完善、提问迁移。

**应对**：模型里加了硬约束——**判衰退必须采用度自己也跌**，光是提问下降不算。

### 3️⃣ 初始假设被自己的回测证伪 ⭐

V1 把"成熟"定义成采用度未来 3 月波动在 ±15% 内，结果判"成熟"后采用度中位数仍 **+23%**——成熟期采用度还在涨，只是增速放缓。V1 融合命中率只有 27.3%，和单信号打平。

按数据修正为 V2（成熟 = 温和增长但不暴跌）后，融合 **50.0%** vs 单信号 **36.4%**。

**V1 结果保留在报告里做对照，没有偷偷删掉难看的数字。** 这个证伪过程是项目最值钱的部分——它证明结论是跑出来的，不是编出来的。

---

## 🧪 回测方法（怎么保证不是自欺欺人）

- **杜绝未来函数**：第 t 月只用 t 及之前的数据判定，`extract(..., upto=...)` 强制截断时间轴，再看 t+3 月真实变化
- **对照实验**：同一批样本跑单信号 baseline（只看采用度增长率），衡量多信号融合的净收益
- **样本外预测**：当前阶段判定带时间戳，半年后可回看验证
- **诚实标注**：无 npm 包的技术用 HN 讨论数当采用度代理，结果标 `PROXY`，不混用

### ⚠️ 局限与诚实声明

5 项技术、24 个月、22 个可判定观测点，样本量小；V2 阈值是看过 V1 结果后调的，有样本内拟合嫌疑。结论是方向性的，**不是统计显著**。这个局限本身就是研究的一部分——写出来比藏着强。

---

## 💼 面试可讲的设计点

- **信号角色抽象**：模型看角色不看平台名，换数据源不动判定逻辑
- **技术内归一化**：千万级下载和个位数提问画在同一张图用 z-score，不粗暴缩放
- **幂等写入**：`UNIQUE + INSERT OR REPLACE`，重复采集不攒脏数据
- **注册表模式**：加数据源只写采集器并注册，主流程零改动
- **可解释性**：每条判定输出证据链和置信度，不是黑箱打分
- **证伪留痕**：V1 失败记录保留在报告里，敢把难看的数字摆出来

---

## 🗺️ Roadmap

- [x] 项目骨架与配置
- [x] 多源采集器（GitHub / SO / npm / HN）
- [x] SQLite 存储与数据快照
- [x] 特征工程（归一化 / 趋势提取 / 防未来函数）
- [x] 信号融合与阶段判定
- [x] 历史回测验证（含 baseline 对照与 V1-V2 证伪记录）
- [x] Streamlit 看板
- [x] 技术博客
- [ ] 接入 PyPI 下载量（给 Rust / Go 补采用度信号）
- [ ] 扩到 36 个月历史，做严格样本外盲测

---

## 📄 License

MIT © 2026 aihai12138
