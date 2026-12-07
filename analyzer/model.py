"""信号融合与生命周期阶段判定（规则版，可解释优先）。

为什么不用机器学习：24 个月 × 10 项技术的数据量，训不出可信的模型。
先做一套**每条判定都能说出理由**的规则，再用回测去校准阈值——
这是小样本研究该走的路，也是面试官追问时你能一条条讲清楚的东西。

五阶段：萌芽 → 早期 → 爆发 → 成熟 → 衰退

判定依赖三个维度：
- momentum（动能）：加权平均的对数增长率，权重体现"采用度比讨论声量更硬"
- consensus（一致性）：三个信号方向是否一致，一致才敢下结论
- scale（位置）：采用度在自身历史中的位置，区分"刚起步的高增长"和"成熟期的高增长"
"""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzer.features import TechFeatures, extract

logger = logging.getLogger(__name__)

# 信号权重：采用度最硬（真金白银下载），痛点次之，讨论声量最易被营销带动
ROLE_WEIGHTS = {
    "adoption": 0.50,
    "pain": 0.20,
    "attention": 0.30,
}

# 判定阈值。集中放这里，回测时统一调参——避免阈值散落在代码各处。
TH = {
    "growth_deadzone": 0.01,   # 增长率绝对值小于此值视为"持平"
    "decline_momentum": -0.05, # 月均增长低于此值算衰退动能
    "decline_long_trend": 0.0,  # V3：近 12 月采用度必须也在跌，才确认衰退
    "breakout_momentum": 0.08, # 爆发期动能门槛
    "breakout_adoption": 0.05, # 爆发必须采用度自己也涨（防止纯炒作）
    "emerging_scale": -0.40,   # 规模低于自身历史均值很多 = 萌芽
    "mature_momentum": 0.03,   # 动能接近 0 = 平稳
    "mature_scale": 0.30,      # 且规模在历史高位 = 成熟
}

STAGES = {
    "emerging": "萌芽",
    "early": "早期",
    "breakout": "爆发",
    "mature": "成熟",
    "declining": "衰退",
}


@dataclass
class StageVerdict:
    """判定结果。evidence 是给人看的证据链，不是装饰。"""
    tech: str
    upto: Optional[str]
    stage: str                          # 英文 key
    stage_zh: str
    confidence: float                   # 0~1
    momentum: float
    consensus: float
    scale: float
    available_roles: List[str]
    evidence: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"{self.tech} @{self.upto or '最新'}: {self.stage_zh} "
            f"(置信度 {self.confidence:.0%}, 动能 {self.momentum:+.1%}, "
            f"一致度 {self.consensus:.0%})"
        )


def _sign_growth(g: Optional[float]) -> int:
    """把增长率转成方向：涨 +1 / 跌 -1 / 平 0。"""
    if g is None:
        return 0
    if g > TH["growth_deadzone"]:
        return 1
    if g < -TH["growth_deadzone"]:
        return -1
    return 0


def _long_decline(role_data: Dict, th: Dict) -> bool:
    """衰退需要长期趋势确认，避免把短期回调误判为技术凉了。

    采用度有 12 个月数据时看它的长期变化；数据不够时退回社区热度。
    两者都没有则不确认衰退（宁可漏判，不可误判）。
    """
    for role in ("adoption", "attention"):
        sf = role_data.get(role)
        if sf and sf.long_trend is not None:
            return sf.long_trend <= th["decline_long_trend"]
    return False


def judge(features: TechFeatures) -> StageVerdict:
    """对一项技术的特征快照做阶段判定。"""
    available = features.available_roles
    role_data = {r: features.signal(r) for r in available}

    # --- 动能：加权平均，权重按可用信号重新归一化 ---
    weight_sum = sum(ROLE_WEIGHTS[r] for r in available)
    if weight_sum > 0:
        momentum = sum(
            ROLE_WEIGHTS[r] * (role_data[r].growth or 0.0) for r in available
        ) / weight_sum
    else:
        momentum = 0.0

    # --- 一致度：方向相同的信号占比；全平视为 1（没有分歧） ---
    directions = [_sign_growth(role_data[r].growth) for r in available]
    nonzero = [d for d in directions if d != 0]
    if not nonzero:
        consensus = 1.0
    else:
        consensus = sum(1 for d in nonzero if d == nonzero[0]) / len(nonzero)

    # --- 规模位置：采用度优先，没有则退回讨论声量 ---
    for r in ("adoption", "attention", "pain"):
        if r in role_data and role_data[r].level_z is not None:
            scale = role_data[r].level_z
            scale_role = r
            break
    else:
        scale, scale_role = 0.0, "none"

    # 安全取增长率：信号缺失时返回 None，而不是 AttributeError
    def g_of(role: str) -> Optional[float]:
        sf = role_data.get(role)
        return sf.growth if sf else None

    evidence: List[str] = []
    warnings: List[str] = []

    # 证据链：每个可用信号都写一句带数字的话
    role_zh = {"adoption": "采用度", "pain": "采用痛点", "attention": "社区热度"}
    for r in ("adoption", "pain", "attention"):
        sf = role_data.get(r)
        if not sf:
            continue
        g = sf.growth
        if g is None:
            evidence.append(f"{role_zh[r]}：数据点不足，无法算增长率")
        else:
            long_part = (f"，近12月 {sf.long_trend:+.0%}"
                         if sf.long_trend is not None else "")
            evidence.append(
                f"{role_zh[r]}：近3月月均增长 {g:+.1%}{long_part}"
                f"（当前值 {sf.level:,.0f}，历史位置 {sf.level_z:+.1f}σ）"
            )

    if len(available) < 2:
        warnings.append(f"只有 {len(available)} 个信号可用，判定可靠性低")
    if "adoption" not in available:
        warnings.append("缺少采用度信号（npm/PyPI），结论只能当参考")

    # --- 规则判定：顺序即优先级 ---
    if not available:
        stage = "early"
        evidence.append("无任何可用信号，给默认判定")
    elif (momentum <= TH["decline_momentum"]
          and consensus >= 0.5
          and (g_of("adoption") or 0.0) <= TH["decline_momentum"]
          and _long_decline(role_data, TH)):
        # V3 修正：V2 只要求"采用度近 3 月下跌"，回测发现 5 个衰退判定里
        # 4 个的近 12 月采用度其实在涨（+18% ~ +148%），是高速增长中的回调。
        # 现在额外要求长期趋势也在下行，才算真衰退。
        stage = "declining"
        evidence.append(
            f"信号下行且采用度短期与长期同步下跌"
            f"（动能 {momentum:+.1%}），判定衰退"
        )
    elif (momentum >= TH["breakout_momentum"]
          and (g_of("adoption") or 0.0) >= TH["breakout_adoption"]
          and consensus >= 0.66):
        stage = "breakout"
        evidence.append("采用度与热度同步上涨且方向一致，判定爆发")
    elif (scale <= TH["emerging_scale"]
          and (g_of("attention") or 0.0) > TH["breakout_adoption"]):
        stage = "emerging"
        evidence.append("规模仍在历史低位但讨论先热起来，判定萌芽")
    elif abs(momentum) < TH["mature_momentum"] and scale >= TH["mature_scale"]:
        stage = "mature"
        evidence.append("增长已趋平但规模处于历史高位，判定成熟")
    else:
        stage = "early"
        evidence.append("有增长但未达爆发门槛，或信号存在分歧，判定早期")

    # --- 置信度：信号越全、方向越一致、动能越明确，越可信 ---
    completeness = len(available) / 3.0
    strength = min(1.0, abs(momentum) / 0.10)
    confidence = 0.30 + 0.25 * consensus + 0.20 * completeness + 0.25 * strength
    if warnings:
        confidence -= 0.10 * len(warnings)
    confidence = max(0.20, min(0.95, confidence))

    if scale_role == "none":
        evidence.append("规模信号缺失，位置维度按 0 处理")

    return StageVerdict(
        tech=features.tech,
        upto=features.upto,
        stage=stage,
        stage_zh=STAGES[stage],
        confidence=round(confidence, 3),
        momentum=round(momentum, 4),
        consensus=round(consensus, 3),
        scale=round(scale, 3),
        available_roles=available,
        evidence=evidence,
        warnings=warnings,
    )


def judge_all(matrix: Dict, upto: Optional[str] = None) -> List[StageVerdict]:
    """对数据集里所有技术做判定。"""
    verdicts = []
    for tech in sorted(matrix.keys()):
        try:
            verdicts.append(judge(extract(matrix, tech, upto=upto)))
        except Exception as e:
            logger.warning(f"判定 {tech} 失败: {e}")
    return verdicts
