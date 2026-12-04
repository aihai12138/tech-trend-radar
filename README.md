# Tech Trend Radar（技术趋势雷达）

用公开数据判断一项技术处在生命周期的哪个阶段——萌芽、早期、爆发、成熟、还是衰退。

一个**可本地一键运行、结果可复现**的研究工具包：采集多源公开信号，做特征工程与信号融合，输出阶段判定，并用历史案例回测验证。

## 研究问题

- **RQ1**：不同类型的信号（关注度 / 采用度 / 讨论度）在技术的不同生命周期阶段，预测力是否不同？
- **RQ2**：多信号融合相比单信号，能否降低误判率？
- **RQ3**：模型能否提前 3 个月识别出一项技术进入"爆发期"的拐点？

## 数据信号

| 信号源 | 采集指标 | 代表维度 | 角色 |
|---|---|---|---|
| GitHub API | star / fork / open issues / 贡献者数 | 关注度 | 辅助（仅快照） |
| Stack Overflow API | 按月提问量 | 采用痛点 | pain |
| npm API | 包下载量 | 真实采用 | adoption |
| Hacker News API | 讨论提交数 | 社区热度 | attention |

所有数据源均为公开 API，无需爬虫、无需破解反爬。历史数据按月回填 24 个月，带采集时间戳落库。

## 快速开始

```bash
# 1. 历史回填（回测和看板都依赖历史数据，约 4 分钟）
docker compose run --rm history

# 2. 跑回测，生成实验报告
docker compose run --rm backtest

# 3. 启动看板
docker compose up dashboard
# 打开 http://localhost:8501
```

不想用 Docker：

```bash
pip install -r requirements.txt
python run_collector.py --history         # 历史回填
python experiments/backtest.py            # 回测
streamlit run web/app.py                  # 看板
```

可选：复制 `.env.example` 为 `.env` 并填 GitHub token，可提高 API 限流额度。不填也能跑。

## 项目结构

```
tech-trend-radar/
├── config/              # 追踪技术清单、各平台标识符映射
│   ├── settings.py
│   └── technologies.yaml
├── collector/           # 采集器：每个平台一个，统一基类
│   ├── base.py          # 限流 / 指数退避重试 / 失败留痕
│   ├── github.py / stackoverflow.py / npm.py / hackernews.py
│   └── registry.py      # 注册表：加平台只改这里
├── storage/database.py  # SQLite：幂等写入
├── analyzer/            # 分析引擎
│   ├── features.py      # 时间对齐 / 对数增长率 / 技术内 z-score / 防未来函数
│   └── model.py         # 五阶段规则判定 + 置信度 + 证据链
├── experiments/
│   ├── backtest.py      # 滚动回测 / 单信号 baseline 对照 / V1-V2 对照
│   └── results/         # 带时间戳的实验报告（CSV + JSON）
├── web/app.py           # Streamlit 看板
├── data/trends.db       # 采集数据（gitignore，可自行积累）
├── run_collector.py     # 采集入口
└── docs/                # 技术博客：研究过程与发现
```

## 研究发现的三个真实的坑

这部分比代码本身更值得看——都是跑数据跑出来的，不是拍脑袋想的。

**1. 小基数信号会制造假增长。** Vue 的 Stack Overflow 提问只有个位数，从 1 变成 3 就是 +200%，特征里显示 +9.6% 月均增长。单看增长率会误判成"痛点猛增"。应对：证据链里同时显示原始值和历史位置，不让他数字单独说话。

**2. "提问变少"不等于"技术凉了"。** Vue 的 SO 提问从 104 跌到 3，但同期 npm 下载从 1861 万涨到 1.08 亿。真实原因更可能是文档完善、提问迁移。因此模型里加了一条硬约束：**判衰退必须采用度自己也跌**，光是提问下降不算。

**3. 初始假设被回测证伪。** V1 把"成熟"定义成采用度未来 3 月波动在 ±15% 内，结果判"成熟"后采用度中位数仍 +23%——成熟期采用度还在涨，只是增速放缓。V1 融合命中率只有 27.3%，和单信号打平。按数据修正为 V2（成熟 = 温和增长但不暴跌）后，融合 50.0% vs 单信号 36.4%。V1 结果保留在报告里做对照，**没有偷偷删掉难看的数字**。

## 回测方法（怎么保证不是自欺欺人）

- 滚动时间窗：在第 t 月只用 t 及之前的数据判定，再看 t+3 月的真实采用度变化，杜绝未来函数（`extract(..., upto=...)` 强制截断）
- 对照实验：同一批样本上跑单信号 baseline（只看采用度增长率），衡量多信号融合的净收益
- 样本外预测：README 当前的阶段判定带时间戳，半年后可回看验证
- 诚实标注：无 npm 包的技术用 HN 讨论数当采用度代理，结果标 `PROXY`，不混用

**局限（必须说清）**：5 项技术、24 个月、22 个可判定观测点，样本量小；V2 阈值是看过 V1 结果后调的，存在样本内拟合嫌疑。结论是方向性的，不是统计显著。这个局限本身就是研究的一部分。

## 面试可讲的设计点

- 信号角色抽象：模型看 `adoption / pain / attention` 角色，不看平台名；换数据源不用改判定逻辑
- 技术内归一化：千万级下载和个位数提问画在同一张图上用 z-score，而不是粗暴缩放
- 幂等写入：`UNIQUE + INSERT OR REPLACE`，重复采集不攒脏数据
- 注册表模式：加一个数据源只需写采集器并注册，主流程零改动
- 可解释性：每条判定都输出证据链和置信度，不是黑箱打分

## 当前进度

- [x] 项目骨架与配置
- [x] 多源采集器（GitHub / SO / npm / HN）
- [x] SQLite 存储与数据快照
- [x] 特征工程（归一化 / 趋势提取 / 防未来函数）
- [x] 信号融合与阶段判定
- [x] 历史回测验证（含 baseline 对照与 V1-V2 证伪记录）
- [x] Streamlit 看板
- [x] 技术博客

## License

MIT
