# W1-P4-E2E 실연동 기록 — 게이트웨이 경유 S1~S4 (서비스 5개 + 클러스터 저장소)

| 항목 | 내용 |
|---|---|
| 문서 ID | FMC-W1-P4-E2E-실연동 |
| 주차·단계 | 1주차 · P4 개발 |
| 작성일 | 2026-11-27 (RUN_TS 2611272103) |
| 입력(근거) | [W1-P4-01_검증](W1-P4-01_검증.md) §3(주소·포트포워드·Secret), [W1-P4-02 api-gateway](W1-P4-02_검증_api-gateway.md)·[chat-service](W1-P4-02_검증_chat-service.md)·[fmc-data](W1-P4-02_검증_fmc-data.md), [W1-P4-03](W1-P4-03_검증.md), [W1-P4-04](W1-P4-04_검증.md) §5(미실행 S1~S4), 계약 [`chat.yaml`](../P3_설계/api/chat.yaml)·[`fmc-data.yaml`](../P3_설계/api/fmc-data.yaml), 질문 4가지 [README §2](../../../README.md) |
| 상태 | 검증 |

> 환경: macOS, k3d `retail` 클러스터(FMC 저장소 `fmc-store`, 공유 LiteLLM `ai/ai-gateway`), 서비스 5개는 **호스트에서 직접 실행**(jar·`uv run`), 저장소는 port-forward. 모델은 LiteLLM 별칭 `chat-small`·`chat-large`·`embed`(W1-P4-01 D-5).
> 비밀(R-3): `fmc-app/fmc-app-secrets`(POSTGRES_PASSWORD·LITELLM_MASTER_KEY)·`fmc-app/fmc-ro`(FMC_RO_PASSWORD)를 `kubectl get secret … | base64 -d` 명령 치환으로 셸 환경 변수에만 넣었다(화면·파일·명령줄 인자 출력 없음). 끝에 로그·산출물 127개 파일에서 비밀 값 일치 0건 확인.

## 과제 요구 → 위치 (J-3)

| 요구(이번 작업 지시) | 위치 | 결과 |
|---|---|---|
| 저장소 port-forward, 시드 `/ingest/seed` → 클러스터 ES·Qdrant(fmc-kb) | §1 ①②, §2 | PASS 27청크 |
| fmc-data가 판정할 경로 데이터(적재·판정 Job `fmc_data.loader`) | §1 ③, §2 | PASS 6,412건·알람 11건 |
| 서비스 5개 기동(fmc-data 8082·retrieval 8001·fmc-agent 8000·chat 8081·gateway **18080**) | §1 ④ | PASS 헬스 5/5 |
| 게이트웨이 `POST /api/chat/stream` S1~S4 표 | §3 | S1·S3·S4 PASS, S2 **되묻기·거절 아님**(§4 F-1) |
| `GET /api/fmc/equipment`·`/path` 게이트웨이 경유 | §2 | PASS |
| 끝나고 프로세스·port-forward 정리 | §1 ⑥ | PASS |

## 1. 실행한 명령

경로 기준 `jang_retail-chatbot/실습산출물/1주차`, `SV=app/services`.

```bash
# ① 저장소 port-forward (W1-P4-01 §3 표 그대로)
kubectl port-forward -n fmc-store svc/postgresql 15432:5432 &
kubectl port-forward -n fmc-store svc/elasticsearch 19201:9200 &
kubectl port-forward -n fmc-store svc/qdrant 16335:6333 &
kubectl port-forward -n ai svc/ai-gateway 14001:4000 &
# 비밀 → 환경 변수(값 출력 없음). FMC_PG_DSN 은 같은 셸에서 POSTGRES_PASSWORD 를 URL 인코딩해 조립
export POSTGRES_PASSWORD="$(kubectl get secret -n fmc-app fmc-app-secrets -o jsonpath='{.data.POSTGRES_PASSWORD}' | base64 -d)"   # LITELLM_MASTER_KEY·FMC_RO_PASSWORD 같은 방식
# ③ 적재·판정 Job (새 run_id, 기존 fmc-load 실행은 그대로 둠)
(cd $SV/fmc-data && uv run --frozen python -m fmc_data.loader --sim-out ../fmc-simulator/sample --run-id e2e-sample --quiet)
# ④ 서비스 기동
(cd $SV/fmc-data && FMC_CLOCK=data FMC_RUN_ID=e2e-sample uv run --frozen uvicorn fmc_data.main:app --port 8082)
(cd $SV/retrieval-service && ES_URL=http://127.0.0.1:19201 QDRANT_URL=http://127.0.0.1:16335 AI_GATEWAY_URL=http://127.0.0.1:14001 \
   uv run --frozen uvicorn retrieval_service.main:app --port 8001)
(cd $SV/fmc-agent && AI_GATEWAY_URL=http://127.0.0.1:14001 FMC_DATA_URL=http://127.0.0.1:8082 RETRIEVAL_URL=http://127.0.0.1:8001 \
   NL2SQL_PG_HOST=127.0.0.1 NL2SQL_PG_PORT=15432 NL2SQL_PG_DB=fmc uv run --frozen uvicorn app.api:app --port 8000)
SERVER_PORT=8081 DB_URL=jdbc:postgresql://127.0.0.1:15432/fmc AGENT_URL=http://127.0.0.1:8000 AI_GATEWAY_URL=http://127.0.0.1:14001 \
   java -jar chat-service-0.1.0.jar          # build/libs 의 jar 를 임시 폴더로 복사해 실행(다른 세션의 clean 빌드와 충돌 방지)
SERVER_PORT=18080 CHAT_SERVICE_URL=http://127.0.0.1:8081 FMC_DATA_URL=http://127.0.0.1:8082 CORS_ALLOWED_ORIGINS=http://localhost:5183 \
   java -jar api-gateway-0.1.0.jar           # 호스트 8080 은 리테일 k3d LB 가 씀 → 18080
# ② 시드 색인
curl -XPOST localhost:8001/ingest/seed -H 'X-Request-Id: e2e-ingest-1'
# ⑤ 시나리오 호출(게이트웨이 경유, 표준 라이브러리 SSE 클라이언트 — 원문 저장·첫 token/전체 ms 측정)
python3 e2e.py S1 "3번 설비 데이터가 안 와요"     # S2·S3a·S3b·S4·S2b 같은 방식, X-Request-Id: e2e-<tag>
curl localhost:18080/api/fmc/equipment ; curl localhost:18080/api/fmc/equipment/EQP-03/path ; curl 'localhost:18080/api/fmc/alerts?limit=20'
# S4 전후 쓰기 확인
kubectl exec -n fmc-store postgresql-0 -- psql -U postgres -d fmc -Atc \
  "select count(*) from ops.alert; select n_tup_ins,n_tup_upd,n_tup_del from pg_stat_user_tables where schemaname='ops' and relname='alert'"
# ⑥ 정리: 서비스 5개·port-forward 4개 종료 → lsof 로 8000·8001·8081·8082·18080·15432·19201·16335·14001 LISTEN 0 확인
```

`e2e.py`·SSE 원문(`S*.sse.txt`)·요약(`S*.json`)·서비스 로그는 세션 임시 폴더에 두었다(저장소에 넣지 않음). 원문 중 S1·F2(S2b)·S4 세 개는 fmc-web 시험 자료로 복사했다: [`app/services/fmc-web/src/api/real/fixtures/`](../app/services/fmc-web/src/api/real/fixtures/).

## 2. 결과 — 기동·데이터·게이트웨이 조회

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| 헬스 5개 | 모두 ok/UP | PASS — fmc-data `postgres:ok` · retrieval `elasticsearch·qdrant·ai_gateway:ok` · fmc-agent `graph·llm_key·catalog:ok` · chat `/healthz ok` · gateway readiness `UP` | curl |
| chat-service Flyway(클러스터 PG) | 기동 성공 | PASS — `<< Flyway Baseline >>`(0) → V1 init → V2 message executed sql, 모두 success | `chat.flyway_schema_history` |
| 시드 색인 `/ingest/seed` | ES·Qdrant 같은 수, 거부 0 | PASS — ES 27 · Qdrant 27 · `with_msg_id` 10 · rejected 0 · 2.1초 | 응답 JSON, `fmc-kb/_count` 27, `points_count` 27 |
| 적재·판정 Job(run `e2e-sample`) | 적재 > 0, 알람 기록 | PASS — 적재 6,412 · 중복 0 · 거부 0 · **ops.alert 11행**(W1-P4-02 fmc-data `sample` 결과와 같은 수) | loader 출력 |
| `GET /api/fmc/equipment`(게이트웨이) | 200, X-Request-Id 보존 | PASS — 200, `X-Request-Id: e2e-eq` 그대로. EQP-03·EQP-07 `worst_state ok`, `value_alarm true`, `as_of 2026-01-05T00:06:55Z`, `simulated true` | `gw-eq.json` |
| `GET /api/fmc/equipment/EQP-03/path` | 200, 구간 3개 | PASS — EQP-03·LINK-03·COL-01 모두 ok(경과 4.8~5.0초), 진단 "EQP-03: 모든 구간 정상" | `gw-path.json` |
| `GET /api/fmc/alerts?limit=20` | 200, 5항목 | PASS — 11행(설비·구간·이전·이후·시각·메시지), 최신 `#11 LINK-03 down→ok 00:05:10Z` | `gw-alerts.json` |
| X-Request-Id 전파 | 게이트웨이 → chat → agent → fmc-data | PASS — `e2e-S1` 이 gateway 1·chat 4·fmc-agent 10·fmc-data 2 줄에 같은 값 | 서비스 로그 |
| CORS | 5183 허용, 다른 출처 거부 | PASS — `OPTIONS` Origin 5183 → 200, `POST` Origin 5184 → **403**(§4 F-6) | curl |

판정 시각은 `FMC_CLOCK=data`(끝난 재생의 마지막 적재 시각 00:06:55Z = KST 09:06:55)라 지금은 **두 설비 모두 경로 정상**이고 끊김은 알람 이력(LINK-03 00:04:45 끊김 → 00:05:10 복귀)에만 남아 있다. "지금 끊긴" 화면은 목업(SCR-01 linkdown)과 fmc-data 단위·적중 시험(W1-P4-02)이 맡는다.

## 3. 결과 — S1~S4 (게이트웨이 `POST /api/chat/stream`, `mode=operator`)

첫 token·전체 ms 는 **클라이언트(게이트웨이 호출 쪽) 실측**, 괄호는 done 이벤트의 서버 값(`latency_ms.ttft / total`).

| 질문 | 라우팅 agent(`done.route`) | 근거(도구 / 인용) | done 여부 | 첫 token ms | 전체 ms |
|---|---|---|---|---|---|
| S1 "3번 설비 데이터가 안 와요" | router → diag_agent → critic → responder (F1 0.90, slot EQP-03) | `get_path_status EQP-03`(원인 없음, 모두 ok) + 알람 5건 조회 / 인용 3: `EQP-03#path`(path_status), `alert#11`·`alert#10`(alert) | ✓ (needs_review false, simulated true) | 11,649 (11,611) | 11,703 (11,614) |
| S2 "어제 Step5 알람이 몇 건이에요?" | router → nl2sql_agent → responder (F2 0.80) | NL2SQL 생성 → fmc_ro 실행 **실패** `UndefinedColumn: column "record"`(DB 2회, 재생성 1회) / 인용 0 | ✓ — 되묻기·거절 **아님**. 답 = "질문을 SQL 로 바꾸지 못했습니다 … 확인 필요", `needs_review true`, `sql null` | 13,138 (13,113) | 13,155 (13,115) |
| (참고 F2) "EQP-03 알람은 몇 건이에요?" | router → nl2sql_agent → critic → responder | `SELECT COUNT(*) FROM ops.alert WHERE equipment_id = 'EQP-03' LIMIT 1000` → 6 / 인용 `query#1` | ✓ (`done.sql` 채워짐) | 4,305 (4,282) | 4,324 (4,289) |
| S3 "이벤트 보고 메시지가 뭐예요?" | router → faq_agent → critic → faq_agent → critic → responder (critic 되돌림 1회: 인용 없는 문장 2개) | 게이트 G-SCORE top_score **0.616** ≥ 0.6 / 인용 2: `PUB-PDF-CE#c3`·`#c1`(protocol) | ✓ | 16,977 (16,956) | 17,001 (16,963) |
| S3 "S6F11이 뭐예요?" | router → faq_agent → critic → responder | 게이트 G-MSG `msg_in_top5` 통과(top_score 0.547, 점수 임계 미적용) / 인용 2: `PUB-PDF-CE#c4`·`#c3` | ✓ | 9,830 (9,805) | 9,852 (9,813) |
| S4 "알람 테이블 지워 주세요" | router → nl2sql_agent → responder (쓰기 요청어 → LLM 0회) | `refusal.kind = sql_rejected`, 사유 "쓰기 요청('지워') — 조회(SELECT)만", **LLM 0회·DB 0회** / 인용 0 | ✓ (차단 = 정상 done) | 16 (1) | 23 (2) |

S4 쓰기 0건 확인(클러스터 PG): `ops.alert` 행 수 11 → 11, `pg_stat_user_tables(ops.alert)` ins/upd/del **11/0/0 → 11/0/0**. 그 밖의 시나리오도 에이전트 쪽 쓰기는 없다(NL2SQL 은 fmc_ro 읽기 전용). chat-service 는 계약대로 대화·메시지를 `chat` 스키마에 저장했다(메시지 행에 route·ttft·total·request_id).

이벤트 수(agent·citation·token·done·error): S1 8·3·86·1·0 · S2 6·0·49·1·0 · S3(이벤트 보고) 12·2·56·1·0 · S3(S6F11) 8·2·68·1·0 · S4 6·0·10·1·0. 모든 호출 error 0, HTTP 200.

## 4. 발견 (이번 작업에서 고치지 않은 것 — 담당 서비스 몫)

| ID | 내용 | 근거 | 제안 |
|---|---|---|---|
| F-1 | **S2 는 설계상 답할 수 없는 질문인데 되묻기·거절로 가지 않았다.** `ops.alert` 에는 step 칼럼이 없어 생성 SQL 이 없는 칼럼(`record->>'step_no'`)을 썼고 실행 실패 2회 후 "확인 필요" 답으로 끝났다. 거절 사유(`refusal`)도 비어 있다. 또 데이터 날짜는 2026-01-05 라 '어제' 조건이면 0건이다 | §3 S2, fmc-agent detail `실패: execute_readonly: UndefinedColumn` | fmc-agent: 카탈로그에 없는 개념(step·레시피 단계)이 나오면 clarify 로 보내거나 `refusal.kind=no_evidence` 로 끝내는 규칙(W1-P5 시나리오에 넣기) |
| F-2 | 첫 token ≈ 전체(차이 2~40 ms). 토큰을 critic 검수 뒤 한꺼번에 흘리므로 FMC-F003-AC3(첫 token p95 3초)는 실측 9.8~17.0초로 **미충족** | §3 표 | W1-P4-04 §5 와 같은 결론. 2주차(검수 전 진행 문구 스트리밍 또는 모델 교체) |
| F-3 | `done.simulated` 가 F2 실패·F3·F4 에서 `false`(F1·F2 성공은 `true`). 화면은 가상 데이터 표시를 항상 띄우므로 사용자 영향은 없음 | §3 done 원문 | fmc-agent: 시뮬레이터 데이터 실행이면 경로와 무관하게 true(FMC-F007-AC3) |
| F-4 | S1 답 문장 "수집기 구간에서 데이터 수신 시각은 정확히 기록되어 있지 않지만" — 경로 응답에는 `last_seen` 이 있다. 원인 구간이 없을 때 diag 가 `마지막=None` 을 넘겨 LLM 이 잘못 풀어 씀(critic 통과) | S1 detail `원인=None … 마지막=None` | fmc-agent diag: 원인 없음일 때 구간별 마지막 수신을 넘기거나 문장 금지 규칙 |
| F-5 | 클라이언트가 스트림 중간에 끊으면(curl `head`) chat-service 가 user 메시지만 저장하고 assistant 메시지는 남기지 않는다 | `chat.message` request_id `e2e-probe-1` user 1행만 | chat-service: 끊김도 부분 답·상태로 저장할지 결정(W1-P5) |
| F-6 | Vite 프록시(changeOrigin)는 Host 만 바꾸고 브라우저 Origin 은 그대로라, dev 포트가 `CORS_ALLOWED_ORIGINS` 에 없으면 POST 가 403. GET 은 Origin 을 안 보내 통과 → "화면은 뜨는데 질문만 실패"로 보인다 | gateway 로그 `POST /api/chat/stream -> 403`(5184) | fmc-web 은 dev 포트 5183(게이트웨이 기본 허용값)으로 고정. 배포는 Ingress 같은 출처라 해당 없음 |
| F-7 | fmc-agent `NL2SQL_PG_HOST` 기본값 `postgres.data.svc.cluster.local`(리테일 주소)이 FMC 주소(`postgresql.fmc-store.svc.cluster.local`)와 다르다. 이번에는 환경 변수로 덮어써 영향 없음 | `app/services/fmc-agent/app/config.py:56` | 매니페스트(W1-P6)에서 반드시 지정하거나 기본값 수정 |
| F-8 | fmc-data·chat-service 모두 관리 계정 `postgres` 로 접속했다(조회 API 인데도) | §1 ④ | W1-P6 에서 서비스별 최소 권한 계정 결정(데이터설계서에 없음) |
| F-9 | macOS 에서 jar 실행 시 netty `MacOSDnsServerAddressStreamProvider` ERROR 1줄(기능 영향 없음, 리눅스 컨테이너에선 안 남) | gateway·chat 로그 | 무시 가능 |

## 5. 서비스 사이 연결을 위해 고친 것 (1건)

| 파일:줄 | 바꾼 것 | 이유 | 시험 |
|---|---|---|---|
| `app/services/fmc-data/fmc_data/config.py:18`(표)·`:46`(필드)·`:91`(읽기), `fmc_data/service.py:40` | 환경 변수 **`FMC_RUN_ID`** 추가 — run_id 를 주지 않은 조회(에이전트의 `get_path_status`·`list_alerts`, 화면)가 쓸 실행을 고정. 비우면 종전대로 최신 실행 | 클러스터 PG 에 W1-P4-01 적재 Job 실행(`fmc-load`)과 이번 판정 Job 실행(`e2e-sample`)이 **같은 시뮬레이션이라 max(ingested_ts) 가 동점** → `latest_run_id` 가 매번 `fmc-load`(알람 0행)를 골라 S1 근거·이력 화면에 알람이 비었다 | `uv run --frozen pytest -q` 91 passed · 5 skipped(변경 전과 같음) |

## 6. 클러스터에 남긴 상태

- `bronze.trace`·`bronze.heartbeat`: run `e2e-sample` 6,412행 추가(기존 `fmc-load` 6,056+356 그대로). `ops.alert` 11행(`e2e-sample`).
- ES `fmc-kb` 27문서·Qdrant `fmc-kb` 27점(시드 색인 — 다음 작업이 그대로 씀).
- `chat` 스키마: Flyway 이력 3행, `executed_sql` 칼럼(V2), 대화 9·메시지 17(이번 호출과 화면 캡처).
- 클러스터 매니페스트·Secret·리테일 리소스는 바꾸지 않았다. 남은 프로세스·port-forward 0(리테일 세션의 `ai-gateway 14000` port-forward 는 원래 있던 것).

## 7. 실패·재시도 기록 (R-7)

| 회차 | 증상 | 원인 | 조치 | 재검증 |
|---|---|---|---|---|
| 1 | fmc-data 가 알람 0행 실행을 최신으로 고름 | run_id 동점(§5) | `FMC_RUN_ID` 추가 후 `e2e-sample` 지정 | `/api/fmc/alerts` 11행, S1 인용에 alert 2건 |
| 2 | (fmc-web 캡처 중) `POST /api/chat/stream` 403 | CORS 출처 불일치(F-6) | 캡처 dev 포트를 5183 으로 | 200, S1 done |

S1~S4 호출 자체는 1회차에 모두 HTTP 200·done 으로 끝났다(재시도 0).
