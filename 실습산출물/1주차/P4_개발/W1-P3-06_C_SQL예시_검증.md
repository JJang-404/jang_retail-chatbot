# W1-P3-06-C 검증 — 회색 예시 SQL·질문 실제 실행

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P3-06-C-검증 |
| 주차·단계 | 1주차 · P4 개발(설계 산출물 실행 검증) |
| 작성일 | 2026-11-27 (실행 21:53 KST) |
| 입력(근거) | [W1-P3-06_SQL예시](../P3_설계/W1-P3-06_SQL예시.md), [sql_examples.json](../app/data/seed/sql_examples.json), [checker.py](../app/services/fmc-agent/app/agents/nl2sql/checker.py)(읽기 전용 import), FMC-F010-AC1·AC2 |
| 상태 | 검증 — SQL 29/29 통과. `live` 실행은 측정 시점에 DB 에 없어 미측정(§4) |

> 환경: k3d 클러스터 PostgreSQL 18.7(`fmc-store/postgresql`), `kubectl port-forward … 15432:5432`(끝나고 중지), DB `fmc`, 역할 `fmc_ro`(세션 확인: `default_transaction_read_only=on`, `statement_timeout=5s`). Python 3.12 · psycopg 3.3.9 · sqlglot 30.31.0(fmc-agent `.venv` 재사용, 설치 없음).
> 비밀(R-3): `FMC_RO_PASSWORD` 는 K8s Secret `fmc-app/fmc-ro` 를 `kubectl get secret … -o jsonpath` 로 읽어 프로세스 메모리에만 두었다. 출력·파일·명령줄 인자에 쓰지 않았다.

## 1. 실행한 명령

검증 스크립트는 작업용 임시 폴더(scratchpad)에 두었다 — 산출물 아님(수정 허용 파일 3개 범위).

```bash
kubectl port-forward -n fmc-store svc/postgresql 15432:5432 &          # 백그라운드
PY=app/services/fmc-agent/.venv/bin/python
$PY -I gen.py    app/data/seed/sql_examples.json                       # JSON 생성(여러 줄 SQL 이스케이프)
$PY -I verify.py app/data/seed/sql_examples.json \
                 app/services/fmc-agent/app/agents/nl2sql/checker.py out.json
#  verify.py: ① JSON 파싱 ② SQL 마다 checker.validate_sql() → ok·limit_added 확인
#             ③ 검사기가 돌려준 SQL 을 fmc_ro 로 실행 → 행 수·경과 ms
#             ④ 같은 SQL 의 run_id 하위 쿼리를 'e2e-sample' 로 바꾼 형태도 ②③ 반복 ('live' 가 있으면 그것도)
#             ⑤ 질문: related_sql 이 실제 SQL 예시를 가리키는지, answerable=false 면 이유가 있는지
$PY -I cmp.py ...     # 원문 SQL 과 검사기 재작성 SQL 의 결과가 같은지(29건)
# 끝: port-forward 중지
```

## 2. 결과

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| JSON 파싱 | 오류 없음, 배열 | PASS — 45건 | `json.load` |
| 예시 수·SQL 비율 | ~40건, SQL ≥ 30%(AC2) | PASS — SQL 29 · 질문 16, **64.4%** | verify 요약 |
| 계약 필드 | `id, kind, title, text, purpose, practice_note` 전부 | PASS — 45/45 (추가: `category`, 질문은 `answerable`·`related_sql`·`not_answerable_reason`) | 키 집합 출력 |
| 검사기 규칙 | `validate_sql` ok, LIMIT 자동 추가 없음(직접 ≤1,000) | PASS — 29/29 × 2형태 = 58/58, `limit_added=False` 전부 | 아래 표 |
| `fmc_ro` 실행 | 오류 0, 행 ≤ 1,000, < 5,000 ms | PASS — 58/58 실행, 최대 152행, 최대 11.5 ms | 아래 표 |
| 검사기 재작성 SQL 동등성 | 원문과 결과 같음 | PASS — 차이 0/29 | cmp.py |
| `practice_note` 방언 차이 | SQL 마다 MS SQL·Oracle 차이 언급 | PASS — 29/29 | JSON |
| 질문 답 가능 여부 | 답 가능 → 관련 SQL 존재·실행됨 / 아님 → 이유 | PASS — 답 가능 13, 아직 아님 3(Q-14 FP 라벨 없음, Q-15 갭 G-6, Q-16 갭 G-2) | verify 요약 |
| 비밀 노출 | 출력·파일에 비밀번호 없음 | PASS | 스크립트가 값 출력 안 함 |

측정 시점 DB: `bronze.trace` 실행 2개(`e2e-sample`·`fmc-load`, 각 6,056행 — 같은 시뮬레이터 샘플), `ops.alert` 는 `e2e-sample` 11건만. 따라서 "그대로" 형태의 max(run_id)는 trace·heartbeat = `fmc-load`, alert = `e2e-sample`.

| ID | 제목 | 그대로 행 | ms | e2e-sample 행 | ms |
|---|---|---|---|---|---|
| SQL-01 | 들어와 있는 실행(run)과 기간 | 2 | 7.6 | 2 | 4.4 |
| SQL-02 | 장비·구간별 마지막 생존 신호 나이 | 6 | 1.2 | 6 | 0.7 |
| SQL-03 | 센서 값 수집 지연 장비별 분포 | 2 | 3.7 | 2 | 3.3 |
| SQL-04 | 값은 안 오는데 생존 신호만 오는 장비 | 2 | 1.6 | 2 | 1.4 |
| SQL-05 | 생존 신호 공백 찾기(lag) | 8 | 0.9 | 8 | 0.7 |
| SQL-06 | 센서별 결측 건수·비율 | 26 | 2.2 | 26 | 2.0 |
| SQL-07 | 중복 수집 확인 | 0 | 2.4 | 0 | 2.0 |
| SQL-08 | 순서 역전 | 98 | 11.1 | 98 | 11.5 |
| SQL-09 | 웨이퍼별 센서 수·샘플 수 완전성 | 39 | 4.6 | 39 | 4.1 |
| SQL-10 | Context 빠진 행 — 레시피별 | 2 | 7.2 | 2 | 5.2 |
| SQL-11 | 센서별 실제 샘플링 간격·Hz | 22 | 9.5 | 22 | 8.6 |
| SQL-12 | 웨이퍼·Step별 샘플 수와 Step 길이 | 152 | 2.4 | 152 | 2.3 |
| SQL-13 | 웨이퍼×Step 요약값 | 152 | 2.5 | 152 | 2.4 |
| SQL-14 | Step 안 기울기(regr_slope) | 38 | 2.0 | 38 | 1.9 |
| SQL-15 | 세로→가로 피벗 | 38 | 4.9 | 38 | 4.6 |
| SQL-16 | 세정 뒤 매수와 센서 상관 | 22 | 5.4 | 22 | 5.4 |
| SQL-17 | 장비 간 비교(TTTM) | 2 | 1.9 | 2 | 1.8 |
| SQL-18 | Lot별 평균·산포 | 2 | 2.0 | 2 | 1.9 |
| SQL-19 | 센서별 장비 순위 | 22 | 2.3 | 22 | 2.5 |
| SQL-20 | 기준선 UCL/LCL 판정 | 38 | 2.7 | 38 | 2.2 |
| SQL-21 | z 상위 20 | 20 | 4.7 | 20 | 4.6 |
| SQL-22 | 연속 N매(런 규칙) | 5 | 2.0 | 5 | 2.0 |
| SQL-23 | 장비·구간별 알람 건수 | 4 | 0.5 | 4 | 0.5 |
| SQL-24 | 구간별 끊김 시간 합계 | 4 | 0.6 | 4 | 0.5 |
| SQL-25 | 저절로 풀린 알람 비율 | 4 | 0.6 | 4 | 0.5 |
| SQL-26 | 5분 단위 알람 건수 | 2 | 0.5 | 2 | 0.4 |
| SQL-27 | 이동평균·직전 대비 변화 | 38 | 2.0 | 38 | 2.0 |
| SQL-28 | 장비별 최신 Context | 2 | 9.1 | 2 | 8.4 |
| SQL-29 | 장비 평균보다 높은 웨이퍼 | 21 | 2.1 | 21 | 2.0 |

결과 확인(눈으로 본 값, e2e-sample): SQL-03 EQP-03 수집 지연이 평균 −1.9초(설비 시계가 수집기보다 앞섬), SQL-08 EQP-07 에서 발생 시각 15초 역행 98건(샘플에 넣은 이상과 일치하는 모양), SQL-11 전 센서 1.000초(1 Hz), SQL-16 HTR_OUT·HF_LOAD 와 세정 후 매수 상관 0.99대, SQL-24 끊김·지연 합계 LINK-03 60초·EQP-07 60초·COL-01 55초·LINK-07 15초, SQL-25 LINK-07 지연 알람 1건이 30초 안 자동 복귀. SQL-07 0행은 "중복 없음"이 답.

## 3. 실패·재시도 기록

| 회차 | 내용 | 조치 |
|---|---|---|
| 1 | 첫 조회 스크립트가 import 단계에서 실패 — 작업 폴더에 있던 다른 `copy.py` 가 표준 라이브러리 `copy` 를 가렸다 | 스크립트를 전용 하위 폴더로 옮기고 `python -I` 로 실행. SQL 쪽 실패는 없음 |

## 4. 남은 것

- **`live` 실행 미측정**: 측정 시점(21:53 KST)에 `bronze.trace` 에 `live` 가 없었다(담당 A 진행 중). 문자 순서상 `live` 가 생기면 max(run_id)가 `live` 를 고르므로 같은 SQL 이 그대로 그쪽을 본다. `live` 적재 후 `verify.py` 를 다시 돌리면 3번째 형태(`live`)가 자동으로 추가된다.
- 실시간 데이터가 몇 시간 이상 쌓인 규모에서 5초 안에 끝나는지는 미확인 — `practice_note` 에 시간 범위 조건을 더하라고 적었다.
- MS SQL·Oracle 문법은 실행하지 않았다(PostgreSQL 만 실행).
- `00_산출물목록.md` 행 추가는 이 작업의 수정 허용 범위 밖 — 메인 세션이 등록한다.
