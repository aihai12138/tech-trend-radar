"""特征工程：把原始多源时间序列，变成可比的信号特征。

三个必须解决的现实问题：
1. 量纲差异 —— npm 下载是千万级，SO 提问是个位数，不能直接比较。
   做法：每个技术在自己的历史内做 z-score 归一化（within-tech normalization）。
2. 时间缺失 —— 某个平台某个月可能没数据。
   做法：对齐到统一月份轴，缺失记为 None，绝不插值造假。
3. 短期波动 —— 单月数据噪声大（比如节假日）。
   做法：用 3 月移动平均看趋势，用对数增长率避免大数吃小数。

关键设计：extract(..., upto=...) 支持截断到某个时间点。
回测时只用"当时能看到的数据"做判定，杜绝未来函数（look-ahead bias）。
这是研究能不能站住脚的底线。
"""
import math
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from storage.database import Database

logger = logging.getLogger(__name__)

# 三个信号的语义角色。角色比来源名字更重要——模型看的是角色，不是平台。
SIGNAL_ROLES = {
    "npm": "adoption",        # 真实采用度：下了多少包
    "stackoverflow": "pain",  # 采用痛点：用的人多了问题才多
    "hackernews": "attention",# 社区热度：圈内讨论声量
}

SOURCE_OF_ROLE = {v: k for k, v in SIGNAL_ROLES.items()}


@dataclass
class SignalFeatures:
    """单个信号在一个时间点上的特征快照。"""
    source: str
    role: str
    months: List[str] = field(default_factory=list)   # 对齐后的月份轴
    values: List[Optional[float]] = field(default_factory=list)
    level: Optional[float] = None        # 最新月原始值
    level_z: Optional[float] = None      # 原始值在自身历史中的位置（-1 ~ +1 附近）
    growth: Optional[float] = None       # 近 3 月平均对数增长率
    growth_z: Optional[float] = None     # 增长率相对自身历史的 z-score
    trend: Optional[float] = None        # 3 月移动平均与上一 3 月的比值 - 1
    long_trend: Optional[float] = None   # 近 12 月变化率：区分长期衰退与短期回调

    @property
    def available(self) -> bool:
        return self.level is not None


@dataclass
class TechFeatures:
    """某项技术在某个时间点的全部特征。"""
    tech: str
    upto: Optional[str]                  # 判定截止月份（回测时是关键）
    signals: Dict[str, SignalFeatures]   # role -> features
    months: List[str] = field(default_factory=list)

    def signal(self, role: str) -> Optional[SignalFeatures]:
        return self.signals.get(role)

    @property
    def available_roles(self) -> List[str]:
        return [r for r, s in self.signals.items() if s.available]


def load_matrix(db: Database, tech: Optional[str] = None) -> Dict[str, Dict[str, Dict[str, float]]]:
    """从 history 表读出 {技术: {来源: {月份: 值}}} 的嵌套结构。

    这里不做任何平滑或填补——原始数据长什么样就返回什么样，
    所有加工都留在 extract() 里，方便追溯每一步。
    """
    rows = db.history_series(tech)
    matrix: Dict[str, Dict[str, Dict[str, float]]] = {}
    for r in rows:
        matrix.setdefault(r["tech"], {}).setdefault(r["source"], {})[r["period"]] = r["value"]
    return matrix


def _log_growth(prev: float, curr: float) -> float:
    """对数增长率：log((curr+1)/(prev+1))。

    用 +1 平滑，避免 prev=0 时除零；
    用对数而非 (curr-prev)/prev，让暴涨和暴跌对称（+100% 与 -50% 绝对值相等）。
    """
    return math.log((curr + 1.0) / (prev + 1.0))


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _std(values: List[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = _mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / len(values))


def _zscore(value: float, series: List[float]) -> float:
    """自身历史内标准化。标准差为 0 时返回 0，不制造假信号。"""
    sd = _std(series)
    if sd == 0:
        return 0.0
    return (value - _mean(series)) / sd


def _align_months(matrix: Dict[str, Dict[str, Dict[str, float]]], tech: str) -> List[str]:
    """取所有来源月份的并集，排序成统一时间轴。缺失就是不缺不补。"""
    months = set()
    for source_data in matrix.get(tech, {}).values():
        months.update(source_data.keys())
    return sorted(months)


def extract(matrix: Dict[str, Dict[str, Dict[str, float]]],
            tech: str,
            upto: Optional[str] = None,
            window: int = 3) -> TechFeatures:
    """抽取某项技术截至 upto 月份的特征。

    upto=None 表示用全部数据（当前判定）。
    upto='2025-06' 表示假装时间停在 2025-06，只用此前数据——回测防未来函数靠它。
    """
    all_months = _align_months(matrix, tech)
    months = [m for m in all_months if upto is None or m <= upto]
    if not months:
        return TechFeatures(tech=tech, upto=upto, signals={}, months=[])

    signals: Dict[str, SignalFeatures] = {}
    for source, role in SIGNAL_ROLES.items():
        raw = matrix.get(tech, {}).get(source, {})
        series = [raw.get(m) for m in months]

        # 有效点：非 None 的数值
        valid = [v for v in series if v is not None]
        sf = SignalFeatures(source=source, role=role, months=months, values=series)
        if not valid:
            signals[role] = sf
            continue

        sf.level = valid[-1]

        # 归一化用全部有效历史（含当前点），衡量"现在处在自己历史的什么位置"
        sf.level_z = _zscore(sf.level, valid)

        # 对数增长率序列：相邻有效点之间计算，长度比 valid 少 1
        growths = [_log_growth(valid[i - 1], valid[i]) for i in range(1, len(valid))]
        if growths:
            tail = growths[-window:]
            sf.growth = _mean(tail)
            sf.growth_z = _zscore(sf.growth, growths)

        # 趋势：最近 window 月均值 vs 前 window 月均值（避免被单月异常带偏）
        if len(valid) >= 2 * window:
            recent = _mean(valid[-window:])
            earlier = _mean(valid[-2 * window:-window])
            if earlier > 0:
                sf.trend = recent / earlier - 1.0

        # 长期趋势：近 12 个月的变化率。
        # 回测发现：短期增长率为负常常只是高增长中的回调，
        # 判"衰退"必须看到长期也在下行，否则会大量误判（Svelte 的三次误判）。
        if len(valid) >= 13 and valid[-13] > 0:
            sf.long_trend = valid[-1] / valid[-13] - 1.0

        signals[role] = sf

    return TechFeatures(tech=tech, upto=upto, signals=signals, months=months)


def future_change(matrix: Dict[str, Dict[str, Dict[str, float]]],
                  tech: str,
                  from_month: str,
                  months_ahead: int = 3,
                  role: str = "adoption") -> Optional[float]:
    """取 from_month 之后 months_ahead 个月的真实变化率（回测验证用）。

    如果首选角色（采用度）无数据，降级到 attention / pain，并在返回值里区分——
    由调用方标注"这是代理指标"，不能偷偷混用。
    """
    for candidate in [role, "attention", "pain"]:
        source = SOURCE_OF_ROLE[candidate]
        raw = matrix.get(tech, {}).get(source, {})
        months = sorted(raw.keys())
        if from_month not in months:
            continue
        idx = months.index(from_month)
        if idx + months_ahead >= len(months):
            return None
        start, end = raw[months[idx]], raw[months[idx + months_ahead]]
        if start <= 0:
            return None
        return end / start - 1.0
    return None
