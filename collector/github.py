"""GitHub 采集器：star / fork / open issues / 贡献者数。

GitHub REST API 文档：https://docs.github.com/en/rest
"""
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from config.settings import GITHUB_TOKEN, HISTORY_MONTHS
from collector.base import BaseCollector, CollectResult

logger = logging.getLogger(__name__)

API = "https://api.github.com"


class GitHubCollector(BaseCollector):
    source_name = "github"

    def __init__(self, interval: float = 1.0):
        super().__init__(interval)
        if GITHUB_TOKEN:
            self.session.headers.update({
                "Authorization": f"Bearer {GITHUB_TOKEN}"
            })
            logger.info("GitHub 使用 token 认证（限流 5000/h）")
        else:
            logger.warning("GitHub 无 token（限流 60/h），建议配置 GITHUB_TOKEN")

    def collect(self, tech: Dict[str, Any]) -> CollectResult:
        result = self._base_result(tech)
        repo = tech.get("github")
        if not repo:
            result.error = "未配置 GitHub 标识符"
            return result

        try:
            # 1. 仓库核心指标
            resp = self.get(f"{API}/repos/{repo}")
            data = resp.json()
            result.attempts += 1

            # 2. 贡献者数（per_page=1 + Link 头里的 last 页号）
            #    这是省请求的技巧：不拉全部贡献者，只读分页信息
            contributors = self._contributor_count(repo)
            result.attempts += 1

            result.data = {
                "stars": data.get("stargazers_count"),
                "forks": data.get("forks_count"),
                "open_issues": data.get("open_issues_count"),
                "watchers": data.get("subscribers_count"),
                "contributors": contributors,
                "language": data.get("language"),
                "repo_created_at": data.get("created_at"),
                "pushed_at": data.get("pushed_at"),
            }
            result.success = True
            logger.info(f"[github] {tech['name']}: {result.data['stars']} stars")

        except Exception as e:
            result.error = str(e)
            logger.error(f"[github] {tech['name']} 采集失败: {e}")

        return result

    def _contributor_count(self, repo: str) -> int:
        """通过 Link 响应头拿到贡献者总数，只发一次请求。"""
        try:
            resp = self.get(
                f"{API}/repos/{repo}/contributors",
                params={"per_page": 1, "anon": "true"},
            )
            link = resp.headers.get("Link", "")
            if 'rel="last"' in link:
                # 形如 <...?page=42>; rel="last"
                for part in link.split(","):
                    if 'rel="last"' in part:
                        url_part = part.split(";")[0]
                        page = url_part.split("page=")[-1].strip("> ")
                        return int(page)
            # 没有 last 页说明贡献者很少，数一下返回的数量
            return len(resp.json())
        except Exception as e:
            logger.warning(f"[github] {repo} 贡献者数获取失败: {e}")
            return -1

    def collect_history(self, tech: Dict[str, Any],
                        months: int = HISTORY_MONTHS) -> List[Dict[str, Any]]:
        """历史 star 增长无法直接查（GitHub 不提供历史 star 快照 API）。

        替代方案：用 stargazers 接口按时间分页采样。
        这里返回空，历史回填主要依赖 npm / SO 的历史接口。
        """
        logger.info(f"[github] star 历史不可直接获取，{tech['name']} 跳过")
        return []
