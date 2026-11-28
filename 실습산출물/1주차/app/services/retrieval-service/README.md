# retrieval-service — 공개 프로토콜 문서 Hybrid RAG (FMC W1-P4-03)

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-03 / retrieval-service README |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 |
| 입력(근거) | 계약 [`P3_설계/api/retrieval.yaml`](../../../P3_설계/api/retrieval.yaml)(0.1.0), [`W1-P3-02_데이터설계서.md`](../../../P3_설계/W1-P3-02_데이터설계서.md) §3, 색인 정의 [`es-index-kb.json`](../../platform/data/es-index-kb.json)·[`qdrant-kb.json`](../../platform/data/qdrant-kb.json), 시드 [`protocol_corpus.json`](../../data/seed/protocol_corpus.json) |
| 상태 | 검증 ([`P4_개발/W1-P4-03_검증.md`](../../../P4_개발/W1-P4-03_검증.md)) |

출처(J-6): 리테일 `실습산출물/1주차/app/services/retrieval-service` 복사. 그래프 검색 코드·의존성은 지웠다(FMC는 그래프 DB를 쓰지 않음, 정본 FC-08).
fmc-agent faq 노드가 부르는 클러스터 내부 서비스. 포트 **8001**. LLM은 부르지 않는다.

## 1. 엔드포인트

| 메서드·경로 | 요청 | 응답 핵심 |
|---|---|---|
| `POST /v1/search/hybrid` (별칭 `/search/hybrid`) | `{query, k=5 \| top_k, doc_types?, filters?{doc_types, msg_ids, doc_ids}}` | `hits[]`(chunk_id·doc_id·title·doc_type·section·**msg_id**(=message_ids)·text·**snippet**·**source_url**·accessed_on·license·rank·**score**(=score_rrf)·score_bm25·score_vector·ranks), `top_score`, `query_message_ids`, `msg_in_top5`, `threshold`, `threshold_passed`, `gate`, `candidates` |
| `POST /v1/ingest/seed` (별칭 `/ingest/seed`) | 본문 없음 | 청크 수, `rejected_docs`, ES·Qdrant 색인·삭제·최종 개수 |
| `GET /healthz` | - | `{status, checks: {elasticsearch, qdrant, ai_gateway}}` (ok만 200) |
| `GET /docs` · `/openapi.json` · `/redoc` | - | Swagger UI · 명세(계약 경로만, 별칭은 싣지 않음) |

- 경로·필드 이름이 둘인 이유: 계약은 `/v1/...`·`k`·`doc_types`·`message_ids`, W1-P4-03 프롬프트는 `/search/hybrid`·`top_k`·`filters`·`msg_id`로 적었다. 둘 다 받는다(`top_k`가 `k`보다 우선).
- `doc_type`: 색인 저장값은 시드 그대로 `protocol_public`, API는 계약 열거값 `protocol`로 바꿔 돌려준다. 필터 `protocol`은 `protocol`·`protocol_public` 둘 다 건다.
- 오류(400·404·503): `{code, message, request_id}` — `BAD_INPUT`·`SEED_NOT_FOUND`·`UPSTREAM_ERROR`.

```bash
curl -s -XPOST localhost:8001/search/hybrid -H 'content-type: application/json' -d '{"query":"S6F11이 뭐예요?","top_k":5}'
curl -s -XPOST localhost:8001/search/hybrid -H 'content-type: application/json' \
  -d '{"query":"트레이스 보고","top_k":5,"filters":{"msg_ids":["S6F1"]}}'
```

## 2. 메시지 번호 처리

| 단계 | 내용 | 코드 |
|---|---|---|
| 추출 | 정규식 `(?<![A-Za-z0-9])[Ss]\s?0*(\d{1,3})\s?-?\s?[Ff]\s?0*(\d{1,3})(?!\d)` → `S6F11`. `\b`를 쓰지 않는다 — `S6F11이`처럼 조사가 붙으면 파이썬 `\w`가 한글을 포함해 경계가 없다 | `msgid.py` |
| 가중 | 질의 번호 → ES `term msg_id`(boost `MSG_ID_BOOST`=5) + RRF 세 번째 목록 `msg`(그 번호를 가진 청크) | `backends.Lexical`, `service.hybrid_search` |
| 필터 | `filters.msg_ids` → ES `terms`·Qdrant `MatchAny`로 그 번호 청크만 | `backends.Filters` |
| 분석기 | nori가 `S6F11`을 `s·6·f·11`로 쪼개므로 BM25는 `title`·`body`·`body.std`(표준 분석기)를 함께 본다 | W1-P3-02 실측 |
| 게이트 재료 | `top_score`(최고 코사인), `msg_in_top5`(질의 번호가 모두 상위 5개에 있음, 번호 없으면 null), `gate.missing_message_ids`. 임계 0.6 최종 판정은 fmc-agent | `gate.py` |

## 3. 청킹 (메시지 단위)

시드 레코드 1개(문서의 절)가 한 청크. 코퍼스가 이미 메시지별 절로 나뉘어 있다(예 `PUB-PDF-CE#c3` = S6F11).
본문이 `CHUNK_MAX_CHARS`(600)를 넘으면 문장으로 나눈 뒤 **문장이 처음 언급하는 메시지 번호가 바뀌는 곳**에서 자르고 `<chunk_id>.m<n>`을 붙인다(번호 없는 문장은 앞 묶음에 붙음). 문단·고정 길이로 자르지 않는다.
청크 `msg_id` = 시드 `msg_id` ∪ 제목·절·본문에서 뽑은 번호. 출처 3항목 결측·강의 자료는 넣지 않고 `rejected_docs`에 남긴다(FMC-F005-AC3).
멱등: ES `_id`=chunk_id, Qdrant ID=`uuid5(NAMESPACE_URL, chunk_id)`, 시드에 없는 옛 청크 삭제.

## 4. 환경 변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `ES_URL` / `ES_ALIAS` | `http://elasticsearch.fmc-store.svc.cluster.local:9200` / `fmc-kb` | |
| `QDRANT_URL` / `QDRANT_ALIAS` | `http://qdrant.fmc-store.svc.cluster.local:6333` / `fmc-kb` | |
| `AI_GATEWAY_URL` | `http://ai-gateway.ai.svc.cluster.local:4000` | OpenAI 호환 기준 주소(`/v1/embeddings`를 붙임). 호스트 Ollama면 `http://localhost:11434` |
| `AI_GATEWAY_HEALTH_PATH` | `/health/readiness` | LiteLLM 기준. Ollama면 `/v1/models` |
| `LITELLM_MASTER_KEY` | (없음) | **비밀** — K8s Secret에서만. 없으면 인증 헤더를 보내지 않음 |
| `EMBED_MODEL` / `EMBED_DIM` / `EMBED_BATCH_SIZE` | `embed` / `1024` / `16` | Ollama 직접 호출이면 `bge-m3` |
| `SEED_DIR` / `SEED_FILE` | 저장소 `app/data/seed`(이미지 `/app/seed`) / `protocol_corpus.json` | |
| `RETRIEVAL_THRESHOLD` | `0.60` | 정본 FMC-F005-AC2 |
| `RRF_K` / `RETRIEVAL_CANDIDATES` / `MSG_ID_BOOST` / `CHUNK_MAX_CHARS` | `60` / `20` / `5.0` / `600` | |
| `HTTP_TIMEOUT_S` / `LOG_LEVEL` | `30` / `INFO` | |

## 5. 실행·검증

```bash
uv sync && uv run pytest                      # 단위·API·Swagger 테스트(네트워크 없음, live 3건 skip)
# 로컬 실연동(임시 컨테이너 + 호스트 Ollama) — W1-P4-03_검증.md 와 같은 순서
uv run python scripts/create_indexes.py --es http://127.0.0.1:59201 --qdrant http://127.0.0.1:56334
ES_URL=http://127.0.0.1:59201 QDRANT_URL=http://127.0.0.1:56334 AI_GATEWAY_URL=http://localhost:11434 \
  AI_GATEWAY_HEALTH_PATH=/v1/models EMBED_MODEL=bge-m3 uv run uvicorn retrieval_service.main:app --port 58001
uv run python scripts/eval_recall.py --base http://127.0.0.1:58001 --ingest    # Recall@5 (app/tests/eval/protocol_q20.json)
RUN_LIVE=1 RETRIEVAL_BASE_URL=http://127.0.0.1:58001 uv run pytest tests/test_live.py
```

로그는 한 줄 JSON(stdout), `X-Request-Id`를 받거나 만들어 로그·응답 헤더에 싣는다. 비밀은 `public_dict`에서 빠진다.

## 6. 확인한 공식 문서 (R-4)

| 항목 | URL |
|---|---|
| elasticsearch-py API·helpers | https://elasticsearch-py.readthedocs.io/en/stable/api/elasticsearch.html · https://www.elastic.co/docs/reference/elasticsearch/clients/python/client-helpers |
| ES term 질의 `boost` | https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-term-query (2026-11-27 확인) |
| Qdrant `query_points`·필터·별칭 | https://qdrant.tech/documentation/search/search/ · https://qdrant.tech/documentation/concepts/collections/ |
| Ollama OpenAI 호환 `/v1/embeddings`(model, input 문자열·배열) | https://docs.ollama.com/api/openai-compatibility (2026-11-27 확인, 응답 형식은 실호출로 확인: `data[].embedding` 1024차원) |
| Dockerfile 전용 ignore | https://docs.docker.com/build/concepts/context/ |

## 7. 고정 버전 (R-1)

`pyproject.toml`(`==`)·`uv.lock`: fastapi 0.162.7 · uvicorn 0.54.0 · httpx 0.28.1 · pydantic 2.14.3 · elasticsearch 9.5.1(서버 9.5.6 nori) · qdrant-client 1.20.0(서버 v1.20.1) · pytest 9.2.0(dev). 리테일과 같고 그래프 DB 드라이버와 그 전이 의존성 1개만 뺐다(`uv lock` 결과 "Removed 2"). Python `==3.12.*`, 베이스 이미지 `python:3.12.16-slim-trixie`.
