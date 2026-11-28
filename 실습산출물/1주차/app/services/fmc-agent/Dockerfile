# syntax=docker/dockerfile:1
# =====================================================================
# fmc-agent 이미지 (W1-P4-04, FMC)
# 출처: 리테일 실습산출물/1주차/app/services/agent-orchestrator/Dockerfile 복사 후 이름만 수정(J-6)
# 빌드 컨텍스트 = 이 폴더
#   cd jang_retail-chatbot/실습산출물/1주차/app/services/fmc-agent
#   docker build -t fmc/fmc-agent:0.0.1 .
# 베이스 이미지는 0주차 versions.lock.md 기준선(python:3.12.16-slim-trixie, R-1).
# uv 설치·잠금 설치 방식은 공식 가이드를 따른다 — https://docs.astral.sh/uv/guides/integration/docker/
#   - uv 바이너리는 버전 고정 이미지에서 복사(ghcr.io/astral-sh/uv:0.13.8 = 로컬 uv 0.13.8 과 동일, 빌드 단계 전용)
#   - `uv sync --locked` : uv.lock 이 pyproject 와 어긋나면 빌드 실패 → 잠금 파일 그대로 설치
# =====================================================================

# ---- 1단계: 의존성 설치 ------------------------------------------------
FROM python:3.12.16-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_DEV=1
WORKDIR /app
# 의존성 레이어(소스 변경 시 재사용) — package=false 라 프로젝트 자체는 설치하지 않는다
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY app/ ./app/

# ---- 2단계: 실행 (비루트) ----------------------------------------------
FROM python:3.12.16-slim-trixie
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build --chown=10001:10001 /app/.venv /app/.venv
COPY --from=build --chown=10001:10001 /app/app /app/app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
# 비밀(LITELLM_MASTER_KEY·FMC_RO_PASSWORD)은 K8s Secret → 환경 변수로만 받는다(R-3). 여기서 ENV 로 넣지 않는다.
# NL2SQL 카탈로그는 app/agents/nl2sql/schema_catalog.json 으로 이미지에 들어간다(정본과 같음 — 테스트가 대조).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
