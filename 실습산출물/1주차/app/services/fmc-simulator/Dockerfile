# syntax=docker/dockerfile:1
# =====================================================================
# fmc-simulator 이미지 (W1-P4-01) — 계약 v0.2 가상 설비 데이터 생성 + 계약 검사(fmc-validate)
# 출처(J-6): 코드는 산출물/services/fmc-simulator 복사본. Dockerfile 형식은 리테일
#   실습산출물/1주차/app/services/retrieval-service/Dockerfile(uv 2단계·비루트)을 따랐다.
# 빌드(컨텍스트 = 이 폴더):
#   docker build --platform linux/arm64 -t fmc/fmc-simulator:0.1.0 app/services/fmc-simulator
# 적재: k3d image import (app/scripts/cluster-up.sh 가 한다)
# 베이스 이미지는 0주차 versions.lock.md 기준선(R-1). 의존성은 uv.lock 그대로(--frozen).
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
COPY --chown=10001:10001 contract/ /app/contract/
COPY --chown=10001:10001 config/ /app/config/
# 패키지를 설치하지 않고 src 를 경로에 둔다 → contract.py 의 기본 계약 경로(parents[2]/contract)가 /app/contract 가 된다.
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    FMC_SCHEMA_PATH=/app/contract/schema.yaml
USER 10001:10001
# 기본 동작: 샘플 설정으로 생성 → 같은 폴더를 계약 검사. 출력 폴더는 Job 이 emptyDir 로 준다.
CMD ["sh", "-c", "python -m fmc_simulator.cli --config /app/config/sample.yaml --out /work/sim && python -m fmc_simulator.validate /work/sim"]
