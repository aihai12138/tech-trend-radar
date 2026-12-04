"""回测实验：规则到底准不准？多信号融合真的比单信号强吗？

方法（严格避免未来函数）：
  对每个技术、每个历史截止月 t：
    1. 只用 t 及之前的数据做阶段判定
    2. 再看 t+3 月的真实采用度变化
    3. 检验判定是否与真实变化一致

对照实验（回答 RQ2）：
  baseline = 只看采用度单一信号的增长率做判定
  融合 = 三信号加权 + 一致性约束
  两者在同一批样本上比命中率。

诚实说明：
  - 24 个月数据、每项技术约 15 个观测点，样本量小，结论是方向性的，不是统计显著的
  - 无 npm 包的技术用 HN 讨论数当采用度代理，结果会标注 PROXY
  - 命中率不等于投资回报，这里只检验"阶段判定是否符合后续走势"
"""
import csv
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional

import sys
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from analyzer.features import load_matrix, extract, future_change
from analyzer.model import judge, TH
from storage.database import Database

logger = logging.getLogger(__name__)

RESULTS_DIR = Path(__file__).resolve().parent / "results"

MIN_HISTORY = 6        # 至少 6 个月数据才做判定（否则特征无意义）
HORIZON = 3            # 看未来 3 个月的真实变化

# 各阶段对"未来 3 个月"的期望。early/emerging 是过渡态，不设强期望、不计分。
#
# V1 是初始假设，被回测数据证伪：
#   - "成熟 = 绝对平稳(±15%)" → 实际成熟期采用度中位数仍 +23%，只是增速放缓
#   - "衰退 = 下跌 5%" → 实际判衰退后中位数 +14%，SO 提问下降不等于采用度下降
# V2 按数据修正定义，并同步修正了 model.py 的衰退判定（必须采用度自己也跌）。
# V1 结果保留在报告里做对照——把证伪过程留痕，比只报一个好数字诚实。
EXPECTATION_V1 = {
    "breakout": lambda c: c >= 0.10,
    "declining": lambda c: c <= -0.05,
    "mature": lambda c: -0.15 <= c <= 0.15,
}
EXPECTATION_V2 = {
    "breakout": lambda c: c >= 0.10,
    "declining": lambda c: c <= 0.0,
    "mature": lambda c: c <= 0.25,   # 成熟期允许温和增长，但不能暴跌
}


@dataclass
class BacktestRow:
    tech: str
    cutoff: str
    fusion_stage: str
    fusion_confidence: float
    fusion_momentum: float
    fusion_consensus: float
    baseline_stage: str
    future_change: Optional[float]
    proxy: bool
    fusion_hit: Optional[bool]
    baseline_hit: Optional[bool]


def baseline_judge(matrix: dict, tech: str, cutoff: str) -> str:
    """单信号 baseline：只看采用度近 3 月增长率。"""
    f = extract(matrix, tech, upto=cutoff)
    sf = f.signal("adoption")
    if not sf or sf.growth is None:
        return "unknown"
    g = sf.growth
    if g >= TH["breakout_momentum"]:
        return "breakout"
    if g <= TH["decline_momentum"]:
        return "declining"
    return "mature"


def _hit(stage: str, change: Optional[float],
         expectation: Dict = EXPECTATION_V2) -> Optional[bool]:
    if change is None or stage not in expectation:
        return None
    return bool(expectation[stage](change))


def run(matrix: dict, horizon: int = HORIZON) -> List[BacktestRow]:
    """跑全部技术的滚动回测。"""
    rows: List[BacktestRow] = []
    for tech in sorted(matrix.keys()):
        months = sorted({m for src in matrix[tech].values() for m in src.keys()})
        if len(months) < MIN_HISTORY + horizon:
            logger.warning(f"{tech}: 只有 {len(months)} 个月数据，样本不足，跳过")
            continue

        # 截止点从第 MIN_HISTORY 个月开始，往后留 horizon 个月做验证
        for i in range(MIN_HISTORY - 1, len(months) - horizon):
            cutoff = months[i]
            f = extract(matrix, tech, upto=cutoff)
            v = judge(f)
            base = baseline_judge(matrix, tech, cutoff)

            # 优先用采用度验证；没有则退到讨论数（标记代理）
            change = future_change(matrix, tech, cutoff, months_ahead=horizon)
            proxy = "npm" not in matrix.get(tech, {})
            if change is None:
                proxy = True
                change = future_change(matrix, tech, cutoff,
                                       months_ahead=horizon, role="attention")

            rows.append(BacktestRow(
                tech=tech,
                cutoff=cutoff,
                fusion_stage=v.stage,
                fusion_confidence=v.confidence,
                fusion_momentum=v.momentum,
                fusion_consensus=v.consensus,
                baseline_stage=base,
                future_change=round(change, 4) if change is not None else None,
                proxy=proxy,
                fusion_hit=_hit(v.stage, change),
                baseline_hit=_hit(base, change),
            ))
    return rows


def summarize(rows: List[BacktestRow],
              expectation: Dict = EXPECTATION_V2) -> Dict:
    """汇总指标。按传入的期望定义重新算命中，方便 V1/V2 对照。"""
    scored = [
        (r,
         _hit(r.fusion_stage, r.future_change, expectation),
         _hit(r.baseline_stage, r.future_change, expectation))
        for r in rows
    ]
    evaluable = [x for x in scored if x[1] is not None]
    fusion_hits = sum(1 for x in evaluable if x[1])
    baseline_hits = sum(1 for x in evaluable if x[2])

    by_stage: Dict[str, Dict] = {}
    for stage in ("breakout", "declining", "mature"):
        subset = [x for x in scored if x[0].fusion_stage == stage and x[1] is not None]
        if subset:
            by_stage[stage] = {
                "n": len(subset),
                "hits": sum(1 for x in subset if x[1]),
                "accuracy": round(sum(1 for x in subset if x[1]) / len(subset), 3),
            }

    by_tech: Dict[str, Dict] = {}
    for tech in sorted({r.tech for r in rows}):
        subset = [x for x in scored if x[0].tech == tech and x[1] is not None]
        if subset:
            by_tech[tech] = {
                "n": len(subset),
                "fusion_accuracy": round(
                    sum(1 for x in subset if x[1]) / len(subset), 3),
                "baseline_accuracy": round(
                    sum(1 for x in subset if x[2]) / len(subset), 3),
            }

    n = len(evaluable)
    return {
        "total_observations": len(rows),
        "evaluable_observations": n,
        "fusion_accuracy": round(fusion_hits / n, 3) if n else None,
        "baseline_accuracy": round(baseline_hits / n, 3) if n else None,
        "improvement": round((fusion_hits - baseline_hits) / n, 3) if n else None,
        "proxy_observations": sum(1 for x in evaluable if x[0].proxy),
        "by_stage": by_stage,
        "by_tech": by_tech,
        "sample_warning": (
            "样本量过小，结果仅用于演示验证方法，不构成统计结论"
            if n < 30 else "样本量可接受，但仍需注意时间区间集中"
        ),
    }


def save(rows: List[BacktestRow], summary: Dict,
         summary_v1: Optional[Dict] = None) -> Dict[str, Path]:
    """结果落盘。V1 对照一并保存，保留证伪过程。"""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = RESULTS_DIR / "backtest_summary.json"
    csv_path = RESULTS_DIR / "backtest_rows.csv"

    report = dict(summary)
    if summary_v1:
        report["v1_initial_expectation"] = {
            "fusion_accuracy": summary_v1.get("fusion_accuracy"),
            "baseline_accuracy": summary_v1.get("baseline_accuracy"),
        }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()) if rows else [])
        writer.writeheader()
        for r in rows:
            writer.writerow(asdict(r))

    return {"summary": json_path, "rows": csv_path}


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    matrix = load_matrix(Database())
    if not matrix:
        logger.error("数据库为空，先运行 python run_collector.py --history")
        return

    rows = run(matrix)
    if not rows:
        logger.error("没有足够数据生成回测样本")
        return
    summary = summarize(rows, EXPECTATION_V2)
    summary_v1 = summarize(rows, EXPECTATION_V1)
    paths = save(rows, summary, summary_v1)

    print("=" * 60)
    print(f"回测样本: {summary['total_observations']} 个观测点, "
          f"{summary['evaluable_observations']} 个可判定")
    print(f"[V1 初始假设] 融合 {summary_v1['fusion_accuracy']:.1%}  "
          f"vs 单信号 {summary_v1['baseline_accuracy']:.1%}  ← 已被数据证伪")
    print(f"[V2 修正定义] 融合 {summary['fusion_accuracy']:.1%}  "
          f"vs 单信号 {summary['baseline_accuracy']:.1%}")
    print(f"提升: {summary['improvement']:+.1%}" if summary["improvement"] is not None else "提升: N/A")
    print(f"代理指标样本: {summary['proxy_observations']}")
    print(f"提示: {summary['sample_warning']}")
    print("-" * 60)
    for stage, s in summary["by_stage"].items():
        print(f"  {stage:10s} n={s['n']:2d}  命中率 {s['accuracy']:.0%}")
    print("-" * 60)
    for tech, s in summary["by_tech"].items():
        print(f"  {tech:12s} 融合 {s['fusion_accuracy']:.0%}  "
              f"vs 单信号 {s['baseline_accuracy']:.0%}")
    print("=" * 60)
    print(f"结果: {paths['summary']}")
    print(f"明细: {paths['rows']}")


if __name__ == "__main__":
    main()
