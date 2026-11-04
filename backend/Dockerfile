# syntax=docker/dockerfile:1.7
# Qurylys backend image (api, worker, beat, migrate share it; only the command differs).
#
#   docker build -f backend/Dockerfile -t qurylys-backend backend
#   docker build -f backend/Dockerfile --build-arg TORCH_VARIANT=gpu -t qurylys-backend:gpu backend
#
# TORCH_VARIANT=cpu (default): CPU-only torch wheel instead of the CUDA build + nvidia-* wheels
# (several GB) that uv.lock resolves on Linux. TORCH_VARIANT=gpu keeps the lock's CUDA build
# (needs the NVIDIA container runtime on the host; see docs/DEPLOY.md "GPU variant").
ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv
ARG TORCH_VARIANT=cpu
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY pyproject.toml uv.lock ./
# Layer 1: third-party dependencies only (cached until uv.lock / pyproject change).
RUN --mount=type=cache,target=/root/.cache/uv \
    skip=""; \
    if [ "$TORCH_VARIANT" = "cpu" ]; then \
      skip=$(grep -oE '^name = "(nvidia-[^"]+|triton|torch|cuda-[^"]+)"' uv.lock | cut -d'"' -f2 | sort -u | sed 's/^/--no-install-package /' | tr '\n' ' '); \
    fi; \
    uv sync --frozen --no-dev --no-install-project $skip
# CPU torch pinned to the version recorded in uv.lock (the PyTorch index path is not hash-checked).
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$TORCH_VARIANT" = "cpu" ]; then \
      v=$(grep -A1 '^name = "torch"$' uv.lock | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1); \
      uv pip install --no-deps "torch==${v}" --index-url https://download.pytorch.org/whl/cpu; \
    fi

# Layer 2: the project itself.
COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src
COPY scripts ./scripts
RUN --mount=type=cache,target=/root/.cache/uv \
    skip=""; \
    if [ "$TORCH_VARIANT" = "cpu" ]; then \
      skip=$(grep -oE '^name = "(nvidia-[^"]+|triton|torch|cuda-[^"]+)"' uv.lock | cut -d'"' -f2 | sort -u | sed 's/^/--no-install-package /' | tr '\n' ' '); \
    fi; \
    uv sync --frozen --no-dev --inexact $skip

FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime
# Tesseract with Russian + Kazakh data (OCR); libgomp for torch/numpy.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus tesseract-ocr-kaz tesseract-ocr-eng libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 qurylys \
 && useradd --system --uid 10001 --gid 10001 --home-dir /home/qurylys --create-home qurylys \
 && mkdir -p /data/storage /data/hf /var/norms /var/research_exports && chown -R qurylys:qurylys /data /var/norms /var/research_exports
COPY --from=builder --chown=qurylys:qurylys /app /app
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    QURYLYS_ENV=prod \
    QURYLYS_STORAGE_ROOT=/data/storage \
    QURYLYS_TESSDATA_DIR=/usr/share/tesseract-ocr/5/tessdata \
    HF_HOME=/data/hf
USER qurylys
EXPOSE 8000
# API-only check. Worker/beat/migrate/norms services override or disable it in docker-compose.prod.yml
# (workers use a Redis heartbeat-key check).
# /var/norms: scripts/fetch_norms.py + build_index.py resolve "<repo>/var/norms" from /app/scripts => /var/norms.
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status==200 else 1)"
CMD ["uvicorn", "qurylys.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
