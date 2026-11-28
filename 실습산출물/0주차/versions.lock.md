# FMC 버전 기준선 — 리테일 잠금에 더하는 것

| 항목 | 내용 |
|---|---|
| 문서 ID | W0-10 (FMC) |
| 주차·단계 | 0주차 · 사전 준비 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 리테일 [`versions.lock.md`](../../../실습산출물/0주차/versions.lock.md)(이미지 14·Helm 차트 — **그대로 따름**), `산출물/services/fmc-*/pyproject.toml`·`uv.lock`·`*.csproj`, 오늘 실측 [`W0-11_doctor_2611271632.log`](W0-11_doctor_2611271632.log) |
| 상태 | 확정 |

> 이미지(PostgreSQL 18.7·ES 9.5.6·Qdrant v1.20.1·LiteLLM 등)는 리테일 잠금을 쓴다. 아래는 FMC에만 있는 것이다(R-1: `latest` 같은 움직이는 태그 금지 — 모델은 Ollama 다이제스트로 고정).

| 구분 | 항목 | 버전 | 근거 |
|---|---|---|---|
| 모델 | 생성 `exaone3.5:7.8b` | 다이제스트 `c7c4e3d1ca22`(4.8 GB) | `ollama list` |
| 모델 | 임베딩 `bge-m3` | 다이제스트 `790764642607`(1.2 GB, 1024차원) | `ollama list`, `/api/embed` |
| 모델 | 판사 후보 `llama3.2` | 다이제스트 `a80c4f17acd5`(2.0 GB) | `ollama list` |
| 런타임 | Ollama | 0.40.18 | `ollama --version` |
| 런타임 | Python | 3.12.16(uv 관리) | `uv run --python 3.12` |
| 도구 | uv | 0.13.8 | 트레이서 README |
| 라이브러리 | psycopg / pytest | 3.3.9 / 9.2.0 | `fmc-tracer/pyproject.toml`·`uv.lock` |
| 라이브러리 | openpyxl | 3.1.5 | FMC 명세서 생성기(W1-P2-02·W2-P2-01) |
| 런타임 | Node | v26.13.1 | 시제품 E 시험 |
| 런타임 | .NET SDK | 7.0.317(대상 `net7.0`) | `fmc-walkthrough-cs` |
| 컨테이너 | 트레이서 PG | `postgres:18.7`(리테일 잠금과 같음) | 트레이서 README |
