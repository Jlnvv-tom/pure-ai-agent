# ===== 阶段 1: 构建依赖 =====
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

# 仅在依赖变化时重新安装
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt

# ===== 阶段 2: 运行时 =====
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_ENV=production

# 创建非 root 用户
RUN groupadd -r app && useradd -r -g app -d /app app

WORKDIR /app

# 拷贝虚拟环境
COPY --from=builder /opt/venv /opt/venv

# 拷贝应用代码
COPY --chown=app:app app ./app

USER app

EXPOSE 8000

# 通过 docker-compose 注入环境变量；uvicorn 监听 0.0.0.0:8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
