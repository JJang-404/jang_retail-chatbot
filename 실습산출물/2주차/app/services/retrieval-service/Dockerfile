# syntax=docker/dockerfile:1
# =====================================================================
# retrieval-service 이미지 (FMC W1-P4-03)
# 출처(J-6): 리테일 실습산출물/1주차/app/services/retrieval-service/Dockerfile 복사 — 이미지 이름·비밀 주석만 바꿈
# 빌드 컨텍스트 = app/ 폴더 (시드 app/data/seed/protocol_corpus.json 을 이미지에 넣어 POST /v1/ingest/seed 가 쓰게 하기 위해)
#   cd jang_retail-chatbot/실습산출물/1주차/app
#   docker build -f services/retrieval-service/Dockerfile -t fmc/retrieval-service:0.1.0 .
# 컨텍스트에 들어갈 파일은 같은 폴더의 Dockerfile.dockerignore 가 정한다
# (Dockerfile 전용 ignore 파일이 컨텍스트 루트 .dockerignore 보다 우선 — https://docs.docker.com/build/concepts/context/)
# 베이스 이미지는 0주차 versions.lock.md 기준선과 같다(R-1). 의존성은 uv.lock 그대로(--frozen) 설치한다.
# =====================================================================

# ---- 1단계: 의존성 설치 (uv, 잠금 파일 고정) ---------------------------
FROM python:3.12.16-slim-trixie AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
RUN pip install --no-cache-dir uv==0.13.8
WORKDIR /app
# 잠금 파일만 먼저 복사 → 소스가 바뀌어도 의존성 레이어 캐시 재사용
COPY services/retrieval-service/pyproject.toml services/retrieval-service/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---- 2단계: 실행 (비루트) ----------------------------------------------
FROM python:3.12.16-slim-trixie
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build --chown=10001:10001 /app/.venv /app/.venv
COPY --chown=10001:10001 services/retrieval-service/retrieval_service/ /app/retrieval_service/
COPY --chown=10001:10001 data/seed/ /app/seed/
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SEED_DIR=/app/seed
# 비밀(LITELLM_MASTER_KEY)은 K8s Secret → 환경 변수로만 받는다(R-3). 여기서 ENV 로 넣지 않는다.
USER 10001:10001
EXPOSE 8001
CMD ["uvicorn", "retrieval_service.main:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
