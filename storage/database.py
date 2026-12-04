"""SQLite 存储层。

两张表：
- snapshots：每次采集的当前快照（带时间戳）
- history：按月回填的历史时间序列（回测用）

设计要点：用 UNIQUE 约束 + INSERT OR REPLACE 保证重复采集不产生脏数据。
"""
import sqlite3
import logging
from pathlib import Path
from typing import Dict, Any, List

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from config.settings import DB_PATH
from collector.base import CollectResult

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_tables()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self):
        with self._connect() as conn:
            conn.executescript("""
                -- 当前快照：技术 × 来源 × 采集日 唯一
                CREATE TABLE IF NOT EXISTS snapshots (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    tech         TEXT NOT NULL,
                    category     TEXT NOT NULL,
                    source       TEXT NOT NULL,
                    metric       TEXT NOT NULL,
                    value        REAL,
                    value_text   TEXT,
                    collected_at TEXT NOT NULL,
                    UNIQUE(tech, source, metric, collected_at)
                );

                -- 历史序列：技术 × 来源 × 月份 唯一
                CREATE TABLE IF NOT EXISTS history (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    tech         TEXT NOT NULL,
                    source       TEXT NOT NULL,
                    metric       TEXT NOT NULL,
                    period       TEXT NOT NULL,
                    value        REAL NOT NULL,
                    collected_at TEXT NOT NULL,
                    UNIQUE(tech, source, metric, period)
                );

                CREATE INDEX IF NOT EXISTS idx_snap_tech ON snapshots(tech);
                CREATE INDEX IF NOT EXISTS idx_hist_tech ON history(tech, period);
            """)
        logger.debug(f"数据库就绪: {self.db_path}")

    def save_result(self, result: CollectResult, category: str):
        """保存一次采集结果（一个 result 里可能有多个指标）。"""
        if not result.success or not result.data:
            return
        with self._connect() as conn:
            for metric, value in result.data.items():
                # 数值型存 value 列，其余（如语言名、日期）存 value_text
                is_num = isinstance(value, (int, float)) and not isinstance(value, bool)
                conn.execute(
                    """INSERT OR REPLACE INTO snapshots
                       (tech, category, source, metric, value, value_text, collected_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        result.tech,
                        category,
                        result.source,
                        metric,
                        value if is_num else None,
                        None if is_num else str(value),
                        result.collected_at,
                    ),
                )

    def save_history(self, series: List[Dict[str, Any]]):
        """批量保存历史序列。"""
        if not series:
            return
        with self._connect() as conn:
            for row in series:
                conn.execute(
                    """INSERT OR REPLACE INTO history
                       (tech, source, metric, period, value, collected_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        row["tech"], row["source"], row["metric"],
                        row["period"], row["value"], row["collected_at"],
                    ),
                )
        logger.info(f"写入历史记录 {len(series)} 条")

    def latest_snapshots(self) -> List[Dict[str, Any]]:
        """读取每项技术每个来源的最新快照（看板用）。"""
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT s.* FROM snapshots s
                JOIN (
                    SELECT tech, source, MAX(collected_at) AS latest
                    FROM snapshots GROUP BY tech, source
                ) m ON s.tech = m.tech AND s.source = m.source
                     AND s.collected_at = m.latest
                ORDER BY s.tech, s.source
            """).fetchall()
            return [dict(r) for r in rows]

    def history_series(self, tech: str = None) -> List[Dict[str, Any]]:
        """读取历史序列，可按技术过滤。"""
        with self._connect() as conn:
            if tech:
                rows = conn.execute(
                    "SELECT * FROM history WHERE tech = ? ORDER BY period", (tech,)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM history ORDER BY tech, period"
                ).fetchall()
            return [dict(r) for r in rows]

    def stats(self) -> Dict[str, int]:
        """数据统计，验证采集是否成功。"""
        with self._connect() as conn:
            return {
                "snapshots": conn.execute(
                    "SELECT COUNT(*) FROM snapshots"
                ).fetchone()[0],
                "history": conn.execute(
                    "SELECT COUNT(*) FROM history"
                ).fetchone()[0],
                "technologies": conn.execute(
                    "SELECT COUNT(DISTINCT tech) FROM snapshots"
                ).fetchone()[0],
            }
