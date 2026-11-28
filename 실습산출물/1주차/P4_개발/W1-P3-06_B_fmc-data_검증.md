# W1-P3-06 B 검증 — fmc-data 조회 API·전처리 엔진·판정 루프·SQL 창, api-gateway 라우트

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P3-06_B_fmc-data_검증 |
| 주차·단계 | 1주차 · P4 개발(설계 W1-P3-06의 B 담당 구현) |
| 작성일 | 2026-11-27 (RUN_TS 2611272214) |
| 입력(근거) | 설계 [`W1-P3-06_모니터링재설계.md`](../P3_설계/W1-P3-06_모니터링재설계.md) §3-1·§6 · 정본 [FMC-F008-AC3~AC5·FMC-F010-AC1~AC4·FMC-F001-AC4](../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md) · 계약 [`fmc-data.yaml`](../P3_설계/api/fmc-data.yaml) 0.2.0 · 이전 검증 [`W1-P4-02_검증_fmc-data.md`](W1-P4-02_검증_fmc-data.md) |
| 상태 | 검증 |

## 과제 요구 → 위치

| 요구(W1-P3-06 §3-1·§6·§7 B) | 위치 | 결과 |
|---|---|---|
| `GET /fmc/line/summary` | [`monitor.py`](../app/services/fmc-data/fmc_data/monitor.py) `line_summary` | PASS |
| `GET /fmc/equipment`(8건, state·last_rx_age_s·Lot·Wafer…) | `monitor.equipment_items` — 기존 필드 유지 | PASS(실데이터 8건) |
| `GET /fmc/equipment/{id}/sensors` | `monitor.sensors` | PASS |
| `GET /fmc/equipment/{id}/trend` (기준선 평균·σ·UCL·LCL, flagged) | `monitor.trend` · `fit_baseline` | PASS |
| `GET /fmc/equipment/{id}/wafers/{wafer_id}/trace` (pre·raw, kept·excluded·filled + 사유) | `monitor.trace` · [`preprocess.py`](../app/services/fmc-data/fmc_data/preprocess.py) | PASS |
| `GET /fmc/tttm` | `monitor.tttm` | PASS |
| `GET /fmc/alerts` + 값 이상 7항목 | [`alerts.py`](../app/services/fmc-data/fmc_data/alerts.py) `value_alert_row`·`decode_alert` · [`value_judge.py`](../app/services/fmc-data/fmc_data/value_judge.py) `alarm_items` | PASS |
| `GET·PUT /fmc/preprocess/config` (메모리 + 선택 JSON, 5초 안 재계산) | `monitor.PreprocessStore` | PASS(재계산 0.04초) |
| `POST /fmc/sql` (fmc-agent 검사기 규칙, fmc_ro) | [`sql_checker.py`](../app/services/fmc-data/fmc_data/sql_checker.py)(복사, diff 0) · [`sql_exec.py`](../app/services/fmc-data/fmc_data/sql_exec.py) | PASS |
| `GET /fmc/sql/examples` (파일 없으면 빈 목록) | [`main.py`](../app/services/fmc-data/fmc_data/main.py) `load_examples` | PASS(C 담당 파일 45건 읽음) |
| 판정 루프(15초, `FMC_JUDGE_LOOP=1`, `FMC_RUN_ID` 기본 live) → ops.alert | [`judge_loop.py`](../app/services/fmc-data/fmc_data/judge_loop.py) | PASS(단위 + 실데이터 건식) |
| 게이트웨이 `POST /api/fmc/sql`·`PUT /api/fmc/preprocess/config`·`/api/demo/**` → fmc-live `/demo/**` | [`application.yml`](../app/services/api-gateway/src/main/resources/application.yml) 라우트 `fmc-sql`·`fmc-preprocess`·`demo` | PASS |
| 계약 갱신 | [`fmc-data.yaml`](../P3_설계/api/fmc-data.yaml) 0.1.0 → 0.2.0(게이트웨이 테스트 복사본 동기화) | lint 오류 0 |

## 1. 실행 명령 → 결과

```bash
cd 실습산출물/1주차/app/services/fmc-data
uv lock && uv sync                         # sqlglot 30.31.0 추가(fmc-agent와 같은 버전, R-1)
uv run pytest -q                           # 182 passed, 5 skipped(PG 적중 — FMC_DATA_TEST_DSN 없음) in 22.75s
cd ../api-gateway && ./gradlew test bootJar   # BUILD SUCCESSFUL — 테스트 70개, 실패 0, build/libs/api-gateway-0.1.0.jar
cd ../../.. && npx -y @redocly/cli@1.34.5 lint P3_설계/api/fmc-data.yaml   # valid, 오류 0 · 경고 1
# 실데이터 스모크(§4): 포트포워드 + Secret을 환경 변수로만(값 출력 없음)
kubectl port-forward -n fmc-store svc/postgresql 15432:5432 &
export PGPASSWORD="$(kubectl get secret -n fmc-app fmc-app-secrets -o jsonpath='{.data.POSTGRES_PASSWORD}' | base64 -d)"
export FMC_RO_PASSWORD="$(kubectl get secret -n fmc-app fmc-ro -o jsonpath='{.data.FMC_RO_PASSWORD}' | base64 -d)"
FMC_PG_DSN=postgresql://postgres@127.0.0.1:15432/fmc FMC_CLOCK=data FMC_RUN_ID=live \
  uv run uvicorn fmc_data.main:app --host 127.0.0.1 --port 18082 --no-access-log &
uv run python <scratchpad>/live_smoke.py   # 24회 호출 → 계약 스키마 검증
uv run python <scratchpad>/loop_dry.py     # 판정 루프 건식 실행(ops.alert 쓰기는 가로챔)
# 끝: uvicorn·port-forward 종료(15432·18082 LISTEN 0 확인)
```

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| fmc-data `uv run pytest` | 통과 | **182 passed · 5 skipped**(기존 91 + 신규 91) | §1 |
| 기존 엔드포인트·테스트 | 그대로 통과 | test_api 14·test_contract 기존 9건·test_value_model_e 34·test_hit(가짜) 전부 통과 | §1 |
| 전처리 단위(정확한 수) | 손계산과 같음 | 20 passed — §2 | test_preprocess.py |
| SQL 거절 | 쓰기·DDL·다중·스키마 밖 10건 이상, DB 호출 0 | **14건 거절 · 접속 0회** | §3 · test_sql.py |
| 계약 대조(코드) | 경로·operationId 불일치 0, 응답 스키마 통과 | 경로 14/14 일치, 실제 응답 스키마 27건 통과 | test_contract.py |
| 계약 대조(실데이터) | 각 경로 1회 이상, 스키마 통과 | **24회 호출 전부 OK** | §4 |
| redocly lint | 오류 0 | 오류 0 · 경고 1(`GET /preprocess/config`에 4xx 없음 — 실제로 낼 4xx가 없어 두지 않음) | §1 |
| 게이트웨이 | test·bootJar 통과 | 70 tests, 실패 0 · 계약 대조표 20행 일치(`build/contract-table.md`) | §5 |
| FMC-F008-AC3 | 정상이면 8대 전부, 상태 색 0 | 실데이터 live 8대 전부 `normal` | §4 |
| FMC-F010-AC1 | fmc_ro·SELECT 1문장·1,000행·5초, 그 밖 DB 호출 0 | 실 PG: 정상 3건 200, 쓰기·스키마 밖 400 SQL_REJECTED(1 ms), 3중 조인 5.02초에 SQL_TIMEOUT, 1,000행 자동 LIMIT | §4 |
| FMC-F010-AC3 | 설정 바꾸면 5초 안 반영 | PUT → 추세 재조회 **0.044초**, 50점 중 48점 값 바뀜 | §4 |
| FMC-F010-AC4 | 원본 보기에 제외·보정 점과 사유 | raw: 점 전부 + status·reason(예 "안정화 구간(Step 시작 후 3초 안)") | §4 · test_monitor_api |
| FMC-F001-AC4 | 상태 전이 5항목 | 루프 경로 알람 = 적재 Job 알람(11행 글자까지 같음) | test_judge_loop |
| FMC-F008-AC2 | 값 이상 7항목 | anomaly 행마다 장비·원인 분류·센서·값·기대값·규칙·권장 조치 | test_judge_loop · §4 |
| 비밀 값 | 로그·명령줄에 없음 | 서버 로그 `ro_password: "***"`, DSN에 비밀번호 없음(PGPASSWORD 환경 변수) | §4 |

## 2. 전처리 단위 테스트 — 기대값(손계산)

| 테스트 | 입력 | 기대 = 결과 |
|---|---|---|
| 안정화 3초 | STABILIZE 0~1초(10·11), DEP 2~9초(100~107), PURGE 10초(50), 기본 설정 | 남는 점 103~107(5점), 제외 6점 · mean 105 · max 107 · min 103 · slope 1.0 |
| Step 선택 | steps=[DEP], settle 0 | 제외 사유 "Step 제외(STABILIZE)"×2·"Step 제외(PURGE)" · mean 103.5 |
| σ 이상치 | 10×9 + 50, k=2 | 평균 14, σ √160=12.649 → 50만 제외, mean 10. k=4면 제외 없음(최대 z 9/√10=2.85) mean 14 |
| IQR 이상치 | [1,2,3,4,100], k=1.5 | Q1 2·Q3 4 → 범위 −1~7 → 100 제외, mean 2.5 |
| 결측 보간 | [10, –, 14, –, –, 20] | 12·16·18 filled, mean 15 / drop이면 3점 제외, mean 44/3 |
| 보간 불가 | [–, 5, 7] | 첫 점 excluded "결측(보간할 앞뒤 값 없음)" |
| 리샘플 2 Hz | 0·10·20 (1 Hz) | 0 kept · 5 filled · 10 kept · 15 filled · 20 kept, mean 10 |
| 시각 정렬 | 0.3·1.3·2.3초 값 3·13·23, Step 시작 0초 | 격자 1·2초 = 10·20(filled) |
| 설정 검사 | steps 빈 목록·settle −1·method mad·k 0·missing zero·resample 0·summary median·빈 summary·settle true | 9건 모두 ConfigError → API 400 BAD_REQUEST |

## 3. SQL 창 — 거절 14건(가짜 접속, 호출 수 0)

| SQL | check |
|---|---|
| INSERT·UPDATE·DELETE·DROP·CREATE·TRUNCATE·GRANT | NOT_SELECT |
| `SELECT 1; DELETE FROM ops.alert` | MULTI_STATEMENT |
| `WITH d AS (DELETE … RETURNING *) SELECT …` · `SELECT * INTO ops.copy_alert …` | WRITE_OR_DDL |
| `chat.message` · `pg_catalog.pg_roles` | OUT_OF_SCHEMA |
| `LIMIT 5000` | LIMIT |
| `pg_sleep(10)` | FORBIDDEN_FUNCTION |

통과한 SELECT는 접속 옵션 `default_transaction_read_only=on·statement_timeout=5000`, 계정 `fmc_ro`(DSN 계정을 덮어씀), `SET TRANSACTION READ ONLY` → `current_user` 확인 → 실행 → 늘 ROLLBACK 순서를 확인했다. 세션 계정이 fmc_ro가 아니면 실행하지 않는다(400 SQL_ERROR).

## 4. 실데이터 스모크 — 클러스터 PG(fmc-store/postgresql, 포트포워드 15432)

데이터: run_id `live`(fmc-live, 8대, trace 45,793행, 12:46:16~13:01:25 UTC — 스모크 때 fmc-live는 멈춰 있어 `FMC_CLOCK=data`로 마지막 적재 시각 기준), `e2e-sample`(알람 11행). 서버는 `FMC_JUDGE_LOOP` 끔.

```
    (메서드 경로, 상태, ms, 계약 스키마, 비고)
    ('GET /api/fmc/line/summary', 200, 320, 'OK', '')
    ('GET /api/fmc/equipment', 200, 240, 'OK', '')
    ('GET /api/fmc/equipment/EQP-01/path', 200, 29, 'OK', '')
    ('GET /api/fmc/equipment/EQP-01/judgement', 200, 21, 'OK', '')
    ('GET /api/fmc/equipment/EQP-01/sensors', 200, 17, 'OK', '')
    ('GET /api/fmc/equipment/EQP-01/trend?svid=1004&wafers=50', 200, 37, 'OK', '')
    ('GET /api/fmc/equipment/EQP-01/trend?svid=1010&mode=raw', 200, 34, 'OK', '')
    ('GET …/wafers/LOT-01-261127130009-W05/trace?svid=1004', 200, 15, 'OK', '')
    ('GET …/wafers/LOT-01-261127130009-W05/trace?svid=1004&mode=raw', 200, 16, 'OK', '')
    ('GET /api/fmc/tttm?svid=1010', 200, 199, 'OK', '')
    ('GET /api/fmc/alerts?run_id=e2e-sample', 200, 3, 'OK', 'e2e-sample')
    ('GET /api/fmc/preprocess/config', 200, 1, 'OK', '')
    ('GET …/trend?svid=1001&wafers=50', 200, 49, 'OK', '설정 바꾸기 전')
    ('PUT /api/fmc/preprocess/config', 200, 2, 'OK', '')
    ('GET …/trend?svid=1001&wafers=50', 200, 40, 'OK', '설정 바꾼 뒤')
    ('PUT /api/fmc/preprocess/config', 200, 2, 'OK', '기본값으로 되돌림')
    ('POST /api/fmc/sql', 200, 36, 'OK', '')               # 장비별 행 수 8행
    ('POST /api/fmc/sql', 200, 10, 'OK', 'LIKE %')         # [[5923]]
    ('POST /api/fmc/sql', 200, 10, 'OK', 'LIMIT 자동')     # 1,000행, executed_sql … LIMIT 1000
    ('POST /api/fmc/sql', 400, 2, 'OK', '쓰기 거절')        # SQL_REJECTED NOT_SELECT
    ('POST /api/fmc/sql', 400, 1, 'OK', '스키마 밖')        # SQL_REJECTED OUT_OF_SCHEMA
    ('POST /api/fmc/sql', 400, 5022, 'OK', '5초 초과')      # SQL_TIMEOUT
    ('POST /api/fmc/sql', 400, 8, 'OK', '없는 열')          # SQL_ERROR UndefinedColumn
    ('GET /api/fmc/sql/examples', 200, 4, 'OK', '')         # 45건(sql 29)
```

| 확인 | 결과 |
|---|---|
| 장비 상태 | EQP-01~08 전부 `normal`, 마지막 수신 경과 0.0~3.6초 · 라인 현황 8/8 정상, 오늘 알람 0 |
| 센서 샘플링 Hz | 1001·1003·1006·1012·1013 = 1.0, 1011·2001·2002·9701 = 0.5, 1004·1010 = 0.2(fmc-live 설정과 같음) |
| 추세 기준선(EQP-01 HTR_PV) | 평균 349.977 · σ 0.179 · UCL 350.515 · LCL 349.439, 9매로 학습(첫 웨이퍼는 요약값 없음), 50점 중 이탈 0 |
| TTTM(HTR_OUT) | EQP-01~04 −2.8~−4.9σ, EQP-07·08 +5.1·+7.7σ — 장비마다 기준선과 세정 후 매수가 달라서(fmc-live 설계 "장비마다 기준선이 조금 다르다") |

### 판정 루프 건식 실행(실데이터 live, 12:54:25~13:01:25를 15초 간격 29주기, ops.alert 쓰기는 가로채기만)

```
12:55:55 EQP-03 LINK-03 ok → delayed
12:56:25 EQP-03 LINK-03 delayed → down
12:56:25 EQP-06 VALUE ok → anomaly  (part_mfc, NH3_FLOW, sigma5_single)
12:59:25 EQP-03 LINK-03 down → ok
12:59:55 EQP-06 VALUE anomaly → ok
13:00:25 EQP-08 BRONZE ok → delayed
13:00:40 EQP-08 BRONZE delayed → ok
kpi {fp_rate 0.0, detection_rate 0.59, judged_wafers 248, alarm_wafers 13}
```

- EQP-03 LINK 끊김과 EQP-06 A07(MFC, 12:55:47 주입)은 A 담당이 시험 중 넣은 실제 주입이다. 값 이상은 주입 뒤 둘째 웨이퍼에서 잡고(첫 웨이퍼는 +1.5%로 5σ 미만) 해제 뒤 2매 정상으로 복귀.
- 탐지율 0.59는 건식 실행의 정답을 "12:55:47부터 끝까지 주입"으로 준 탓이다(실제로는 12:59쯤 해제). 실운영은 `/demo/state`의 실시간 정답을 쓴다.
- EQP-08 BRONZE 15초 지연 1회: 적재 시각(ingested_ts) 간격이 10초를 넘은 것. fmc-live 쓰기 묶음 주기 영향으로 보이며 원인은 확인하지 못했다(§7).

## 5. 게이트웨이

| 라우트 | 조건 | 대상 | 테스트 |
|---|---|---|---|
| `fmc` | `/api/fmc/**` GET | fmc-data | 기존 |
| `fmc-sql` | `/api/fmc/sql` POST, 8초 | fmc-data | 본문 그대로 전달, route=fmc-sql 로그 |
| `fmc-preprocess` | `/api/fmc/preprocess/config` PUT | fmc-data | 본문 그대로 전달 |
| `demo` | `/api/demo/**` GET·POST, `StripPrefix=1` | `${FMC_LIVE_URL:http://localhost:8090}` `/demo/**` | GET state·POST inject·clear 경로·본문, DELETE 404 |
| (없음) | `PUT /sql`·`DELETE /sql`·`POST /preprocess/config`·`DELETE …`·`POST /sql/examples`·`PUT /equipment`·`/api/fmc/alerts` 쓰기 4종 | — | 404, 하위로 안 감 |

계약 복사본 `src/test/resources/contracts/fmc-data.yaml`은 원본과 바이트까지 같다(`contractCopiesMatchRepositoryOriginals`). `operationListIsLoaded`는 fmc-data 쓰기 operation이 정확히 2개(POST /sql·PUT /preprocess/config)인지 본다.

## 6. 실패·재시도 기록(R-7)

| # | 현상 | 원인 | 수정 | 재검증 |
|---|---|---|---|---|
| 1 | test_contract 2건 실패 | 계약이 아직 0.1.0 | 계약 0.2.0 작성 | 통과 |
| 2 | 시각 40초(웨이퍼 3매)인데 기준선이 나옴 | 기준선 조회 창이 판정 시각을 넘어 미래 자료를 씀 | 창 끝 = min(실행 시작 + 스캔, 판정 시각), 최소 매수 = 기준선 매수의 절반(3 이상) | 통과 |
| 3 | 실데이터 live에서 값 판정 웨이퍼 0매·judgement `wafer_id: null`이 계약 위반 | fmc-live는 센서마다 샘플링이 달라(0.2·0.5·1 Hz) DEP 표본이 1~2·4·8개 → 고정 6개 기준에 모두 걸림. 계약 wafer_id는 null 불가 | 센서별 기준 = min(6, max(1, ⌊0.75×최대 표본 수⌋))(1 Hz 샘플은 그대로 6), 계약 wafer_id null 허용 | 433매 판정, 스키마 통과 |
| 4 | 실데이터에서 정상 장비 4대가 `anomaly` | ① 기준선 4매(샘플용 값)의 오차가 EWMA에 쌓여 오경보(EQP-05·07·08, 57매 중 1~2건) ② 알람 한 번이면 그 실행 내내 anomaly(마지막 알람 웨이퍼를 보여 주는 기존 판정 결과를 그대로 씀) | ① 판정 루프 기준선 `FMC_LOOP_BASELINE_WAFERS`=10(10매면 오경보 0 — 4·10·20·30매 비교) ② 마지막 알람 뒤 정상 웨이퍼가 `FMC_RECOVER_K`(2)매면 normal(루프와 같은 복귀) | 8대 normal, EQP-06(실제 주입)만 루프에서 anomaly→ok |
| 5 | 0.2 Hz 센서 샘플링이 0.364 | fmc-live가 Step마다 표본 위상을 새로 잡음 | (웨이퍼, Step)별 주기의 중앙값, 최근 2분 | 0.2·0.5·1.0 |

## 7. 남은 것·설계와 다른 점

| 항목 | 내용 |
|---|---|
| 목록 응답 형식 | 설계 표는 `/equipment`·`/tttm`·`/sensors`·`/sql/examples`를 배열로 적었지만, 기존 `/equipment` 형식과 FMC-F007-AC3(`simulated: true`)을 지키려고 `{items, …}`로 감쌌다. 화면(D)은 `.items`를 읽어야 한다 — 계약 0.2.0 설명에 적음 |
| 추세 기준선 기울기 | 설계에 없는 `slope_per_wafer`·점별 `expected·ucl·lcl`을 더했다. 세정 후 매수에 따른 정상 기울기(HTR_OUT +0.4%/매)를 평평한 ±3σ 띠로 그리면 정상인데도 띠를 벗어나 보인다. 화면은 점별 ucl·lcl로 띠를 그리는 것을 권한다 |
| 값 이상 알람 저장 | ops.alert에 값 칼럼이 없어(G-6, DDL은 범위 밖) hop_id=VALUE·message JSON으로 싣는다. 정본 DDL에 칼럼을 넣을지는 데이터설계서 갭 G-6에서 결정 |
| 판정 입력 | 값 판정(5σ·4σ·EWMA)은 기존대로 DEP 평균을 쓴다(규칙 σ가 DEP 평균 기준). 전처리 설정은 추세·trace·TTTM에만 적용 — §6 "추세·판정 입력" 중 판정 쪽은 미반영 |
| `requal` 상태 | 열거값만 있고 내는 곳 없음(자동 재인증 실행 주체가 아직 없음) |
| 루프 실제 쓰기 | 공용 클러스터 DB의 live 실행 알람을 더럽히지 않으려고 건식으로만 돌렸다. `FMC_JUDGE_LOOP=1`로 서버 안 스레드가 실제로 ops.alert에 쓰는 것은 가짜 저장소 테스트로만 확인 |
| fmc-live 연동 정답 | `FMC_LIVE_URL`의 `/demo/state` 읽기는 실제 fmc-live에 대고 돌리지 못했다(스모크 때 fmc-live 꺼짐). 형식은 A 담당 코드 `live_engine.state()`를 읽고 맞췄다 |
| BRONZE 지연 1회 | §4 — fmc-live 적재 간격 확인 필요. 실시간 운영에서 Bronze 단계 기대 주기 `FMC_STEP_S`(5초)를 fmc-live 쓰기 주기에 맞출지 통합 때 결정 |
| PG 적중 테스트 5건 | `FMC_DATA_TEST_DSN`(로컬 시험 DB) 없이 돌려 skip — 기존 W1-P4-02에서 통과한 것, 이번 변경은 그 경로를 바꾸지 않았다 |
| Docker 이미지 | 다시 빌드하지 않았다(의존성 sqlglot 추가 — 다음 배포 때 `docker build` 필요). 이미지 안에는 `sql_examples.json`이 없으니 `FMC_SQL_EXAMPLES_FILE`로 마운트하거나 빈 목록 |
| 산출물 목록 | `00_산출물목록.md` 행 추가는 통합 담당에게 넘김(공용 파일) |
