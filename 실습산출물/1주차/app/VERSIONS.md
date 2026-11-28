# 1주차 app 의존성 버전 기준선 (FMC)

| 항목 | 내용 |
|---|---|
| 문서 ID | FMC-W1-APP-VERSIONS (프롬프트마다 갱신) |
| 주차·단계 | 1주차 · P3~P4 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 각 서비스 빌드 파일(package.json·package-lock.json 등), 리테일 기준선 [`../../../../실습산출물/1주차/app/VERSIONS.md`](../../../../실습산출물/1주차/app/VERSIONS.md) |
| 상태 | 진행 중 |

> 실제 고정은 각 빌드 파일이 한다(R-1). 이 표는 한눈에 보는 색인이다. 리테일과 같은 버전을 쓰는 것은 "리테일과 같음"으로 적는다.
> 서비스별로 행을 더한다(다른 프롬프트가 같은 파일에 자기 서비스 절을 추가).

## 프런트엔드 (fmc-web) — W1-P3-03

| 구성요소 | 버전 | 비고 |
|---|---|---|
| Node.js | 22.23.5 (`.nvmrc`), engines `>=22.12.0` | 리테일과 같음. 이 PC 로컬 실행은 v26.13.1 |
| vue · vue-router · pinia | 3.5.45 · 5.5.1 · 4.1.0 | 리테일과 같음 |
| vite · @vitejs/plugin-vue | 8.3.8 · 6.0.11 | 리테일과 같음 |
| typescript · vue-tsc · @vue/tsconfig | 6.0.3 · 3.3.14 · 0.9.1 | 리테일과 같음 |
| @types/node | 22.20.5 | 리테일과 같음 |
| @playwright/test | 1.65.1 | 캡처(`npm run capture`). Playwright Chromium 미설치라 설치된 Chrome(channel=chrome, 158.0.8127.88)으로 대체 실행 |
| vitest · @vue/test-utils · jsdom | 5.0.5 · 2.5.1 · 31.0.1 | W1-P4-05에서 추가(리테일 web과 같은 버전). 스트림 파서·칩·SQL 블록·끊김 색 단위 시험 34개 → W1-P3-06 뒤 88개 |
| 그래프(W1-P3-06) | **라이브러리 없음 — 직접 그린 SVG**(Vue 템플릿 + `src/charts/model.ts` 좌표 계산) | 새 의존성 0. 회색·적색 팔레트(청록은 수집 문제만)·글자 13px 이상을 직접 통제, 점마다 `<title>` 사유 툴팁·`data-testid`·계산 색 검사(캡처 commcheck)가 그대로 된다. 기각: uPlot·Chart.js(캔버스라 점 단위 testid·접근성 이름·계산 색 검사가 안 됨, 버전 고정할 의존성 1개 추가) |

## Python 도구

| 구성요소 | 버전 | 쓰는 곳 |
|---|---|---|
| Python | 3.12 (`uv run --no-project --python 3.12`) | `app/tools/*.py` |
| python-pptx | 1.0.2 (`--with python-pptx==1.0.2`) | `app/tools/gen_screen_spec_pptx.py` — 리테일과 같음 |

## retrieval-service — W1-P4-03

| 구성요소 | 버전 | 비고 |
|---|---|---|
| Python · uv | `==3.12.*`(로컬 3.12.16) · 0.13.8 | 리테일과 같음 |
| fastapi · uvicorn · httpx · pydantic | 0.162.7 · 0.54.0 · 0.28.1 · 2.14.3 | 리테일과 같음 |
| elasticsearch(py) · qdrant-client | 9.5.1 · 1.20.0 | 리테일과 같음(서버 ES 9.5.6 nori · Qdrant v1.20.1) |
| pytest(dev) | 9.2.0 | 리테일과 같음 |
| 베이스 이미지 | `python:3.12.16-slim-trixie` | 리테일과 같음 |
| 뺀 것 | 그래프 DB 드라이버 6.4.1 + 전이 의존성 pytz | FMC는 그래프 검색 없음(FC-08). `uv lock` 결과 Removed 2, 나머지 잠금 불변 |
| 임베딩 | AI Gateway 별칭 `embed`(bge-m3, 1024) — 로컬 검증은 호스트 Ollama `bge-m3:latest` 직접 호출 | `services/retrieval-service/README.md` §4 |

## 인프라·적재 Job (k3d) — W1-P4-01

| 구성요소 | 버전 | 비고 |
|---|---|---|
| k3d · k3s · kubectl(kustomize) | v5.9.0 · v1.36.4-k3s1 · v1.36.1(v5.8.1) | 클러스터 `retail` 재사용 — 0주차 versions.lock |
| PostgreSQL · Qdrant | `postgres:18.7` · `qdrant/qdrant:v1.20.1` | 0주차 versions.lock, 리테일과 같은 이미지 |
| Elasticsearch(nori) | `fmc/elasticsearch-nori:9.5.6` (기반 `docker.elastic.co/elasticsearch/elasticsearch:9.5.6` + analysis-nori) | 직접 빌드(`app/platform/data/es/Dockerfile`), 리테일 이미지와 레이어 같음 |
| LiteLLM | 공유 `ai/ai-gateway`(`ghcr.io/berriai/litellm:v1.109.1`) | 대비용 `fallback/ai-gateway` 도 같은 태그(미적용) |
| 모델 | chat-small·chat-large = `exaone3.5:7.8b`, embed = `bge-m3`(1024) | `app/platform/litellm/config.yaml`(리테일 2주차 설정과 같음) |
| fmc-simulator | 0.1.0 — jsonschema 4.26.0 · pyyaml 6.0.4 · rfc3339-validator 0.1.4 | 원본 `산출물/services/fmc-simulator` 의 pyproject·uv.lock 그대로 |
| fmc-tracer | 0.1.0 — psycopg[binary] 3.3.9 | 원본 `산출물/services/fmc-tracer` 의 pyproject·uv.lock 그대로 |
| 이미지 빌드 | `python:3.12.16-slim-trixie` + `uv==0.13.8`(`uv sync --frozen --no-dev`), `--platform linux/arm64` | 이미지 태그 `fmc/fmc-simulator:0.1.0`·`fmc/fmc-tracer:0.1.0` |
| pytest(dev) | 9.2.0 | 원본과 같음 |

## fmc-agent — W1-P4-04

| 구성요소 | 버전 | 비고 |
|---|---|---|
| Python · uv | `==3.12.*`(로컬 3.12.16) · 0.13.8 | 리테일과 같음 |
| langgraph · langchain-core · langchain-openai | 1.2.22 · 1.8.0 · 1.8.0 | 리테일과 같음. `langchain`(create_agent)은 뺐다 — FMC 워커는 LLM에 도구를 묶지 않음 |
| fastapi · uvicorn · sse-starlette · httpx · pydantic | 0.162.7 · 0.54.0 · 3.7.0 · 0.28.1 · 2.14.3 | 리테일과 같음 |
| sqlglot | 30.31.0 (2026-11-10 배포) | **신규** — SQL 검사기(ADR-204). API는 sqlglot.com 문서 + 설치본으로 확인 |
| psycopg[binary] | 3.3.9 | **신규**(fmc-tracer와 같은 버전) — `fmc_ro` 읽기 전용 실행 |
| pytest · pytest-asyncio(dev) | 9.2.0 · 1.5.0 | 리테일과 같음 |
| 베이스 이미지 | `python:3.12.16-slim-trixie` + `ghcr.io/astral-sh/uv:0.13.8`(빌드 단계) | 리테일과 같음 |
| 평가 모델(로컬) | Ollama `exaone3.5:7.8b` (OpenAI 호환 `http://localhost:11434/v1`) | EX 기준선 측정용. 클러스터에서는 AI Gateway 별칭 `chat-small`·`chat-large` |

## fmc-data (Python FastAPI) — W1-P4-02 C

| 구성요소 | 버전 | 비고 |
|---|---|---|
| Python · uv | 3.12 (`requires-python ==3.12.*`, `.python-version`) · 0.13.8 | 이미지 `python:3.12.16-slim-trixie`(0주차 기준선) |
| fastapi · uvicorn · pydantic | 0.162.7 · 0.54.0 · 2.14.3 | 리테일 retrieval-service와 같음 |
| psycopg[binary] | 3.3.9 | fmc-tracer와 같음 |
| sqlglot | 30.31.0 | **W1-P3-06 추가** — SQL 창 검사기(fmc-agent 검사기 복사, 같은 버전) |
| (dev) pytest · httpx · pyyaml | 9.2.0 · 0.28.1 · 6.0.4 | httpx = TestClient, pyyaml = 계약 yaml 대조(fmc-simulator와 같은 버전) |
| 전이 의존성 | `services/fmc-data/uv.lock` | `uv sync --frozen` |

## api-gateway · chat-service (Java) — W1-P4-02 A·B

리테일 1주차 빌드 파일 버전을 그대로 쓴다(새 의존성 없음, `group`만 `com.fmc`).

| 항목 | 버전 | 비고 |
|---|---|---|
| Java | 21 | 툴체인 |
| Gradle Wrapper | 9.8.2 | |
| Spring Boot | 4.1.2 | |
| Spring Cloud | 2025.1.4 | api-gateway(Spring Cloud Gateway) |
| io.spring.dependency-management | 1.1.7 | |
| WireMock | 3.13.2 | api-gateway 테스트 |
| springdoc | — | api-gateway는 뺌(설계서 §2.1, Swagger 라우트 없음). chat-service는 리테일 버전 그대로 |

## fmc-simulator · fmc-live (실시간 모드) — W1-P3-06 A

| 구성요소 | 버전 | 비고 |
|---|---|---|
| fmc-simulator | 0.1.0(그대로) | 생성기 버전은 올리지 않음(README "패키지 버전" 이유 그대로). 새 콘솔 명령 `fmc-live` |
| psycopg[binary] | 3.3.9 | **신규 의존성**(fmc-tracer·fmc-data와 같은 버전) — Bronze 적재. `uv.lock`에 psycopg·psycopg-binary 3.3.9, tzdata 2026.6(psycopg 전이, Windows 전용 표식) 추가, 나머지 잠금 불변 |
| HTTP 서버 | 표준 라이브러리 `http.server` | 새 의존성 없음(FastAPI 안 씀) |
| Python · uv · pytest(dev) | `==3.12.*` · 0.13.8 · 9.2.0 | 기존과 같음 |
