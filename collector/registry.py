"""采集器注册表：统一管理所有平台采集器。

新增一个平台只需：写采集器类 → 在这里 register 一次。
主流程完全不用改，这是可扩展性的体现。
"""
import logging
from typing import Dict, List, Type

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from collector.base import BaseCollector, CollectResult
from collector.github import GitHubCollector
from collector.stackoverflow import StackOverflowCollector
from collector.npm import NpmCollector
from collector.hackernews import HackerNewsCollector

logger = logging.getLogger(__name__)

# 所有可用采集器类
BUILTIN_COLLECTORS: List[Type[BaseCollector]] = [
    GitHubCollector,
    StackOverflowCollector,
    NpmCollector,
    HackerNewsCollector,
]


class CollectorRegistry:
    """采集器注册与调度中心。"""

    def __init__(self, interval: float = 1.0, sources=None):
        self._collectors: Dict[str, BaseCollector] = {}
        for cls in BUILTIN_COLLECTORS:
            if sources and cls.source_name not in sources:
                continue
            self.register(cls(interval=interval))

    def register(self, collector: BaseCollector):
        """注册一个采集器；同 source_name 覆盖。"""
        self._collectors[collector.source_name] = collector
        logger.debug(f"注册采集器: {collector.source_name}")

    def get(self, name: str) -> BaseCollector:
        return self._collectors[name]

    def all(self) -> List[BaseCollector]:
        return list(self._collectors.values())

    def collect_all(self, tech: Dict) -> List[CollectResult]:
        """对一项技术，跑所有采集器。"""
        results = []
        for collector in self.all():
            result = collector.collect(tech)
            # 没配置标识符不算失败，是"该平台不适用"
            if result.error and "未配置" in result.error:
                logger.debug(
                    f"[{collector.source_name}] {tech['name']} 无标识符，跳过"
                )
                continue
            results.append(result)
        return results

    def collect_history_all(self, tech: Dict, months: int) -> List[Dict]:
        """对一项技术，跑所有采集器的历史回填。"""
        series = []
        for collector in self.all():
            series.extend(collector.collect_history(tech, months))
        return series
