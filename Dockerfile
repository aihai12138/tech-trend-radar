FROM python:3.11-slim

WORKDIR /app

# 先拷依赖文件，利用 Docker 层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 再拷项目代码
COPY . .

# 数据目录（挂载卷用）
RUN mkdir -p /app/data

# 默认跑一次采集；看板通过 compose 的 command 覆盖
CMD ["python", "run_collector.py"]
