# syntax=docker/dockerfile:1
# =====================================================================
# fmc-data 이미지 (W1-P4-02 C · FC-09)
# 출처(J-6 복사 후 수정): 리테일 실습산출물/1주차/app/services/retrieval-service/Dockerfile
#   수정: 빌드 컨텍스트 = 이 서비스 폴더(시드 불필요), 패키지·포트(8082) 이름만 바꿈
#   cd app/services/fmc-data && docker build -t fmc/fmc-data:0.1.0 .
# 베이스 이미지는 0주차 versions.lock.md 기준선과 같다(R-1). 의존성은 uv.lock 그대로(--frozen).
# 비밀(FMC_PG_DSN 의 비밀번호)은 K8s Secret → 환경 변수로만 받는다(R-3). 여기서 ENV 로 넣지 않는다.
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
COPY --chown=10001:10001 fmc_data/ /app/fmc_data/
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 8082
CMD ["uvicorn", "fmc_data.main:app", "--host", "0.0.0.0", "--port", "8082", "--no-access-log"]
