"""npm 采集器：包下载量（真实采用度的最佳代理指标）。

npm downloads API 免费、无需 key、支持历史区间查询。
文档：https://github.com/npm/registry/blob/master/docs/download-counts.md
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from config.settings import HISTORY_MONTHS
from collector.base import BaseCollector, CollectResult

logger = logging.getLogger(__name__)

API = "https://api.npmjs.org/downloads"


class NpmCollector(BaseCollector):
    source_name = "npm"

    def collect(self, tech: Dict[str, Any]) -> CollectResult:
        """采集最近一周下载量。"""
        result = self._base_result(tech)
        package = tech.get("npm")
        if not package:
            result.error = "未配置 npm 包名"
            return result

        try:
            resp = self.get(f"{API}/point/last-week/{package}")
            data = resp.json()
            result.attempts += 1

            if "error" in data:
                raise RuntimeError(data["error"])

            result.data = {
                "downloads_week": data.get("downloads"),
                "package": package,
                "start": data.get("start"),
                "end": data.get("end"),
            }
            result.success = True
            logger.info(
                f"[npm] {tech['name']}: "
                f"{result.data['downloads_week']} 次/周"
            )

        except Exception as e:
            result.error = str(e)
            logger.error(f"[npm] {tech['name']} 采集失败: {e}")

        return result

    def collect_history(self, tech: Dict[str, Any],
                        months: int = HISTORY_MONTHS) -> List[Dict[str, Any]]:
        """按月回填下载量。npm 支持区间查询，一次拿一整月。"""
        package = tech.get("npm")
        if not package:
            return []

        series = []
        now = datetime.now(timezone.utc)

        for i in range(months, 0, -1):
            end = now - timedelta(days=30 * (i - 1))
            start = end - timedelta(days=30)
            start_s = start.strftime("%Y-%m-%d")
            end_s = end.strftime("%Y-%m-%d")

            try:
                resp = self.get(f"{API}/range/{start_s}:{end_s}/{package}")
                data = resp.json()
                downloads = data.get("downloads", [])

                # 区间接口返回每日数组，求和得到月总量
                total = sum(d.get("downloads", 0) for d in downloads)
                series.append({
                    "tech": tech["name"],
                    "source": self.source_name,
                    "metric": "downloads",
                    "period": start.strftime("%Y-%m"),
                    "value": total,
                    "collected_at": datetime.now(timezone.utc).isoformat(),
                })
            except Exception as e:
                logger.warning(f"[npm] 历史 {package} {start_s} 异常: {e}")

        logger.info(f"[npm] {tech['name']} 回填 {len(series)} 个月")
        return series
