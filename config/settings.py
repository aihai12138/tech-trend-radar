"""全局配置：从 .env 读取，提供默认值。"""
import os
from pathlib import Path
from dotenv import load_dotenv

# 项目根目录（本文件的上两级）
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "trends.db"

# 加载 .env
load_dotenv(ROOT_DIR / ".env")

# API 凭证
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
STACKOVERFLOW_KEY = os.getenv("STACKOVERFLOW_KEY", "").strip()

# 采集行为
COLLECT_INTERVAL = float(os.getenv("COLLECT_INTERVAL", "1.0"))
HISTORY_MONTHS = int(os.getenv("HISTORY_MONTHS", "24"))

# 请求超时与重试
REQUEST_TIMEOUT = 20          # 单次请求超时（秒）
MAX_RETRIES = 3               # 失败重试次数
RETRY_BACKOFF = 2.0           # 重试退避基数（秒），指数增长

# 追溯的技术配置文件
TECH_CONFIG = ROOT_DIR / "config" / "technologies.yaml"

# 确保数据目录存在
DATA_DIR.mkdir(parents=True, exist_ok=True)
