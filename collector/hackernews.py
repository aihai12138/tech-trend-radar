"""Hacker News 采集器：讨论热度（社区情绪的代理指标）。

用 Algolia 提供的 HN 搜索 API，免费无需 key。
文档：https://hn.algolia.com/api
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from config.settings import HISTORY_MONTHS
from collector.base import BaseCollector, CollectResult

logger = logging.getLogger(__name__)

API = "https://hn.algolia.com/api/v1"


class HackerNewsCollector(BaseCollector):
    source_name = "hackernews"

    def collect(self, tech: Dict[str, Any]) -> CollectResult:
        """采集最近 30 天含关键词的 story 数量。"""
        result = self._base_result(tech)
        query = tech.get("hn_query")
        if not query:
            result.error = "未配置 HN 关键词"
            return result

        try:
            ts_30d_ago = int(
                (datetime.now(timezone.utc) - timedelta(days=30)).timestamp()
            )
            resp = self.get(
                f"{API}/search",
                params={
                    "query": query,
                    "tags": "story",
                    "numericFilters": f"created_at_i>{ts_30d_ago}",
                    "hitsPerPage": 0,   # 只要总数，不要结果
                },
            )
            data = resp.json()
            result.attempts += 1

            result.data = {
                "stories_30d": data.get("nbHits", 0),
                "query": query,
            }
            result.success = True
            logger.info(
                f"[hackernews] {tech['name']}: "
                f"{result.data['stories_30d']} 讨论/30天"
            )

        except Exception as e:
            result.error = str(e)
            logger.error(f"[hackernews] {tech['name']} 采集失败: {e}")

        return result

    def collect_history(self, tech: Dict[str, Any],
                        months: int = HISTORY_MONTHS) -> List[Dict[str, Any]]:
        """按月回填讨论数。"""
        query = tech.get("hn_query")
        if not query:
            return []

        series = []
        now = datetime.now(timezone.utc)

        for i in range(months, 0, -1):
            end = now - timedelta(days=30 * (i - 1))
            start = end - timedelta(days=30)

            try:
                resp = self.get(
                    f"{API}/search",
                    params={
                        "query": query,
                        "tags": "story",
                        "numericFilters": (
                            f"created_at_i>{int(start.timestamp())},"
                            f"created_at_i<{int(end.timestamp())}"
                        ),
                        "hitsPerPage": 0,
                    },
                )
                data = resp.json()
                series.append({
                    "tech": tech["name"],
                    "source": self.source_name,
                    "metric": "stories",
                    "period": start.strftime("%Y-%m"),
                    "value": data.get("nbHits", 0),
                    "collected_at": datetime.now(timezone.utc).isoformat(),
                })
            except Exception as e:
                logger.warning(f"[hackernews] 历史 {query} 第{i}月异常: {e}")

        logger.info(f"[hackernews] {tech['name']} 回填 {len(series)} 个月")
        return series
