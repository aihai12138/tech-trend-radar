"""采集入口脚本。

用法：
    python run_collector.py              # 采集当前快照
    python run_collector.py --history    # 回填历史数据（回测用）
    python run_collector.py --only Vue   # 只采集指定技术（调试用）
"""
import argparse
import logging
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config.settings import (
    ROOT_DIR, TECH_CONFIG, COLLECT_INTERVAL, HISTORY_MONTHS
)
from collector.registry import CollectorRegistry
from storage.database import Database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("collector")


def load_technologies() -> list:
    """加载技术配置。"""
    with open(TECH_CONFIG, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    return config.get("technologies", [])


def main():
    parser = argparse.ArgumentParser(description="技术趋势雷达 - 数据采集")
    parser.add_argument(
        "--history", action="store_true", help="回填历史数据（回测用）"
    )
    parser.add_argument("--only", type=str, help="只采集指定技术名（调试用）")
    parser.add_argument(
        "--sources", type=str,
        help="只采集指定数据源，逗号分隔（如 npm,hackernews）"
    )
    parser.add_argument(
        "--max-months", type=int,
        help="限制历史回填月数（配额受限时用），覆盖配置默认值"
    )
    args = parser.parse_args()

    history_months = args.max_months or HISTORY_MONTHS

    sources = [s.strip() for s in args.sources.split(",")] if args.sources else None

    techs = load_technologies()
    if args.only:
        techs = [t for t in techs if t["name"].lower() == args.only.lower()]
        if not techs:
            logger.error(f"找不到技术: {args.only}")
            sys.exit(1)

    logger.info(f"开始采集 {len(techs)} 项技术")

    registry = CollectorRegistry(interval=COLLECT_INTERVAL, sources=sources)
    if sources:
        logger.info(f"限定数据源: {', '.join(registry._collectors.keys())}")
    db = Database()

    success_count = 0
    fail_count = 0

    for tech in techs:
        logger.info(f"--- {tech['name']} ({tech['category']}) ---")

        if args.history:
            # 历史回填
            series = registry.collect_history_all(tech, history_months)
            db.save_history(series)
            logger.info(f"{tech['name']}: 回填 {len(series)} 条历史记录")
        else:
            # 当前快照
            results = registry.collect_all(tech)
            for result in results:
                db.save_result(result, tech["category"])
                if result.success:
                    success_count += 1
                    logger.info(
                        f"  ✓ {result.source}: 成功 "
                        f"({result.attempts} 次请求)"
                    )
                else:
                    fail_count += 1
                    logger.warning(f"  ✗ {result.source}: {result.error}")

    stats = db.stats()
    logger.info("=" * 50)
    logger.info(f"采集完成: 成功 {success_count}, 失败 {fail_count}")
    logger.info(
        f"数据库: {stats['snapshots']} 条快照, "
        f"{stats['history']} 条历史, "
        f"{stats['technologies']} 项技术"
    )
    logger.info(f"数据文件: {ROOT_DIR / 'data' / 'trends.db'}")


if __name__ == "__main__":
    main()
