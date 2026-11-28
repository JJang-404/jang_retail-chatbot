# syntax=docker/dockerfile:1
# =====================================================================
# fmc-tracer 이미지 (W1-P4-01) — Bronze 멱등 적재(load_job) · 트레이서 재생(cli)
# 출처(J-6): 코드는 산출물/services/fmc-tracer 복사본(+ load_job.py). Dockerfile 형식은 리테일
#   실습산출물/1주차/app/services/retrieval-service/Dockerfile(uv 2단계·비루트)을 따랐다.
# 빌드(컨텍스트 = 이 폴더):
#   docker build --platform linux/arm64 -t fmc/fmc-tracer:0.1.0 app/services/fmc-tracer
# 접속: FMC_PG_DSN(비밀번호 없는 DSN) + PGPASSWORD(K8s Secret → 환경 변수). 이미지에 비밀을 넣지 않는다(R-3).
# =====================================================================
FROM python:3.12.16-slim-trixie AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
RUN pip install --no-cache-dir uv==0.13.8
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12.16-slim-trixie
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build --chown=10001:10001 /app/.venv /app/.venv
COPY --chown=10001:10001 src/ /app/src/
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
CMD ["python", "-m", "fmc_tracer.load_job", "--sim-out", "/work/sim", "--run-id", "fmc-load", "--passes", "2"]
