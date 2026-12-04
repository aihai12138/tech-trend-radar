"""Stack Overflow 采集器：按 tag 统计提问量。

提问量是"采用痛点"的代理指标——用的人越多，问的问题越多。
但注意：提问多也可能是文档烂，这是研究里要讨论的混淆因素。

Stack Exchange API：https://api.stackexchange.com/docs
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from config.settings import STACKOVERFLOW_KEY, HISTORY_MONTHS
from collector.base import BaseCollector, CollectResult, month_windows

logger = logging.getLogger(__name__)

API = "https://api.stackexchange.com/2.3"


class StackOverflowCollector(BaseCollector):
    source_name = "stackoverflow"

    def __init__(self, interval: float = 1.0):
        super().__init__(interval)
        self.key = STACKOVERFLOW_KEY

    def _params(self, **kwargs) -> Dict[str, Any]:
        """公共参数：site + key（如有）。"""
        p = {"site": "stackoverflow", **kwargs}
        if self.key:
            p["key"] = self.key
        return p

    def collect(self, tech: Dict[str, Any]) -> CollectResult:
        """采集最近 30 天的提问量。"""
        result = self._base_result(tech)
        tag = tech.get("stackoverflow")
        if not tag:
            result.error = "未配置 Stack Overflow 标签"
            return result

        try:
            # 时间范围：最近 30 天
            to_dt = datetime.now(timezone.utc)
            from_dt = to_dt - timedelta(days=30)

            resp = self.get(
                f"{API}/questions",
                params=self._params(
                    tagged=tag,
                    fromdate=int(from_dt.timestamp()),
                    todate=int(to_dt.timestamp()),
                    pagesize=100,
                    filter="total",   # 只返回 total 字段，省流量
                ),
            )
            data = resp.json()
            result.attempts += 1

            if "error_id" in data:
                raise RuntimeError(
                    f"SO API 错误 {data.get('error_id')}: "
                    f"{data.get('error_message', '')}"
                )

            result.data = {
                "questions_30d": data.get("total", 0),
                "tag": tag,
                "quota_remaining": data.get("quota_remaining"),
            }
            result.success = True
            logger.info(
                f"[stackoverflow] {tech['name']}: "
                f"{result.data['questions_30d']} 问题/30天"
            )

        except Exception as e:
            result.error = str(e)
            logger.error(f"[stackoverflow] {tech['name']} 采集失败: {e}")

        return result

    def collect_history(self, tech: Dict[str, Any],
                        months: int = HISTORY_MONTHS) -> List[Dict[str, Any]]:
        """按月回填历史提问量——这是回测的关键数据源。

        SO API 支持 fromdate/todate，所以能精确拿到过去每个月的提问数。
        """
        tag = tech.get("stackoverflow")
        if not tag:
            return []

        series = []
        # 自然月窗口（30天滚动会在长区间漂移，导致 period 跨月错位）
        for start, end, period in month_windows(months):
            try:
                resp = self.get(
                    f"{API}/questions",
                    params=self._params(
                        tagged=tag,
                        fromdate=int(start.timestamp()),
                        # SO 的 todate 是闭区间，减 1 秒避免跨月重复
                        todate=int(end.timestamp()) - 1,
                        pagesize=100,
                        filter="total",
                    ),
                )
                data = resp.json()
                if "error_id" in data:
                    logger.warning(
                        f"[stackoverflow] 历史 {tag} {period} 失败: "
                        f"{data.get('error_message')}"
                    )
                    # 配额耗尽：停止后续月份，避免无效重试
                    if data.get("error_id") in (403, 429):
                        logger.error(
                            "[stackoverflow] API 配额耗尽，停止历史回填"
                        )
                        break
                    continue

                # 配额预警：剩余不足 10% 时提示（配额每天 300 次重置）
                remaining = data.get("quota_remaining")
                if remaining is not None and remaining <= 30:
                    logger.warning(
                        f"[stackoverflow] 配额仅剩 {remaining} 次，"
                        f"已采 {len(series)} 个月"
                    )

                series.append({
                    "tech": tech["name"],
                    "source": self.source_name,
                    "metric": "questions",
                    "period": period,
                    "value": data.get("total", 0),
                    "collected_at": datetime.now(timezone.utc).isoformat(),
                })
            except Exception as e:
                logger.warning(f"[stackoverflow] 历史 {tag} {period} 异常: {e}")

        logger.info(f"[stackoverflow] {tech['name']} 回填 {len(series)} 个月")
        return series
