# W1-P4-L04 retrieval-service 학습 가이드 — BM25·벡터·RRF 하이브리드 검색

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L04 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 |
| 입력(근거) | 코드 `app/services/retrieval-service/`(`retrieval_service/*.py`·`scripts/*`·`tests/*`·`README.md`·`results/2611271726/`), 계약 [`retrieval.yaml`](../../P3_설계/api/retrieval.yaml), 시드 [`protocol_corpus.json`](../../app/data/seed/protocol_corpus.json), 평가셋 [`protocol_q20.json`](../../app/tests/eval/protocol_q20.json), 색인 정의 [`es-index-kb.json`](../../app/platform/data/es-index-kb.json)·[`qdrant-kb.json`](../../app/platform/data/qdrant-kb.json) |
| 상태 | 초안 |

- 경로 표기: `파일:줄`의 파일은 `app/services/retrieval-service/` 기준이다(예: `retrieval_service/fusion.py:21`).
- 줄 번호는 2026-11-28 작업 트리 기준. 코드가 바뀌면 `grep -n`으로 다시 찾는다.
- 요구·결정 정본은 옮겨 적지 않는다: [FMC 기능 명세](../../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md)(FMC-F005 근거 게이트·출처 등) · [아키텍처](../../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md) · [시퀀스 FSD-03 프로토콜 RAG](../../../../../산출물/sdd/01_planning/03_architecture/fmc_sequence_diagrams.md) · [비기능(FMC-NFR)](../../../../../산출물/sdd/01_planning/08_nonfunctional/fmc_nonfunctional.md).
- 짝 문서: 이 서비스를 부르는 쪽은 [W1-P4-L03 fmc-agent 학습 가이드](W1-P4-L03_fmc-agent.md) §5.3 F3·§5.6.

---

## 1. 한 줄 요약 · 왜 있나

- 한 줄 요약: 공개 프로토콜 해설 문서(SECS/GEM 등)를 **키워드 검색(ES BM25) + 의미 검색(Qdrant 벡터)** 으로 찾고 **RRF**로 합쳐 상위 k개 청크와 '근거 게이트 재료'를 돌려주는 서비스(포트 8001).
- 풀이
  - BM25: 단어가 얼마나 겹치는지로 점수를 매기는 키워드 검색 방식. Elasticsearch(ES)가 계산한다.
  - nori: ES의 한국어 형태소 분석기. "이벤트를"을 "이벤트"로 잘라 색인한다.
  - 벡터 검색: 문장을 숫자 배열(임베딩)로 바꾸고 코사인 유사도로 가까운 것을 찾는 방식. Qdrant가 맡는다.
  - bge-m3: 임베딩 모델. 1024차원. AI Gateway 별칭 `embed`로 부른다.
  - RRF(Reciprocal Rank Fusion): 점수 대신 **순위**만으로 여러 검색 결과를 합치는 방법.
  - 청크: 검색 단위로 자른 문서 조각. 여기서는 시드 레코드 1개(문서의 절 하나).
  - SECS 메시지 번호: `S6F11`처럼 Stream·Function 번호로 메시지 종류를 나타내는 표기.
- 왜 있나
  - "S6F11"처럼 짧은 번호 질의는 벡터 검색이 약하고, "이벤트 보고가 안 올 때"처럼 뜻 질의는 키워드 검색이 약하다. 둘을 합친다.
  - 메시지 번호를 따로 뽑아 가중·필터에 쓴다.
  - LLM을 부르지 않는다. 최종 "답할까 말까"는 fmc-agent가 정한다. 여기서는 재료(`top_score`·`msg_in_top5`)만 준다.
- 호출 관계: fmc-agent `faq_agent` → **retrieval-service** → {Elasticsearch, Qdrant, AI Gateway `/v1/embeddings`}.

## 2. 폴더 구조(중요 파일만)

```text
retrieval-service/
├── retrieval_service/
│   ├── main.py        FastAPI 앱. 엔드포인트·요청/응답 모델·JSON 로그·오류 형식
│   ├── service.py     업무 흐름: hybrid_search(검색 7단계)·ingest_seed(적재)
│   ├── backends.py    외부 클라이언트: Embedder(임베딩)·Lexical(ES)·Vector(Qdrant)·Filters
│   ├── fusion.py      rrf_fuse — RRF 결합(순수 함수)
│   ├── gate.py        decide — 근거 게이트 재료 계산(순수 함수)
│   ├── msgid.py       SECS 메시지 번호 추출·정규화(S06F011 → S6F11)
│   ├── chunking.py    시드 → 청크(메시지 단위), 출처 3항목 거절, UUIDv5 ID
│   ├── snippet.py     질문과 관련된 문장 1~2개 고르기
│   └── config.py      환경 변수 → Settings, 비밀 뺀 public_dict
├── scripts/
│   ├── create_indexes.py   ES·Qdrant 색인 정의 적용(로컬 빈 컨테이너용, 멱등)
│   └── eval_recall.py      실서비스에 붙어 Recall@5·Hit@5 측정
├── tests/              pytest(가짜 저장소, 네트워크 없음) + test_live.py(RUN_LIVE=1 때만)
├── results/2611271726/ 실연동 평가 결과(eval_protocol_q20.json)·서비스 로그(service_log.jsonl)
├── pyproject.toml · uv.lock
└── README.md
```

## 3. 구조도

### 3.1 검색 요청 1건(`POST /v1/search/hybrid`)

```mermaid
sequenceDiagram
  participant F as fmc-agent faq_agent
  participant M as main.search_hybrid
  participant S as service.hybrid_search
  participant E as Embedder(AI Gateway)
  participant L as Lexical(ES fmc-kb)
  participant V as Vector(Qdrant fmc-kb)
  F->>M: {query, k=5, doc_types=[protocol, guide]}
  M->>S: run_in_threadpool(hybrid_search, ...)
  S->>S: extract_msg_ids(query) → ["S6F11"]
  S->>E: POST /v1/embeddings {model: embed, input:[query]}
  E-->>S: 1024차원 벡터
  S->>L: search(BM25 nori+body.std, msg_id term 가중, 상위 20)
  S->>V: search(코사인 상위 20)
  opt 질의에 메시지 번호 있음
    S->>L: search_by_msg(그 번호를 가진 청크만, 상위 20)
  end
  S->>S: rrf_fuse({bm25, vector, msg}, k_rrf=60, top_k=5)
  S->>V: 빠진 코사인 점수 보충(id 필터)
  S->>L: 빠진 BM25 점수 보충(ids 필터)
  S->>S: extract_snippet, gate.decide
  S-->>F: hits[] + top_score + msg_in_top5 + gate + threshold_passed
```

### 3.2 적재(`POST /v1/ingest/seed`)

```mermaid
flowchart LR
  A[protocol_corpus.json<br/>27 레코드] --> B{출처 3항목 있음?<br/>강의 자료 아님?}
  B -->|아니오| R[rejected_docs]
  B -->|예| C[chunk_record<br/>메시지 단위]
  C --> D[Embedder.embed<br/>16개씩 배치]
  D --> E[ES bulk<br/>_id = chunk_id]
  D --> Q[Qdrant upsert<br/>id = uuid5 chunk_id]
  E --> P1[시드에 없는 옛 문서 삭제]
  Q --> P2[시드에 없는 옛 포인트 삭제]
  P1 --> K{ES·Qdrant 개수 = 청크 수?}
  P2 --> K
  K -->|아니오| X[UpstreamError → 503]
```

## 4. 핵심 모듈·함수

| 파일:줄 | 이름 | 하는 일 |
|---|---|---|
| `retrieval_service/service.py:80` | `hybrid_search` | 검색 7단계 전체(§5.1) |
| `retrieval_service/service.py:144` | `ingest_seed` | 시드 → 청크 → 임베딩 → ES·Qdrant, 개수 검증 |
| `retrieval_service/service.py:40` | `api_doc_type` | 저장값 `protocol_public` → API값 `protocol` |
| `retrieval_service/service.py:47` | `stored_doc_types` | API 필터 `protocol` → 저장값 `protocol`·`protocol_public` 둘 다 |
| `retrieval_service/fusion.py:21` | `rrf_fuse` | RRF 결합, 동점 깨기 |
| `retrieval_service/gate.py:50` | `decide` | top 코사인·누락 메시지 번호·`msg_in_top5` 계산 |
| `retrieval_service/gate.py:44` | `msg_ids_covered` | 질의 번호 중 hit들에 없는 번호 |
| `retrieval_service/msgid.py:16` | `MSG_ID_RE` | 메시지 번호 정규식 |
| `retrieval_service/msgid.py:23` | `extract_msg_ids` | 텍스트 → 정규화된 번호 목록(중복 제거) |
| `retrieval_service/chunking.py:101` | `split_by_message` | 긴 본문을 메시지 번호가 바뀌는 문장에서 자름 |
| `retrieval_service/chunking.py:131` | `chunk_record` | 시드 레코드 1개 → 청크 1개 이상, msg_id 합치기 |
| `retrieval_service/chunking.py:167` | `build_chunks` | 출처 결측·강의 자료 거절, chunk_id 중복 검사 |
| `retrieval_service/chunking.py:92` | `chunk_point_id` | chunk_id → Qdrant 포인트 ID(UUIDv5) |
| `retrieval_service/backends.py:120` | `Lexical.build_query` | BM25 질의 본문(multi_match + msg_id term 가중 + filter) |
| `retrieval_service/backends.py:146` | `Lexical.search_by_msg` | 질의 번호를 가진 청크만 — RRF 세 번째 목록 |
| `retrieval_service/backends.py:192` | `Vector.search` | Qdrant `query_points` 코사인 상위 N |
| `retrieval_service/backends.py:87` | `Embedder.embed` | `/v1/embeddings` 배치 호출, 차원 검사 |
| `retrieval_service/backends.py:45` | `Filters` | 같은 필터를 ES(`terms`)·Qdrant(`MatchAny`)에 똑같이 |
| `retrieval_service/snippet.py:81` | `extract_snippet` | 질문 2-gram 겹침 + 메시지 번호 가산점으로 문장 고르기 |
| `retrieval_service/config.py:43` | `Settings` | 환경 변수 설정. `public_dict`(`:70`)는 비밀 제외 |
| `retrieval_service/main.py:272` | `create_app` | 앱 조립·미들웨어·오류 처리기·라우트 등록 |

## 5. 데이터 흐름

### 5.1 하이브리드 검색 7단계(`service.py:80-141`)

| 단계 | 내용 | 코드 |
|---|---|---|
| 0 | 후보 수 `n = max(RETRIEVAL_CANDIDATES(20), k)`, 필터 준비 | `service.py:82-85` |
| 1 | 질의에서 메시지 번호 추출(`"S6F11이 뭐예요?"` → `["S6F11"]`) | `service.py:83` |
| 2 | 질의 임베딩(bge-m3, 문서와 같은 모델) | `service.py:87` |
| 3 | 후보 수집: BM25 상위 n · 코사인 상위 n · (번호 있으면) msg 목록 상위 n | `service.py:89-91` |
| 4 | RRF 결합 → 상위 k | `service.py:98-101` |
| 5 | 점수 보충: 한쪽 목록에만 있던 hit의 코사인·BM25를 id 필터로 다시 조회(보고용, 순위 안 바뀜) | `service.py:103-110` |
| 6 | hit 구성 + snippet | `service.py:112-128` |
| 7 | 게이트 재료 계산 | `service.py:130-141` |

- 키워드 쪽(ES, `backends.py:120-133`)
  - `multi_match`로 `title`·`body`(nori 분석기 `ko_text`)·`body.std`(표준 분석기 `std_lower`)를 함께 본다.
  - 이유: nori는 `S6F11`을 `s·6·f·11`로 쪼갠다. 표준 분석기는 `s6f11` 한 토큰으로 둔다(`backends.py:122` 주석).
  - 질의 번호가 있으면 `term msg_id` 를 `boost = MSG_ID_BOOST(5.0)`로 should에 더한다. 거르지는 않는다.
  - `section`은 keyword 매핑이라 전문 검색 필드에 넣지 않는다(`:124`).
- 벡터 쪽(Qdrant, `backends.py:192-203`): 같은 필터를 `FieldCondition(MatchAny)`로 건다. 거리 함수는 Cosine(`qdrant-kb.json` `create.vectors`).
- 필터 vs 가중
  - 요청 `filters.msg_ids` → **필터**: 그 번호를 가진 청크만(`service.py:84`).
  - 질의 속 번호 → **가중**: BM25 boost + RRF 세 번째 목록 `msg`(`service.py:85`, `:91`).

### 5.2 RRF 결합(`fusion.py`)

- 공식(`fusion.py:3`, 계산 `:39`)

```text
score_rrf(d) = Σ  1 / (k_rrf + rank_L(d))     L ∈ {bm25, vector, msg} 중 d가 들어 있는 목록
rank 는 1부터, k_rrf 기본 60 (RRF_K, config.py:61 / rrf_fuse 기본값 fusion.py:21)
```

- 원리
  - BM25 점수와 코사인은 단위가 달라 더할 수 없다. 그래서 **순위만** 쓴다(`fusion.py:5`).
  - 한 목록에만 있으면 그 목록 항만 더한다.
  - 같은 목록 안 중복은 첫 순위만 인정(`fusion.py:34-35`).
- 동점 깨기(`fusion.py:43`): 점수 높은 순 → 더 많은 목록에 등장 → 가장 좋은 순위 → chunk_id 사전 순.
- 계산 예(직접 실행해 확인, k_rrf=60)

| 청크 | bm25 순위 | vector 순위 | msg 순위 | score_rrf |
|---|---|---|---|---|
| a | 1 | 3 | 1 | 1/61 + 1/63 + 1/61 = 0.048660 |
| b | 2 | 1 | - | 1/62 + 1/61 = 0.032522 |
| c | 3 | 2 | - | 1/63 + 1/62 = 0.032002 |

- 읽는 법: 메시지 번호가 든 청크(a)는 msg 목록 항 하나가 더 붙어 위로 올라간다. 1위 한 번의 값은 1/61 ≈ 0.0164.
- 응답의 `score`는 `score_rrf`와 같은 값이다(`service.py:122`, `:125`). 절대 척도가 아니다.

### 5.3 근거 게이트 재료(`gate.py`)

- 여기서 하는 일은 **판정 재료 계산**이다. 최종 판정은 fmc-agent `faq.gate`([L03 §5.3](W1-P4-L03_fmc-agent.md)).

| 응답 필드 | 뜻 | 코드 |
|---|---|---|
| `top_score` | 반환한 hit 중 **최고 코사인**(RRF 아님). hit 없으면 0 | `service.py:130`, `gate.py:56` |
| `query_message_ids` | 질의에서 뽑은 번호 | `service.py:137` |
| `gate.missing_message_ids` | 질의 번호 중 반환한 상위 k개 어디에도 없는 것 | `gate.py:61` |
| `msg_in_top5` | 질의 번호가 **모두** 상위 5개에 있음. 질의에 번호가 없으면 `null` | `gate.py:64` |
| `threshold_passed` | `top_score ≥ RETRIEVAL_THRESHOLD(0.6)` 그리고 누락 번호 없음. **참고용** | `gate.py:12`, `:66` |
| `gate.reasons` | 실패 이유(`no_hits`·`top_cosine … < threshold …`·`message_ids_not_in_top_k: …`) | `gate.py:57-63` |

- fmc-agent의 실제 사용: 번호 질문은 `msg_in_top5`만, 번호 없는 질문은 `top_score < 0.6`이면 거절. `threshold_passed`는 쓰지 않는다.
- 이렇게 나눈 이유: 짧은 번호 질의는 정답 청크도 코사인 0.54 안팎이라 점수로 못 가른다(fmc-agent `app/agents/faq.py:11` 주석, 아래 평가 결과 Q01 0.5474).

### 5.4 메시지 번호(`msgid.py`)

- 정규식(`msgid.py:16`): `(?<![A-Za-z0-9])[Ss]\s?0*(\d{1,3})\s?-?\s?[Ff]\s?0*(\d{1,3})(?!\d)`
- 규칙(`msgid.py:3-9`)
  - `\b`를 안 쓴다. 파이썬 `\w`는 한글도 포함해서 `S6F11이` 사이에 단어 경계가 없기 때문.
  - 앞: ASCII 영문·숫자면 안 됨(`XS6F11` 제외). 뒤: 숫자면 안 됨(`S6F111`을 `S6F11`로 자르지 않음).
  - 대소문자·공백·하이픈 허용(`s6f11`·`S6 F11`·`S6-F11`). 앞자리 0 제거(`S06F011` → `S6F11`).
- 쓰이는 곳: 질의(`service.py:83`), 시드·요청 목록 정규화(`normalize_list`, `:35`), 청킹(`chunking.py:113`, `:135-139`), snippet 가산점(`snippet.py:74`).
- ES 색인의 `msg_id`는 keyword + `upper_norm` 정규화(대문자)라 `s6f11`도 같은 값으로 맞는다(`es-index-kb.json` `mappings.properties.msg_id`).

### 5.5 청킹(`chunking.py`)

- 기본 단위: 시드 레코드 1개(문서 `doc_id`의 절 `section`). 코퍼스가 이미 메시지별 절로 나뉘어 있다(예 `PUB-PDF-CE#c3` = S6F11 절).
- 본문이 `CHUNK_MAX_CHARS`(600)를 넘으면(`split_by_message`, `chunking.py:101-124`)
  - 문장(`. ? !` 뒤 공백)으로 나눈다.
  - 문장이 처음 언급하는 메시지 번호가 지금 묶음의 대표 번호와 다르면 새 조각.
  - 번호 없는 문장은 앞 묶음에 붙는다.
  - 묶음이 600자를 넘으면 번호가 같아도 새 조각. 조각 ID는 `<chunk_id>.m<n>`.
- 청크 `msg_id` = 시드 `msg_id` ∪ 제목·절·본문에서 뽑은 번호(`chunking.py:135-145`).
- 거절: 출처 3항목(`source_url`·`accessed_at`·`license`) 중 하나라도 비었거나 `is_lecture_material`이 참 → `rejected_docs`(`chunking.py:172-175`).
- 멱등(여러 번 실행해도 결과가 같음)
  - ES `_id` = chunk_id(`backends.py:161`).
  - Qdrant ID = `uuid5(NAMESPACE_URL, chunk_id)`(`chunking.py:31`, `:92-94`).
  - 시드에 없는 옛 청크는 지운다(`backends.py:164-169`, `:212-217`).
- 임베딩 입력은 `제목 — 절\n본문`(`chunking.py:61-63`). 번호가 절 제목에만 있어도 벡터에 담긴다.
- 실제 시드: 레코드 27개, 본문 최대 260자 → 나뉜 청크 없음, 청크 27개(`results/2611271726/eval_protocol_q20.json` `ingest.first.chunks`: total 27, with_msg_id 10).

### 5.6 snippet(`snippet.py`)

- 청크 첫 부분을 그대로 복사하지 않고, 질문과 겹치는 문장 1~2개를 고른다(`snippet.py:6-18`).
- 점수 = 질의·문장의 문자 2-gram 겹침 수 + 질의 메시지 번호가 든 문장 +3(`MSG_BONUS`, `:66`) + 수치 질의면 숫자 든 문장 +1.5(`:69-78`).
- 겹침이 없으면 첫 본문 문장. 240자에서 자르고 `…`(`:81-106`).

## 6. 엔드포인트

| 메서드 | 경로 | 핸들러 `파일:줄` | 비고 |
|---|---|---|---|
| POST | `/v1/search/hybrid` | `retrieval_service/main.py:366`(등록) · `:339` `search_hybrid` | 계약 정본. 요청 `HybridQuery`(`main.py:105`) |
| POST | `/search/hybrid` | `retrieval_service/main.py:367` | 별칭(명세 미포함) |
| POST | `/v1/ingest/seed` | `retrieval_service/main.py:376-388`(등록) · `:369` `ingest` | 본문 없음. 시드 경로는 서버 설정으로만 |
| POST | `/ingest/seed` | `retrieval_service/main.py:389` | 별칭(명세 미포함) |
| GET | `/healthz` | `retrieval_service/main.py:391`(등록) · `:403` `healthz` | ES·Qdrant·ai_gateway 모두 ok일 때만 200, 아니면 503 |
| GET | `/docs` · `/openapi.json` · `/redoc` | `retrieval_service/main.py:292-294` | Swagger UI·명세·ReDoc |

- 요청 필드가 두 벌(`main.py:13-17`)
  - 계약 이름 `k`·`doc_types`, 과제 프롬프트 이름 `top_k`·`filters{doc_types, msg_ids, doc_ids}`.
  - `top_k`가 있으면 `k`보다 우선(`main.py:343`). `doc_types`와 `filters.doc_types`는 합친다(`:345`).
- 오류 형식 `{code, message, request_id}`(`main.py:265-266`)
  - 400 `BAD_INPUT`: 형식 오류(422 대신, `:320-323`)·적재할 청크 없음(`:335-337`).
  - 404 `SEED_NOT_FOUND`: 시드 파일 없음(`:330-333`).
  - 503 `UPSTREAM_ERROR`: ES·Qdrant·임베딩 실패(`:325-328`).
- 동기 코드(ES·Qdrant·httpx 동기 클라이언트)를 `run_in_threadpool`로 돌린다(`main.py:346`, `:370`, `:409`).
- `X-Request-Id`를 받거나 만들어 로그·응답 헤더에 싣는다(미들웨어 `main.py:301-318`).

## 7. 설정·환경 변수

- 정의: `retrieval_service/config.py:43-68`. 비밀 값은 쓰지 않는다.

| 이름 | 기본값 | 의미 |
|---|---|---|
| `ES_URL` / `ES_ALIAS` | `http://elasticsearch.fmc-store.svc.cluster.local:9200` / `fmc-kb` | ES 주소·별칭(실제 색인 `fmc-kb-v1`) |
| `QDRANT_URL` / `QDRANT_ALIAS` | `http://qdrant.fmc-store.svc.cluster.local:6333` / `fmc-kb` | Qdrant 주소·별칭(실제 컬렉션 `fmc_kb_v1`) |
| `AI_GATEWAY_URL` | `http://ai-gateway.ai.svc.cluster.local:4000` | 임베딩 기준 주소. 뒤에 `/v1/embeddings`를 붙임 |
| `AI_GATEWAY_HEALTH_PATH` | `/health/readiness` | 상태 확인 경로(Ollama 직접이면 `/v1/models`) |
| `LITELLM_MASTER_KEY` | (없음) | **비밀**. 있으면 Bearer 헤더. `public_dict`는 설정 여부만 기록 |
| `EMBED_MODEL` / `EMBED_DIM` / `EMBED_BATCH_SIZE` | `embed` / 1024 / 16 | 별칭·차원(다르면 503)·배치 크기 |
| `SEED_DIR` / `SEED_FILE` | 저장소 `app/data/seed`(없으면 `/app/seed`) / `protocol_corpus.json` | 적재 시드 |
| `RETRIEVAL_THRESHOLD` | 0.60 | `threshold_passed` 계산용 임계 |
| `RRF_K` | 60 | RRF 상수 |
| `RETRIEVAL_CANDIDATES` | 20 | 목록별 후보 수 n |
| `MSG_ID_BOOST` | 5.0 | BM25 `msg_id` term 가중 |
| `CHUNK_MAX_CHARS` | 600 | 메시지 단위 분할 기준 길이 |
| `HTTP_TIMEOUT_S` / `LOG_LEVEL` | 30 / `INFO` | 외부 호출 상한·로그 수준 |

- 색인 정의(서비스는 색인을 만들지 않는다, `scripts/create_indexes.py:5`)
  - ES `fmc-kb-v1`: `dynamic: strict`. 분석기 `ko_text` = nori 토크나이저(`decompound_mode: mixed`) + 품사 불용 + 읽기형 + 소문자. `body.std` = 표준 토크나이저 + 소문자.
  - Qdrant `fmc_kb_v1`: 1024차원·Cosine, payload 색인 chunk_id·doc_id·doc_type·msg_id·license·redistribution·accessed_at, 별칭 `fmc-kb`.

## 8. 실행·시험 방법

```bash
cd "jang_retail-chatbot/실습산출물/1주차/app/services/retrieval-service"

# 단위·API·Swagger 시험(가짜 저장소, 네트워크 없음)
uv sync && uv run pytest
# 2026-11-28 실행 결과: 57 passed, 3 skipped(test_live.py — RUN_LIVE=1 때만)

# 로컬 실연동(임시 ES·Qdrant 컨테이너 + 호스트 Ollama) — README §5와 같은 순서
uv run python scripts/create_indexes.py --es http://127.0.0.1:59201 --qdrant http://127.0.0.1:56334
ES_URL=http://127.0.0.1:59201 QDRANT_URL=http://127.0.0.1:56334 AI_GATEWAY_URL=http://localhost:11434 \
  AI_GATEWAY_HEALTH_PATH=/v1/models EMBED_MODEL=bge-m3 uv run uvicorn retrieval_service.main:app --port 58001

# Recall@5 평가(--ingest: 적재 2회로 멱등도 확인)
uv run python scripts/eval_recall.py --base http://127.0.0.1:58001 --ingest --out <결과.json>

# 실서비스 시험
RUN_LIVE=1 RETRIEVAL_BASE_URL=http://127.0.0.1:58001 uv run pytest tests/test_live.py

# 한 번 불러 보기
curl -s -XPOST localhost:58001/v1/search/hybrid -H 'content-type: application/json' -d '{"query":"S6F11이 뭐예요?","k":5}'
```

- Recall@5 평가 스크립트(`scripts/eval_recall.py`)
  - 입력: `app/tests/eval/protocol_q20.json`(20문항, 정답 청크 `gold_chunk_ids`). 경로는 `parents[3]`로 찾는다(`:25`).
  - 지표(`:7-10`, 계산 `:58-84`)
    - Recall@5 = 문항별 |정답 청크 ∩ top5| / |정답 청크|의 평균.
    - Hit@5 = 정답 청크가 하나라도 top5에 있는 문항 비율.
    - DocHit@5 = 정답 문서가 하나라도 top5에 있는 문항 비율.
    - msg_in_top5 비율(번호 있는 문항만), top_score 최소·최대·0.6 미만 개수.
  - 종료 코드는 항상 0(기준선 측정). 요청 실패만 1(`:13`, `:51-53`).
- 남아 있는 결과(`results/2611271726/eval_protocol_q20.json` `summary`)
  - recall_at_5 1.0 · hit_at_5 1.0 · doc_hit_at_5 1.0 · msg_in_top5_rate 1.0(번호 문항 10개).
  - top_score 0.5107~0.7862, 0.6 미만 5문항(Q01·Q05·Q07·Q08 번호 질문, Q11 번호 없는 질문).
- 시험 파일 지도

| 파일 | 보는 것 |
|---|---|
| `tests/test_fusion.py` | 공식 값·순서·top_k·동점·중복·k 음수 |
| `tests/test_gate.py` | 임계 경계(같으면 통과)·번호 누락·상위 5개만 셈·hit 없음 |
| `tests/test_msgid.py` | 조사 붙은 번호·잘못된 토큰·S6F111 |
| `tests/test_chunking.py` | 메시지 단위 분할·번호 없는 문장·출처 거절·UUIDv5·실제 시드 |
| `tests/test_snippet.py` | 번호 든 문장 우선·겹침 없음 폴백 |
| `tests/test_api.py` | 응답 필드·별칭·400·503·404·적재 멱등·비밀 미노출 |
| `tests/test_swagger.py` | 명세 품질·계약 대조 |
| `tests/test_live.py` | 실서비스 health·적재 멱등·S6F11 top5 |

## 9. 헷갈리기 쉬운 점

- `score` ≠ 코사인. `score`는 RRF(순위 기반, 최대 3/61 ≈ 0.049)이고 `top_score`는 코사인이다. fmc-agent 인용 점수는 `score_vector`(코사인)를 먼저 쓴다(fmc-agent `app/agents/faq.py:91-94`).
- `top_score`는 1위 청크의 코사인이 아니라 **반환한 hit 중 최고** 코사인이다(`service.py:130`).
- `threshold_passed`는 fmc-agent가 쓰지 않는다. 번호 질문에서 이 값만 보면 정답이 있어도 실패로 보인다(평가 Q01: 정답 2위, top_score 0.5474).
- 같은 값이 이름 두 개: `message_ids` = `msg_id`(`service.py:119`), `score` = `score_rrf`.
- `doc_type` 저장값은 `protocol_public`, 응답은 `protocol`(`service.py:40-51`). 색인을 직접 조회할 때 헷갈린다.
- 질의 속 번호는 **두 번** 힘을 받는다: BM25 `term` boost와 RRF `msg` 목록.
- `filters.msg_ids`(필터)와 질의 속 번호(가중)는 다르다. 필터를 주면 그 번호 청크만 나온다.
- 지금 시드는 600자를 넘는 본문이 없어서 `.m<n>` 분할이 실제로 일어나지 않는다. 분할 규칙은 `tests/test_chunking.py:30`에서만 확인된다.
- 점수 보충(5단계) 조회에는 요청 필터를 다시 걸지 않는다(`service.py:105`, `:109`). id로 좁히므로 결과는 같다.
- 서비스는 색인을 만들지 않는다. 빈 ES·Qdrant에서 바로 적재하면 실패한다 → `create_indexes.py` 먼저.

## 10. 스스로 확인해 볼 질문

1. BM25 1위·벡터 2위인 청크와 벡터 1위만 있는 청크 중 어느 쪽이 위인가? 점수를 직접 계산해 보라.
   - 답 위치: `retrieval_service/fusion.py:3`, `retrieval_service/fusion.py:39`, `tests/test_fusion.py:8-15`
2. `"S6F11이 뭐예요?"`에서 `\b`를 쓰면 왜 번호를 못 뽑는가? `S6F111`은 어떻게 되나?
   - 답 위치: `retrieval_service/msgid.py:3-9`, `retrieval_service/msgid.py:16`, `tests/test_msgid.py:32`
3. nori가 `S6F11`을 쪼개는 문제를 BM25 질의에서 어떻게 피하나?
   - 답 위치: `retrieval_service/backends.py:120-133`, `app/platform/data/es-index-kb.json`(`body.fields.std`)
4. `msg_in_top5`가 `null`인 경우와 `false`인 경우는 각각 언제인가?
   - 답 위치: `retrieval_service/gate.py:64`
5. 적재를 두 번 해도 ES·Qdrant 개수가 늘지 않는 이유 세 가지는?
   - 답 위치: `retrieval_service/backends.py:161-169`, `retrieval_service/chunking.py:92-94`, `retrieval_service/backends.py:205-221`
6. 시드 레코드에 `license`가 비어 있으면 어떻게 되나? 응답 어디에 나타나나?
   - 답 위치: `retrieval_service/chunking.py:127-128`, `retrieval_service/chunking.py:172-175`, `retrieval_service/service.py:163`
7. 임베딩 서버가 768차원 벡터를 돌려주면 HTTP 상태 코드는?
   - 답 위치: `retrieval_service/backends.py:100-101`, `retrieval_service/main.py:325-328`
8. Recall@5와 Hit@5가 달라지는 경우는? 남아 있는 결과에서 둘이 모두 1.0인 뜻은?
   - 답 위치: `scripts/eval_recall.py:58-59`, `app/tests/eval/protocol_q20.json`(`gold_chunk_ids` 1~2개), `results/2611271726/eval_protocol_q20.json`(`summary`)
