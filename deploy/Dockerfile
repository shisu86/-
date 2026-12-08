# AI 微服务镜像：API 与 Worker 共用，通过 command 区分角色。
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 扫描件 OCR / 本地向量化依赖体积大，按需通过构建参数安装：
#   docker build --build-arg EXTRAS=local,ocr ...
ARG EXTRAS=""

COPY pyproject.toml README.md ./
COPY app ./app
# EXTRAS 为空时不能拼成 ".[]"，pip 会当成非法依赖；空值与有值分开处理
RUN if [ -n "${EXTRAS}" ]; then \
        pip install ".[${EXTRAS}]"; \
    else \
        pip install .; \
    fi

# 非 root 运行，降低容器逃逸风险
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
