# W2-P3-02 RAG 인덱스 설계서 — FMC 프로토콜 코퍼스 청킹·임베딩·색인

| 항목 | 내용 |
|---|---|
| 문서 ID | FMC-W2-P3-02 |
| 주차·단계 | 2주차 · P3 설계 |
| 작성일 | 2026-11-27 |
| 입력(근거) | [FMC_2주차_실습_프롬프트.md](../../../실습자료/FMC_2주차_실습_프롬프트.md) `### W2-P3-02` · [fmc_architecture.md](../../../../산출물/sdd/01_planning/03_architecture/fmc_architecture.md) FC-08·FC-12·FC-13 · [fmc_feature_spec.md](../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md) FMC-F005 · [FMC_자료_적재전_점검.md](../../../../산출물/최종/FMC/FMC_자료_적재전_점검.md) §4·§5 · [FMC_자료_적재후보.csv](../../../../산출물/최종/FMC/FMC_자료_적재후보.csv) · [FMC_SECSGEM_학습노트.md](../../../../산출물/최종/FMC/FMC_SECSGEM_학습노트.md) §3 · [FMC_장비데이터_조사.md](../../../../산출물/최종/FMC/FMC_장비데이터_조사.md) §1-3 · [W1-P3-02_데이터설계서.md](../../1주차/P3_설계/W1-P3-02_데이터설계서.md) §4·§5 · [W2-P3-01_파이프라인설계서.md](W2-P3-01_파이프라인설계서.md) |
| 상태 | 초안 (개정 1 — 2026-11-28: §1 코퍼스 실측, §8-2 게이트 점수 1주차 구현과 대조, §9 그래프 보류 → PG 재귀 SQL 최소 구현으로 전환(사용자 결정), §10·§12 갱신) |

> 정본은 `산출물/sdd/`·`산출물/최종/FMC/`다. 이 문서는 W1-P3-02 §4의 최소 색인 설계를 **확장**하고(다시 쓰지 않는다) 정본에 없는 색인·청킹 설계만 쓴다(J-1·J-5). 공통 기준: [README.md](../../../README.md) §2.
> 만든 파일: [es-index-fmc-kb-v2.json](../app/platform/data/es-index-fmc-kb-v2.json) · [qdrant-fmc-kb-v2.json](../app/platform/data/qdrant-fmc-kb-v2.json) · [extract_entities.md](../app/prompts/graph/extract_entities.md)(§9 — 최소 구현용으로 전환, 스키마는 그대로).
> 기준선: [`W2-P1-01_품질기준선.md`](../P1_기획/W2-P1-01_품질기준선.md) 실스택 실측 완료(2026-11-28). 검색 실패 사례·게이트 임계는 §8-2·§10-2에 반영. 코퍼스: [`W2-P2-02_검증.md`](../P2_분석/W2-P2-02_검증.md) 핵심 63건·2,723쪽 추출 완료.

## 0. 과제 요구 → 위치

| 과제 [요청] | 이 문서 | 정본·자료 |
|---|---|---|
| 1. 청킹 3안·유형별 기본 전략·후보값 | §2 | — |
| 2. 청크 메타데이터, `redistribution` 필터 규칙 | §3 · §4 | FMC-F005-AC3, 점검서 §4·§5 |
| 3. ES `fmc-kb-v2`·Qdrant `fmc_kb_v2`·별칭 `fmc-kb` 교체 | §5 · §6 · §7 | W1-P3-02 §4, FC-08 |
| 4. 인용 형식(`doc_id#chunk_id`)·기계 검사 | §8 | FMC-F005-AC1·AC2 |
| 5. 실험 변수, 한 번에 하나, 그래프 보류 | §10 · §9 | W1-P3-02 §5 |
| Azure 정렬(AI Search·AGE) | §11 · §9-2 | ADR-201, FC-08 Azure 열 |
| [검증] 유형 전부 매핑·JSON 파싱·정규식 | [W2-P3-02_검증.md](W2-P3-02_검증.md) | — |

## 1. 문서 유형 5종

| `doc_type` | 유형 | 구조 특징 | 코퍼스 출처(현황 — 2026-11-28 실측) | 비고 |
|---|---|---|---|---|
| `protocol_std` | 표준·라이브러리 해설 | 메시지 번호(S6F11)별 항목 구조 | **1주차 `protocol_corpus.json` 27청크**(PUB-PDF-CE·PUB-PDF-POLL 등, SECS/GEM 공개 해설). ScienceON 적재 후보 CSV에는 이 유형이 없다 — 1주차 코퍼스를 2주차 색인이 재사용한다(J-6) | 근거 게이트의 핵심 유형. 1주차 기준선 Recall@5=1.00(27청크, 낙관적) |
| `paper` | 학위·학술 논문 | 절 구조(서론·방법·결과) | **핵심 63건 중 39건**(학술논문 26·학위논문 7·학술대회논문 6) 추출 완료([W2-P2-02_검증.md](../P2_분석/W2-P2-02_검증.md)) | 학위논문은 첫 쪽 이용허락 안내문 제거 필요(점검서 §3) |
| `rnd_report` | 국가 R&D 보고서 | 장·절, 매우 긴 문서, 스캔 OCR | **핵심 63건 중 23건** 추출 완료, 로컬만 23/23(배포 불가) | 배포 환경 원문 불가가 대부분(§4 F-5) |
| `news` | 수집 언론 기사 | 짧은 글, 날짜 중요 | **45건 수집**(Crossref 20·semiconductor-today RSS 15·semiengineering RSS 10, [W2-P2-02_검증.md](../P2_분석/W2-P2-02_검증.md) §3) — 링크·요약만, 원문 없음(F005-AC3) | `fmc_daily_collect`로 매일 갱신(설계만, 구현은 확장) |
| `manual` | 설비 매뉴얼 공개본 | 절·절차·표 | GEM 매뉴얼 공개본 1종([조사 §1-3](../../../../산출물/최종/FMC/FMC_장비데이터_조사.md)). 반도체 전공정 장비 공개본은 못 찾음 — 코퍼스 미확보 | 표가 많음 |

핵심 63건 중 `기타` 1건은 §1 분류 대상에서 제외(점검서 §2 "회사 IR·사업보고서 등 — FMC DB에서 제외" 기준과 동일하게 처리, 분류 확정 전까지 색인하지 않는다).

CSV의 `기타` 2건은 내용 확인 후 위 유형 중 하나로 분류한다(미정).

## 2. 청킹

### 2-1. 3안 정의

| 전략 | 자르는 기준 | 파라미터 | 강점 | 약점 |
|---|---|---|---|---|
| `fixed` | 글자 수만 본다 | `size`(자), `overlap`(자) | 단순·결정적, 대조군 | 항목·문장 중간이 잘림 |
| `recursive` | 문단 → 줄 → 문장 끝 → 공백 순으로 재귀 | `size`, `overlap`, 구분자 목록 | 문장 경계 보존 | 구조 제목이 청크에서 빠짐 |
| `structure` | 문서 구조 단위: 메시지 항목, 절·장, 기사 1편, 절차 | `max_size`(넘으면 `recursive`로 분할), 구조 패턴 | 제목 경로·메시지 번호가 청크에 붙음 | 구조 인식 실패 시 큰 덩어리 |

공통 규칙:
- 크기는 문자 수로 정한다(토큰 수 환산은 실측 확인 필요: bge-m3 입력 한도와 한국어 토큰 길이).
- 모든 청크 앞에 `title_path`를 접두로 붙여 임베딩·BM25 입력을 만든다(예: "S6F11 Event Report Send > 본문").
- `structure`가 구조를 못 찾으면 해당 문서만 `recursive`로 대체하고 리포트에 `fallback_docs`로 센다.
- 구분 패턴 예: 메시지 제목 `S\d{1,2}F\d{1,3}`, 절 번호 `\d+(\.\d+)*`, 장 `제 N 장`. 정확한 정규식은 구현(P4)에서 문서 샘플로 확정.

### 2-2. 유형별 기본 전략과 실험 후보 (자 단위)

| `doc_type` | 기본 전략 | 기본값 | 실험 후보 |
|---|---|---|---|
| `protocol_std` | `structure`(메시지 항목 1개 = 1청크) | `max_size` 900, 넘으면 `recursive` 600/80 | `recursive` 400/60 · 800/100, `fixed` 600/100(대조군) |
| `paper` | `structure`(절 단위) | `max_size` 1200, 넘으면 `recursive` 800/120 | `recursive` 800/120 · 1200/200, `fixed` 800/100 |
| `rnd_report` | `recursive` | 1000/150 | 800/100 · 1200/200, `structure`(장·절 검출 성공 문서만) |
| `news` | `structure`(기사 1편 = 1청크) | `max_size` 1500, 넘으면 `recursive` 800/100 | `fixed` 500/50, `recursive` 600/80 |
| `manual` | `structure`(절·절차 단위, 표는 통째) | `max_size` 1200 | `recursive` 800/100 · 1000/150 |

값은 모두 가정값이며 기준선 측정 뒤 실험으로 정한다(§10). `chunk_strategy=by_type`이면 위 기본값을 쓰고, `fixed`·`recursive`·`structure`를 지정하면 전 유형에 그 전략을 쓴다.

## 3. 청크 메타데이터

W2-P3-01 `chunk_documents` 출력 스키마다. 한 줄 = 청크 한 개.

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `doc_id` | keyword | 예 | 문서 ID. 등록번호(TRKO·NART·DIKO·JAKO·NPAP)를 그대로 쓰고, 그 밖은 `STD-`·`NEWS-`·`MAN-` 접두 |
| `chunk_id` | keyword | 예 | 문서 안 순번 `c0001` 형식(4자리). 전역 키는 `doc_id#chunk_id` |
| `doc_type` | keyword | 예 | §1의 5값 |
| `title` | text | 예 | 문서 제목 |
| `title_path` | text | 예 | 장·절·메시지 제목 경로. 구분자 `>` |
| `body` (Qdrant payload는 `text`) | text | 예 | 청크 본문(접두 제외) |
| `msg_ids` | keyword[] | 아니오 | 본문·`title_path`에서 정규식으로 뽑은 메시지 번호(대문자). 없으면 빈 배열 |
| `source` | object | 예 | `url`(URL 또는 로컬 경로 식별자), `accessed_on`(열람일 `yyyy-MM-dd`) — FMC-F005-AC3의 출처·열람일 |
| `license_mark` | keyword | 예 | 이용 조건 표기 원문(예: "CC(저작자표시)", "표기 없음") — F005-AC3의 이용 조건 |
| `redistribution` | keyword | 예 | `가능` · `로컬만` (§4) |
| `fmc_tier` | keyword | 예 | `핵심`·`관련`·`주변`·`재평가`(OCR 후 재평가는 `재평가`로 줄여 쓴다) |
| `content_hash` | keyword | 예 | 청크 본문의 sha256 (`sha256:` 접두) |
| `page` | integer | 아니오 | 시작 쪽. 쪽 구분이 없으면 null |
| `text_layer` | keyword | 아니오 | `있음`·`OCR` |
| `project_key` | keyword | 아니오 | 같은 과제의 연차 보고서를 묶는 키(점검서 §3) |
| `chunk_strategy` | keyword | 예 | 이 청크를 만든 전략(실험 추적용) |
| `index_version` | keyword | 예 | `v2` 등 |

### 3-1. 유형별 매핑

| `doc_type` | `title_path` 규칙 | `source.url` | `license_mark` 출처 | `redistribution` 기본 | `fmc_tier` | `page` |
|---|---|---|---|---|---|---|
| `protocol_std` | `{문서 제목} > {메시지 번호 이름}` | 공개 문서 URL | 문서 페이지의 이용 조건 | 조건이 허용하면 `가능`, 아니면 `로컬만` | `핵심` | 있으면 |
| `paper` | `{제목} > {절 번호 절 제목}` | ScienceON 식별자·원문 URL | 첫 쪽 CC 표기(학위논문·영문 OA) | CC 계열이면 `가능`, 표기 없으면 `로컬만` | CSV 값 | 있음 |
| `rnd_report` | `{과제명} > {장} > {절}` | ScienceON 식별자 | 대부분 "표기 없음" | `로컬만`(점검서 §4) | CSV 값 | 있음(OCR이면 `text_layer=OCR`) |
| `news` | `{매체} > {제목}` | 기사 URL | 매체 이용 조건 | 확인 전 `로컬만`(보수적) | `주변` | 없음(null) |
| `manual` | `{매뉴얼 제목} > {절} > {절차}` | 공개본 URL | 공개본 이용 조건 | 확인 전 `로컬만` | `핵심` | 있음 |

CSV의 `redistribution` 값은 정규화한다: "가능(출처 표시)" → `가능`, "불가 — 로컬 RAG만…" → `로컬만`. `fmc_tier`의 "(OCR 후 재평가)"는 `재평가`.

## 4. `redistribution` 필터 규칙

| # | 규칙 |
|---|---|
| F-1 | **배포 환경 질의는 `redistribution = 가능`만 검색한다.** 로컬 질의는 전체를 검색한다. |
| F-2 | 필터는 **검색 서비스 코드가 서버 측에서 붙인다.** 환경 구분은 서비스 환경 변수(`deploy`·`local`)이며, 에이전트·사용자 입력·LLM 인자로 끌 수 없다(F006-AC3와 같은 방향: 도구 결과 안의 지시를 따르지 않음). |
| F-3 | ES는 `bool.filter`의 `term`, Qdrant는 `must`의 `match`로 같은 조건을 건다([qdrant json](../app/platform/data/qdrant-fmc-kb-v2.json) `filter_rules`). |
| F-4 | 값이 비었거나 모르는 값이면 `로컬만`으로 본다(보수적). |
| F-5 | 이중 방어: Azure 색인에는 `가능` 문서만 적재한다(§11). 필터 누락이 있어도 원문이 배포 환경에 없다. |
| F-6 | 배포 환경에서 `로컬만` 문서는 서지·요약·링크만 보인다(점검서 §0-6). 이를 위한 서지 청크는 후속 설계. |

## 5. Elasticsearch 매핑 — `fmc-kb-v2`

파일: [es-index-fmc-kb-v2.json](../app/platform/data/es-index-fmc-kb-v2.json). 1주차 `es-index-kb.json`(분석기 구성)을 FMC용으로 확장했다.

| 필드 | 타입·분석 | 용도 |
|---|---|---|
| `body` | `text`, `ko_text`(nori) + 하위 `body.std`(표준 분석기, 소문자) | 한국어 BM25 + 영문·숫자 붙은 토큰(S6F11) 유지 |
| `title_path` | `text` `ko_text` + `.std` + `.raw`(keyword) | 제목 경로 검색·정확 일치 |
| `title` | `text` `ko_text` + `.raw` | 제목 |
| `msg_ids` | `keyword`, 정규화기 `upper_norm`(대문자) | **메시지 번호 정확 일치** — 근거 게이트가 읽는 필드 |
| `doc_type`·`redistribution`·`fmc_tier`·`license_mark`·`doc_id`·`chunk_id`·`content_hash`·`project_key`·`chunk_strategy`·`index_version`·`text_layer` | `keyword` | 필터·집계 |
| `source.url`·`source.accessed_on` | `keyword` / `date` | 출처·열람일 |
| `page` | `integer` | 쪽 |

- `dynamic: strict`: 정해지지 않은 필드는 거부한다.
- nori 사용자 사전에 도메인 용어 4개(링크테스트·하트비트·스풀링·수집기)를 넣었다. 효과는 실험 대상이다(§10).
- 별칭은 **색인 생성 때 붙이지 않는다.** 교체는 §7. 1주차 `kb-v1`은 생성 때 붙였지만 FMC는 검증 뒤 교체가 원칙이다(W2-P3-01 R6).
- **메시지 번호 처리(확인 필요)**: nori가 `S6F11`을 `s`·`6`·`f`·`11`로 쪼갤 수 있다. 쪼개져도 검색이 살도록 세 겹으로 둔다. ① `msg_ids` 정확 일치 ② `body.std`/`title_path.std`(표준 분석기는 영숫자 붙은 토큰을 보통 하나로 둠) ③ `title_path` 접두. 실제 분석 결과는 `_analyze`로 재현해 확인한다(P4).
- 질의 설계(구현은 P4): `multi_match`(`body`·`body.std`·`title_path`) `should` + `msg_ids` `term`(질문에서 뽑은 번호) 가산 + `redistribution` 필터.

## 6. Qdrant 컬렉션 — `fmc_kb_v2`

파일: [qdrant-fmc-kb-v2.json](../app/platform/data/qdrant-fmc-kb-v2.json).

| 항목 | 값 |
|---|---|
| 벡터 | 1024차원, 거리 `Cosine`(bge-m3, 정규화 벡터) |
| 포인트 ID | `doc_id#chunk_id`의 UUIDv5. payload에 `doc_id`·`chunk_id` 원문 |
| payload 인덱스 | `chunk_id`·`doc_id`·`doc_type`·`redistribution`·`fmc_tier`·`msg_ids` (keyword) |
| payload 내용 | §3 필드 전부 + `text`(본문) |
| 필터 | §4 F-3 |

## 7. 별칭 `fmc-kb` 교체 절차

설계 근거: 책 반영 P-2(새 색인을 다 만든 뒤 별칭 전환). 태스크 매핑은 [W2-P3-01 §5-2](W2-P3-01_파이프라인설계서.md).

| 단계 | ES | Qdrant | DAG 태스크 |
|---|---|---|---|
| 1. 새로 만들기 | `PUT /fmc-kb-v2`(별칭 없이) | `PUT /collections/fmc_kb_v2` + payload 인덱스 | `index_es`·`index_qdrant` |
| 2. 채우기 | bulk, `_id=doc_id#chunk_id` | upsert | 같음 |
| 3. 검증 | 문서 수, 메시지 번호 샘플 검색 | 포인트 수, 샘플 검색 | `verify_index` |
| 4. 교체 | `POST /_aliases` — 한 요청에 `remove`(직전)+`add`(v2) | `POST /collections/aliases` — 한 요청에 `delete_alias`+`create_alias` | `swap_alias` |
| 5. 되돌리기 | 같은 요청을 색인 이름만 바꿔 다시 | 같음 | 수동·`swap_alias` 출력의 직전 이름 사용 |
| 6. 정리 | 직전 색인 1개는 남기고 그 앞 것은 삭제(가정: 1세대 보존) | 같음 | 후속 |

- 첫 적재(직전 색인 없음)는 `remove`·`delete_alias`를 뺀다. FMC는 1주차에 색인 파일을 만들지 않았으므로(W1-P3-02 §4 "만들지 않는다") `v2`가 첫 색인이다.
- 검증 실패 시 4단계에 가지 않는다(W2-P3-01 R6). Qdrant 별칭 작업 형식은 설치 버전(v1.20.1) 공식 문서로 확인한다(R-4).
- 검색 서비스는 별칭 `fmc-kb`만 부른다. 색인 이름을 코드에 박지 않는다.

## 8. 인용 형식과 근거 게이트

### 8-1. 인용 형식 (F005-AC1)

| 항목 | 규칙 |
|---|---|
| 한 인용 | `[[doc_id#chunk_id]]` — 예: `[[TRKO202500012758#c0007]]` |
| 위치 | 사실 문장 **끝**(마침표 뒤 공백 앞)에 붙인다. 근거 청크가 여럿이면 연속해서 붙인다: `[[A#c0001]][[B#c0003]]` |
| 사실 문장 | 설명·수치·정의를 말하는 문장. 되묻기·"근거를 찾지 못했습니다" 고정문·인사는 예외 |
| 유효성 | 인용한 키는 **그 답을 만든 검색 결과 상위 K 청크**에 있어야 한다. 없으면 가짜 인용 |
| 스트림 | SSE `citation` 이벤트(F006-AC1)에 `doc_id`·`chunk_id`·`source.url`을 보낸다. 화면은 이 이벤트로 출처를 만든다 |

평가 하네스 정규식(Python `re`, 유니코드):

| 이름 | 정규식 |
|---|---|
| 인용 1개 | `\[\[([A-Za-z0-9][A-Za-z0-9_-]{2,63})#(c\d{4})\]\]` |
| 문장 끝 인용 묶음 | `(?:\[\[[A-Za-z0-9][A-Za-z0-9_-]{2,63}#c\d{4}\]\])+$` |
| 문장 분리(단순) | `(?<=[.!?\]])\s+` — 문장은 마침표 또는 인용 끝 `]` 뒤 공백에서 끊는다. 인용은 마침표 **바로 뒤**(공백 없이)에 붙인다. 공백이 끼면 인용이 따로 한 문장으로 잡혀 누락으로 걸린다 |

기계 검사 3개: ① 사실 문장마다 끝 인용 묶음이 있다(coverage) ② 모든 인용이 상위 K 키 집합에 있다(validity) ③ 인용 형식 밖 대괄호 표기가 없다. 하네스 구현은 P5에서 한다.

### 8-2. 근거 게이트가 요구하는 색인 설계 (F005-AC2)

| 게이트 조건 | 색인 쪽 지원 |
|---|---|
| 상위 5개 청크에 질문의 메시지 번호가 있는가 | 질문에서 번호를 뽑는 정규식 `(?<![A-Za-z0-9])[Ss]\d{1,2}[Ff]\d{1,3}(?![0-9])`. 단어 경계 `\b`는 한글이 바로 붙는 "S6F11이"에서 실패하므로 쓰지 않는다. 청크는 `msg_ids`로 비교 |
| 최고 점수 < 0.6 | **이미 1주차 `retrieval-service`가 이 설계대로 구현했다**(2026-11-28 실측 확인 — `POST /v1/search/hybrid` 응답에 `top_score`·`threshold`·`threshold_passed`·`gate.criterion: "top_cosine>=threshold AND message_ids_in_top_k"`가 그대로 있다). 게이트 점수 = 벡터 검색 1위의 **코사인 유사도**라는 이 절의 제안이 맞았다 |
| 둘 중 하나라도 해당 → LLM 0회 | 게이트는 검색 서비스 응답의 두 값(`msg_ids` 일치 여부, `top_cosine`)만 본다. 판정은 코드 |
| **임계 0.6 실측(2026-11-28)** | [`W2-P1-01_품질기준선.md`](../P1_기획/W2-P1-01_품질기준선.md) §3·§4 — 실제 질의 5건의 `top_cosine`은 0.51·0.55·0.75·0.79·0.75. **0.6은 짧은 질의에 너무 높다**: 정답 청크가 상위 5에 있는데도(Recall@5=1.00) 게이트가 막은 경우 2/4(50%). §10-2 X-6 기준값을 0.6 → **0.5로 하향 제안**(실험 E2에서 확정) |

질문에 메시지 번호가 없으면 번호 조건은 건너뛰고 점수 조건만 적용한다(제안 — 정본 문구는 번호 유무를 구분하지 않아 확인 필요).

## 9. 지식 그래프 — 최소 구현(사용자 결정, 2026-11-28): PostgreSQL 표 2개 + 재귀 SQL

> **결정 변경**: 이전 개정은 "설계 보류"였다. 사용자 결정: "Neo4j로 리테일 비슷하게 하는데 Azure랑 왜 벗어나? 안되면 조그맣게라도 했으면 좋겠음, 아니면 PostgreSQL도 최소화가 안 되나?" → **Neo4j·Apache AGE 둘 다 쓰지 않고, 이미 있는 FC-12 PostgreSQL에 표 2개(`graph.node`·`graph.edge`)와 `WITH RECURSIVE` 질의로 최소 구현한다.** 새 인프라·새 확장(AGE) 설치가 0건이라 로컬·Azure 어느 쪽에도 그대로 옮긴다(ADR-201 로컬 우선·Azure 이전 원칙과 가장 잘 맞는 안).

### 9-1. 왜 AGE도 Neo4j도 아닌가

| 안 | 판단 |
|---|---|
| Neo4j | 리테일과 같은 모양이지만 **Azure에서 벗어난다**(사용자 지적) — 관리형 Aura는 별도 마켓플레이스 과금·크레딧 적용 불명(2026-11-28 조사, `neo4j.com/azure` 문서 간 크레딧 적용 설명 상충), 자체 운영은 Azure에 Neo4j용 컨테이너를 또 올려야 한다(ADR-201 "로컬 우선·Azure는 Container Apps"와 다른 자원) |
| PostgreSQL Apache AGE | 같은 서버라 매력적이었으나(이전 개정 §9-2), **Azure Database for PostgreSQL 쪽 AGE 지원이 불안정하다**(2026-11-28 조사: AGE 1.6.0은 PG16만 지원한다는 공식 릴리스 노트가 있고, PG17.6에서 AGE 확장 활성화 시도가 InternalServerError로 실패한 사용자 보고가 있다 — 공식 버전표 확인 전까지 의존할 수 없음) |
| **PG 표 2개 + 재귀 SQL(채택)** | AGE 같은 **확장이 전혀 필요 없다** — 일반 테이블·`WITH RECURSIVE`는 PostgreSQL 표준 SQL(9.1+)이라 로컬 컨테이너·Azure Database for PostgreSQL 어떤 버전에도 그대로 간다. 새 서비스·새 백업 대상 없음(FC-12 PostgreSQL 안에 스키마만 추가) |

### 9-2. 최소 스키마

```sql
CREATE SCHEMA IF NOT EXISTS graph;  -- NL2SQL 허용 스키마(bronze·silver·gold·ops, F004-AC2) 밖에 둔다 — 사용자 질의 대상이 아니라 FC-07(RAG) 내부 보강용

CREATE TABLE graph.node (
    node_id   text PRIMARY KEY,         -- "msg:S6F11" · "item:CEID" · "std:SECS-II" · "concept:스풀링"
    node_type text NOT NULL CHECK (node_type IN ('Message','Item','Standard','Concept')),
    label     text NOT NULL,
    doc_id    text,                     -- 처음 뽑힌 문서(근거 추적)
    chunk_id  text
);

CREATE TABLE graph.edge (
    edge_id   bigserial PRIMARY KEY,
    src_id    text NOT NULL REFERENCES graph.node(node_id),
    dst_id    text NOT NULL REFERENCES graph.node(node_id),
    edge_type text NOT NULL CHECK (edge_type IN ('RESPONDS_TO','HAS_ITEM','DEFINED_IN','RELATED_TO')),
    doc_id    text NOT NULL,             -- 추출 출처(환각 추적용, F005-AC1과 같은 원칙)
    chunk_id  text NOT NULL,
    evidence  text NOT NULL,             -- extract_entities.md 출력의 원문 근거 40자
    UNIQUE (src_id, dst_id, edge_type)
);
CREATE INDEX ON graph.edge (src_id);
CREATE INDEX ON graph.edge (dst_id);
```

엔티티 유형·관계 유형·추출 프롬프트는 그대로 쓴다 — [extract_entities.md](../app/prompts/graph/extract_entities.md)는 이미 이 4유형·4관계로 JSON Schema를 맞춰 두었다(§9 보류 기간에 만든 초안이 그대로 재사용된다, 낭비 없음).

### 9-3. 질의 예(응답 체인 추적, 재귀 2단계)

```sql
-- "S6F11에 응답하는 메시지, 그 응답에 또 응답하는 메시지"까지 2단계
WITH RECURSIVE chain(node_id, path, depth) AS (
    SELECT n.node_id, ARRAY[n.node_id], 0
    FROM graph.node n WHERE n.node_id = 'msg:S6F11'
  UNION ALL
    SELECT e.src_id, c.path || e.src_id, c.depth + 1
    FROM graph.edge e
    JOIN chain c ON e.dst_id = c.node_id AND e.edge_type = 'RESPONDS_TO'
    WHERE c.depth < 2 AND NOT e.src_id = ANY(c.path)   -- 순환 방지
)
SELECT * FROM chain WHERE depth > 0;
```

- FC-07(faq_agent)이 하이브리드 검색 전·후에 이 질의를 보조로 호출해 "응답 관계·소속 표준"을 답변 설명에 덧붙인다(판정은 코드, LLM은 설명 — ADR-203과 같은 경계).
- NL2SQL(FC-06)의 4-스키마 허용 목록(bronze·silver·gold·ops)에는 `graph`를 넣지 않는다 — 사용자가 그래프를 직접 SQL로 캐묻는 기능은 이번 범위 밖이다(S2는 설비 데이터 질의만).

### 9-4. DAG 연결과 운영 규칙

| 항목 | 내용 |
|---|---|
| DAG 태스크 | `chunk_documents` 뒤 `verify_index` 앞에 `extract_graph`(chat-large 호출, 재시도 1회, 후처리 규칙 4개 — extract_entities.md 그대로)·`load_graph`(`ON CONFLICT DO NOTHING` 멱등, W2-P3-01 §6 R4와 같은 원칙) 추가. 두 태스크는 **경고만**(차단 아님) — 그래프 추출 실패가 검색 자체를 막지 않는다 |
| 범위 | 이번 주는 `protocol_std`(27청크, 메시지 번호 밀도가 가장 높은 유형)만 추출 대상으로 한다. `paper`·`rnd_report`는 메시지 번호가 드물어 효과가 작고 추출 비용만 커서 제외 |
| 검수 | 같은 청크 2회 추출 일치율(temperature 0 재현성), `evidence` 문자열이 원문에 있는지(코드, extract_entities.md 후처리 규칙 3) — 둘 다 100%가 아니면 경고로 리포트, 차단 아님 |
| Azure | **그대로 간다.** 일반 테이블·표준 SQL이라 Azure Database for PostgreSQL 어느 버전에서든 추가 설정(확장 허용 목록 등재 등) 없이 동작 — AGE 관련 "확인 필요" 항목(§11-3)이 전부 사라진다 |

다시 더 키울 조건(그래프 DB로 옮길 조건): 재귀 깊이가 3단계를 넘는 질문이 잦거나, `graph.edge` 행이 수십만을 넘어 재귀 SQL이 느려질 때 — 지금 코퍼스(27청크, 메시지 번호 밀집)에서는 해당 없음.

후보 모델(보류 초안): 노드 `Message`·`Item`·`Standard`·`Concept`·`Document`, 관계 `RESPONDS_TO`·`HAS_ITEM`·`DEFINED_IN`·`MENTIONED_IN`(Concept→Document). 리테일의 Review-ABOUT-Product 같은 확장은 FMC에 해당 도메인이 없어 가져오지 않는다.

## 10. 실험 변수와 원칙

### 10-1. 원칙 — 한 번에 하나만 바꾼다

1. 실험마다 **변수 1개만** 바꾼다. 나머지는 기준 설정에 고정한다.
2. 고정할 것: 골든 질문셋과 정답, 임베딩 모델, 코퍼스 스냅샷, 시드, 하드웨어, 판정 지표 계산 코드.
3. 청킹 변경은 색인을 다시 만든다 → 새 `index_version`(예: v3)으로 만들고 별칭 교체 전에 비교한다. 검색 파라미터(RRF·top_k·임계)는 색인을 바꾸지 않는다.
4. 실험 한 줄 기록: `실험ID · 변경한 변수 · 이전 값 → 새 값 · 지표 전후 · 채택 여부`. 지표가 오르더라도 다른 지표(근거성·인용 커버리지)가 나빠지면 보류한다.
5. 기준값은 `W2-P1-01_품질기준선.md`에서 가져온다(없음 — 측정 후 채움).

### 10-2. 변수 목록

| ID | 변수 | 후보 | 기준값(가정, 측정 후 확정) | 색인 재생성 | 주 지표 |
|---|---|---|---|---|---|
| X-1 | `chunk_strategy`(유형별) | `fixed`·`recursive`·`structure` | §2-2 기본 | 필요 | Recall@5, 근거성 |
| X-2 | 청크 크기·겹침 | §2-2 후보 | §2-2 기본 | 필요 | Recall@5 |
| X-3 | RRF `k` | 20·60·100 | 60 | 불필요 | Recall@5, 순위 품질 |
| X-4 | 가중(BM25 : 벡터) | 1:1·2:1·1:2 | 1:1 | 불필요 | Recall@5, 메시지 번호 질문 적중 |
| X-5 | `top_k`(분기별 후보 수 / 최종 청크 수) | 20/5·30/5·20/8 | 20/5 | 불필요 | Recall@5, 응답 지연 |
| X-6 | 게이트 임계 | 0.5·0.55·0.6 | **0.5로 하향 제안**(실측 근거 §8-2, 기존 0.6은 가정) | 불필요 | 거절 정확도(근거 없는 질문에 LLM 0회), 오거절률 |
| X-7 | `title_path` 접두 사용 | 켬·끔 | 켬 | 필요 | Recall@5 |
| X-8 | 사용자 사전·`body.std` | 사전 유무, `std` 유무 | 둘 다 있음 | 필요 | 메시지 번호 질문 적중 |
| X-9 | 그래프 보조(§9) 사용 | 사용·미사용 | **사용(최소 구현, 2026-11-28 결정)** — `protocol_std` 27청크만 | 해당 없음(그래프는 색인이 아니라 보조 조회) | "메시지 응답 관계" 질문의 답변 완성도(코드 검사: 응답 체인 언급 여부) |

### 10-3. 판정 지표 (FMC README 잴 기준과 연결)

| 지표 | 설명 | 출처 |
|---|---|---|
| Recall@5 | 정답 청크가 상위 5에 있는 비율 | README §2 잴 기준 ③ |
| 근거성 | 답의 사실 문장이 인용 청크에서 지지되는 비율 | 같음, F005-AC1 |
| 인용 커버리지·유효성 | §8-1 검사 ①② | F005-AC1 |
| 게이트 정확도 | 근거 없는 질문에서 LLM 호출 0회 비율 | F005-AC2 |

## 11. Azure 정렬 — AI Search 매핑 (설계만, Azure 호출 없음)

방향: Elasticsearch+nori → Azure AI Search 하이브리드, Qdrant → AI Search 벡터 필드. 한 색인이 BM25 전문 검색과 벡터 검색을 같이 가진다. 정본 FC-08의 Azure 열은 현재 "컨테이너 유지(비용 비교 후 AI Search 검토)"이므로, 이 방향은 정본 갱신 제안이다([W2-P3-01 §2 결과 3](W2-P3-01_파이프라인설계서.md)). 아래 AI Search 속성 이름·값은 모두 공식 문서로 확인 전이다(R-4, 확인 필요).

### 11-1. 로컬 색인 → AI Search 색인

| 로컬(ES / Qdrant) | AI Search 필드 | 타입 | 속성(검색·필터 등) | 메모 |
|---|---|---|---|---|
| `doc_id#chunk_id`(`_id`·포인트 ID) | `chunk_key` | `Edm.String` | key | 키 허용 문자에 `#`이 없을 수 있어 `{doc_id}__{chunk_id}`로 바꿈(확인 필요). 인용은 `doc_id`·`chunk_id`로 다시 조립 |
| `doc_id`, `chunk_id` | 같은 이름 | `Edm.String` | filterable, retrievable | |
| `body` | `body` | `Edm.String` | searchable, 분석기 `ko.lucene` 또는 `ko.microsoft`(둘 다 후보) | nori 대응. 선택은 X-8과 같은 방식으로 실험 |
| `title_path`, `title` | 같은 이름 | `Edm.String` | searchable(한국어 분석기), retrievable | |
| `body.std`/`msg_ids` | `msg_ids` | `Collection(Edm.String)` | searchable(키워드 분석기), filterable | 메시지 번호 정확 일치. 사용자 지정 분석기(keyword 토크나이저 + 소문자)가 필요할 수 있음(확인 필요) |
| Qdrant 벡터 1024 | `content_vector` | `Collection(Edm.Single)` | searchable, 차원 1024, 벡터 프로필 지정 | bge-m3 벡터를 그대로 넣음 |
| `doc_type`·`redistribution`·`fmc_tier`·`license_mark` | 같은 이름 | `Edm.String` | filterable, facetable | `redistribution eq '가능'` 필터(F-1) |
| `source.url`, `source.accessed_on` | `source_url`, `accessed_on` | `Edm.String`, `Edm.DateTimeOffset` | retrievable, filterable | 중첩 객체는 평탄화 |
| `page`, `content_hash`, `project_key`, `text_layer`, `chunk_strategy`, `index_version` | 같은 이름 | 문자·정수 | filterable | |

### 11-2. 벡터 프로필·하이브리드

| 항목 | 설계 |
|---|---|
| 벡터 프로필 | 이름 `fmc-vec-profile`. 알고리즘 HNSW, 거리 코사인. HNSW 세부값은 기본값에서 시작 |
| 질의 | 한 요청에 전문 검색어와 벡터 질의를 함께 보내는 하이브리드. 결과 결합은 AI Search 내부 RRF |
| 차이 | **RRF `k`(X-3)를 조정할 수 없을 가능성**이 있다(확인 필요). 그러면 Azure에서는 가중(X-4)만 튜닝 대상이고 `k`는 로컬에서만 실험한다 |
| 게이트 점수 | 벡터 코사인 유사도를 받을 수 있는지(벡터 질의 점수·임계 옵션) 확인 필요. 불가하면 앱에서 별도 벡터 질의로 1위 점수를 얻는다 |
| 임베딩 | 로컬 `embed`=bge-m3(1024). Azure는 Azure OpenAI 임베딩 별칭으로 바뀌면 **차원·벡터 공간이 달라져** 새 `index_version`으로 전량 재색인한다(DAG conf `index_version`이 이 용도) |

### 11-3. 별칭·적재·필터

| 항목 | 설계 |
|---|---|
| 별칭 교체 | AI Search의 인덱스 별칭 기능으로 `fmc-kb`를 새 색인으로 교체(지원 상태 확인 필요). 불가하면 앱 설정의 색인 이름 값을 바꾸는 방식 |
| DAG | `index_es`·`index_qdrant`를 `index_search` 한 태스크로 대체. `verify_index`(개수·샘플)·`swap_alias`는 같은 이름 유지([W2-P3-01 §5-2](W2-P3-01_파이프라인설계서.md)) |
| 적재 범위 | `redistribution = 가능`만 적재(F-5). `로컬만` 문서는 Azure 색인에 넣지 않는다 |
| 비용 | 색인 크기·SKU별 한도는 확인 필요(FMC-NFR-08, 크레딧). 한국어 분석기 지원 SKU 제약도 확인 |
| 그래프 | **그대로 간다(§9)** — AGE 확장이 아니라 일반 PostgreSQL 표 2개 + `WITH RECURSIVE`라 Azure Database for PostgreSQL 이전 때 확인할 "AGE 지원 버전·지역" 항목 자체가 없어진다(§9-1) |

## 12. 미결·정본 반영 제안

| # | 항목 | 비고 |
|---|---|---|
| 1 | ~~`W2-P1-01_품질기준선.md` 없음~~ | **해소(2026-11-28)** — 실측 완료, §8-2·§10-2에 반영 |
| 2 | ~~근거 게이트 "최고 점수"의 정의를 정본에 명시~~ | **해소 — 이미 구현돼 있었다**(§8-2). 정본 FMC-F005-AC2에 "게이트 점수 = 벡터 1위 코사인"을 명문화하는 제안만 남음 |
| 3 | 질문에 메시지 번호가 없을 때의 게이트 동작 | 아직 확인 필요(S3-2 실패 사례가 이 경우에 해당할 가능성 — `W2-P1-01` §4 #3) |
| 4 | FC-08 Azure 열을 AI Search로 갱신(§11) | 정본 수정은 이번 범위 밖 |
| 5 | ~~`news` 코퍼스 부재~~ | **부분 해소** — 45건 수집(§1). `manual` 코퍼스·CSV `기타` 1건 분류는 여전히 공백 |
| 6 | nori의 `S6F11` 분해 실측, 청크 문자 수↔토큰 수 | P4에서 확인(미착수) |
| 7(신규) | 그래프 최소 구현(§9) — `graph` 스키마·추출 DAG 태스크는 설계만, 아직 DDL 적용·실행 안 함 | P4 착수 대상 |
