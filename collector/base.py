"""采集器基类。

统一处理：限流、重试、超时、日志、失败记录。
子类只需实现 collect() 和 collect_history()，专注各自的 API 细节。
"""
import time
import logging
import requests
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from config.settings import REQUEST_TIMEOUT, MAX_RETRIES, RETRY_BACKOFF

logger = logging.getLogger(__name__)


def month_windows(months: int, now=None) -> list:
    """生成最近 months 个完整自然月的窗口，从旧到新。

    返回 [(start, end, period_str), ...]，start 为月初 00:00 UTC，
    end 为次月月初 00:00 UTC（左闭右开），period_str 形如 "2024-03"。

    为什么不用 30 天滚动：30 天 ≠ 自然月，60 个月会累积漂移近一个月，
    period 会跨月错位。回测依赖 period 严格对应自然月，必须用自然月边界。
    """
    if now is None:
        now = datetime.now(timezone.utc)

    # 往前退 months 个月，得到起始年月
    year, month = now.year, now.month
    for _ in range(months):
        month -= 1
        if month == 0:
            year, month = year - 1, 12

    # 按自然月顺序生成（从 months 个月前到当前月）
    windows = []
    y, m = year, month
    for _ in range(months):
        start = datetime(y, m, 1, tzinfo=timezone.utc)
        if m == 12:
            end = datetime(y + 1, 1, 1, tzinfo=timezone.utc)
            y, m = y + 1, 1
        else:
            end = datetime(y, m + 1, 1, tzinfo=timezone.utc)
            m += 1
        windows.append((start, end, start.strftime("%Y-%m")))
    return windows


@dataclass
class CollectResult:
    """一次采集的结果。

    success   是否成功
    data      采集到的指标 dict
    error     失败原因
    attempts  实际请求次数（体现重试过程，留痕用）
    collected_at 采集时间戳
    """
    success: bool
    source: str
    tech: str
    data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    attempts: int = 0
    collected_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class BaseCollector(ABC):
    """所有平台采集器的父类。"""

    source_name = "base"

    def __init__(self, interval: float = 1.0):
        self.interval = interval          # 每次请求后的最小间隔，防限流
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "TechTrendRadar/1.0 (research project)",
            "Accept": "application/json",
        })
        self._last_request = 0.0

    def _throttle(self):
        """请求间节流：距上次请求不足 interval 就 sleep。"""
        elapsed = time.time() - self._last_request
        if elapsed < self.interval:
            time.sleep(self.interval - elapsed)
        self._last_request = time.time()

    def get(self, url: str, params: Optional[Dict] = None,
            extra_headers: Optional[Dict] = None) -> requests.Response:
        """带节流 + 指数退避重试的 GET。

        限流(429)和 5xx 才重试；4xx 其它错误直接放弃，避免无意义重试。
        """
        headers = extra_headers or {}
        last_error = None

        for attempt in range(1, MAX_RETRIES + 1):
            self._throttle()
            try:
                resp = self.session.get(
                    url, params=params, headers=headers, timeout=REQUEST_TIMEOUT
                )
                if resp.status_code == 200:
                    return resp
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_error = f"HTTP {resp.status_code}"
                    logger.warning(
                        f"[{self.source_name}] {last_error}, "
                        f"第 {attempt}/{MAX_RETRIES} 次重试"
                    )
                    if attempt < MAX_RETRIES:
                        time.sleep(RETRY_BACKOFF ** attempt)
                        continue
                else:
                    # 4xx 且非 429：参数或资源问题，不重试
                    raise requests.HTTPError(
                        f"HTTP {resp.status_code}: {resp.text[:200]}"
                    )
            except requests.RequestException as e:
                last_error = str(e)
                logger.warning(
                    f"[{self.source_name}] 请求异常 {last_error}, "
                    f"第 {attempt}/{MAX_RETRIES} 次重试"
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_BACKOFF ** attempt)
                    continue

        raise RuntimeError(f"请求最终失败：{last_error}")

    @abstractmethod
    def collect(self, tech: Dict[str, Any]) -> CollectResult:
        """采集某技术当前的快照指标。"""
        pass

    def collect_history(self, tech: Dict[str, Any],
                        months: int = 24) -> List[Dict[str, Any]]:
        """采集历史时间序列（回测用）。

        默认不支持，支持的子类覆写此方法。
        """
        logger.info(f"[{self.source_name}] 不支持历史回填，跳过 {tech['name']}")
        return []

    def _base_result(self, tech: Dict[str, Any]) -> CollectResult:
        """构造一个基础的 CollectResult，子类填充 data 即可。"""
        return CollectResult(
            success=False,
            source=self.source_name,
            tech=tech.get("name", "unknown"),
        )
