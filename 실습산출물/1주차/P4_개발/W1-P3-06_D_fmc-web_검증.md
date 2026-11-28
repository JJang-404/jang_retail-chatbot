# W1-P3-06 D 검증 — fmc-web 재설계(정상 먼저·그래프·장비 8대·SCR-05 데이터 확인)

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P3-06-D 검증 |
| 주차·단계 | 1주차 · P4 개발(설계 W1-P3-06의 D 담당 구현) |
| 작성일 | 2026-11-27 |
| 입력(근거) | [W1-P3-06_모니터링재설계.md](../P3_설계/W1-P3-06_모니터링재설계.md) §1·§3·§4·§5·§6 · 정본 [FMC-F008-AC1~AC5·FMC-F010-AC1~AC4](../../../../산출물/sdd/01_planning/01_feature/fmc_feature_spec.md) · [W1-P3-03_화면설계서.md](../P3_설계/W1-P3-03_화면설계서.md) §7 디자인 규칙 · 시제품 E 화면 1·2, `만든방법.md` §4 |
| 상태 | 검증(목업 모드). 실연동은 미실행(§4) |

## 1. 바꾼 것

| 구분 | 파일(`app/services/fmc-web/`) | 내용 |
|---|---|---|
| API 모양 | `src/api/types.ts`(아래 절) · `src/api/index.ts` | §3 모양(LineSummary·LiveEquipment·SensorInfo·Trend·Trace·TttmRow·LiveAlert(value_alarm 7항목)·PreprocessConfig·SqlResult/거절·SqlExample·DemoState). 화면은 `FmcApi` 하나만 씀 |
| 실제 클라이언트 | `src/api/real/fmcReal.ts` · `http.ts`(sendJson) | `/api/fmc/**`(line/summary·equipment·path·sensors·trend·trace·tttm·alerts·preprocess/config GET·PUT·sql POST·sql/examples) · `/api/demo/state·inject·clear`. 장비 목록은 새 배열·W1-P4 `{items}` 둘 다, 알람 7항목은 묶음·평평한 필드 둘 다 받음(`# 확인 필요`: B 최종 필드명) |
| 목업 | `src/api/sim/sim.ts` · `sql.ts` | 브라우저 안 시뮬레이터: 8대 정상 시작, 15초/매, 이력 120매, 센서 11종, Step 3개 trace(스파이크·결측 포함), 전처리 4항목, 주입·해제, SQL 검사(SELECT 1문장·허용 스키마·LIMIT ≤ 1,000)·예시 10개 + 질문 4개 |
| 스토어 | `src/stores/monitor.ts` | 라인 현황·장비 8대·경로 8개·알람·시연 상태를 POLL_MS(10초, ≤ 15초)마다 — 목업·실제 모두. 주입·해제 뒤 바로 다시 조회. 초점은 문제 장비로(사용자가 고르지 않았을 때) |
| 화면 | `src/views/MonitorView.vue`(다시 씀) · `DataView.vue`(신규, `/data`) · `ChatView.vue`(회색 예시) · `PathMapView.vue`·`HistoryView.vue`(스토어 사용) · `App.vue`(탭 5개, 시연 줄, 벽시계) | §4 표 그대로 — [화면설계서 §8](../P3_설계/W1-P3-03_화면설계서.md) |
| 부품 | `src/components/DemoBar.vue` · `GhostInput.vue` · `TrendChart.vue` · `TraceChart.vue` · `ResultCharts.vue` · `charts.css` · `src/charts/model.ts` · `src/composables/useWidth.ts` · `src/api/labels.ts` | 그래프 = 직접 그린 SVG(라이브러리 없음 — [VERSIONS.md](../app/VERSIONS.md) fmc-web 절) |
| 뺀 것 | `src/mock/data/scenarios.json`·`equipment.json`·`alerts.json`, `real/adapt.ts buildView`, 상황 버튼(`?s=`) | "처음부터 이상" 원인이던 고정 상황 목업 |
| 캡처 | `scripts/capture.mjs` | 8장(정상·A06·LINK·SCR-02~04·SCR-05·SCR-05 원본) + 글자 크기·대비 검사(`textcheck.json`) 추가 |
| 그 밖 | `src/styles/base.css`(`--ghost`, textarea) · `app/VERSIONS.md` · `package.json` 설명 · [화면설계서](../P3_설계/W1-P3-03_화면설계서.md) §1·§2·§3·§4·§5·§6·§8 | |

## 2. 실행 명령

```bash
cd app/services/fmc-web
npm run build                       # vue-tsc -b + vite build
VITE_MOCK=false npx vite build --outDir <임시>   # 실제 모드 번들도 빌드되는지
npm run test                        # Vitest
npm run check:colors                # 끊김 색·금지 색 정적 검사(스크립트는 바꾸지 않음)
npm run capture                     # 목업 모드 1440×900 캡처 + 계산 색·글자 크기·대비 검사 → P3_설계/screens/
curl -s -m 3 http://localhost:18080/api/fmc/line/summary   # 실연동 가능 여부
```

## 3. 결과

| 검증 항목 | 기준 | 결과 | 증적 |
|---|---|---|---|
| 빌드 | `npm run build` 성공 | **PASS** (vue-tsc 오류 0, vite 130 ms) · 실제 모드 번들도 성공 | 실행 출력 |
| 단위·화면 시험 | 전부 통과 | **PASS 88/88**(8파일) — 전 34 → 88 | 아래 표 |
| `check:colors` | 끊김·지연 색 무채색 0, 청록 180°~205°, 주황·황색·보라 0 | **PASS** — 끊김 색 8개 모두 청록, src 48파일 금지 색 0 | 실행 출력 |
| 캡처 8장 | 콘솔 오류 0, 가로 스크롤 0 | **PASS** — 8장 모두 오류 0, 문서 너비 1440 | `P3_설계/screens/SCR-*.png` |
| 정상 = 색 0건(FMC-F008-AC3) | SCR-01 정상: 끊김·지연·이상 표시 0 | **PASS** — commcheck 표시 0곳, 장비 8행 "정상", 이탈 점 0 · 시험 "정상: …색 0건" | `SCR-01.png`, `SCR-01.commcheck.json` |
| 주입 반영(AC5) | A06 on EQP-05 → 표시·그래프 반영 | **PASS** — 배너 7항목, OES 추세 이탈 점 5, 영향 웨이퍼 5, 조치 2개(장비 정지 권장) | `SCR-01-A06-EQP05.png` |
| 끊김 = 청록 점멸(AC1) | path:LINK on EQP-03 → 해당 행·구간만 청록, 무채색 0 | **PASS** — comm 표시 9곳·색 94개 검사 무채색 0, 나머지 7행 무색 · 시험 "tag comm blink" | `SCR-01-LINK-EQP03.png`, `.commcheck.json` |
| 추세 그래프(AC4) | 최근 50매 + 기준 평균 + ±3σ 띠 + 정상 구간 | **PASS** — 띠·평균선·겹쳐 보기 선, 좌표 시험 4개 | `SCR-01.png`, `charts/model.test.ts` |
| SQL 창(F010-AC1) | 결과 표·행 수·시간·실행 SQL / 쓰기 SQL 거절 사유, 결과 없음 | **PASS** — 50행·ms·`silver.wafer_summary`, 시간 축 그래프 / `DELETE` → "SELECT만 허용", DB 호출 0회 문구 | `SCR-05.png`, `Screens.test.ts` |
| 회색 예시(F010-AC2) | Tab 채움, 다음 예시, 글자 입력 시 숨김, SQL ≥ 30% | **PASS** — 시험 8개(부품 7 + 질문 창 1), 목업 예시 14개 중 SQL 10(71%) | `GhostInput.test.ts`, `SCR-03.png` |
| 전처리 적용(F010-AC3) | 바꾸면 같은 원본으로 다시 계산, 5초 이내 | **PASS(목업)** — S2만·안정화 0초 → 사유가 "미선택"으로, 적용·재계산 ms 표시 | `Screens.test.ts`, `sim.test.ts` |
| 원본 보기(F010-AC4) | 제외·보정 점 + 사유 | **PASS** — 원본: 제외 9(안정화)·보정 3(결측 보간), 사유 표·SVG title | `SCR-05-raw.png` |
| 글자 크기 | 13px 미만 0 | **PASS** — 8장 모두 최소 13px | `SCR-*.textcheck.json` |
| 대비 | 4.5:1 이상 | **PASS** — 최소 4.82:1(회색 예시 placeholder `#666`), 글자 최소 5.00:1(적색), 끊김 점멸 켜짐 5.16:1 | `SCR-*.textcheck.json` |
| 실연동(VITE_MOCK=false) | 게이트웨이 18080 경유 화면 | **미실행** — 18080 연결 안 됨(4개 경로 모두 000) | §4 |

시험 파일별 개수:

| 파일 | 개수 | 보는 것 |
|---|---|---|
| `src/api/sim/sim.test.ts` | 21 | 8대 정상 시작·이력 ≥ 60매·정상 이탈 점 0(1시간 뒤에도)·A06·LINK·지연 주입·해제·15초/매·전처리/원본·SQL 거절 7종·예시 10개 실행 |
| `src/charts/model.test.ts` | 11 | ±3σ 띠·평균선 위치, 이탈 점 = flagged, 정상 구간 겹쳐 보기, trace 상태 개수·사유·빈 구간 선 끊기, SQL 결과 → 시간 축/행 순서 |
| `src/views/Screens.test.ts` | 9 | SCR-01 정상 색 0·끊김 comm+blink·A06 배너 7항목 / 시연 줄 inject·clear 호출 / SCR-05 결과·거절·전처리↔원본·설정 적용 / SCR-03 회색 예시 |
| `src/components/GhostInput.test.ts` | 7 | placeholder, Tab(preventDefault), ↓·다른 예시 순환, 입력 시 숨김, Ctrl+Enter |
| `src/api/real/fmcReal.test.ts` | 6 | `POST /api/demo/inject {equipment_id, kind}`·clear, `POST /api/fmc/sql` 400 → 거절 결과, trend·trace 쿼리, 계약 2종 정규화 |
| 기존(W1-P4-05) `sse.test.ts`·`ChatParts.test.ts`·`HopChip.test.ts` | 17·9·8 | 그대로 통과 |

캡처 요약(`npm run capture`, Chrome 158 대체 실행 — Playwright Chromium 미설치):

| 파일 | 끊김/지연 표시 · 무채색 | 문서 높이 | 글자 노드 · 최소 크기 · 최소 대비 |
|---|---|---|---|
| SCR-01 | 0곳 · 0 | 900 | 179 · 13px · 5.99 |
| SCR-01-A06-EQP05 | 0곳 · 0 | 1,191(+full) | 211 · 13px · 5.00 |
| SCR-01-LINK-EQP03 | comm 9곳(색 94개) · 0 | 1,037(+full) | 198 · 13px · 5.16 |
| SCR-02 | comm 1·delayed 1(범례) · 0 | 900 | 166 · 13px · 5.33 |
| SCR-03 | comm 1(①답 구간) · 0 | 900 | 123 · 13px · 4.82(placeholder) |
| SCR-04 | delayed 1(지난 지연 행) · 0 | 900 | 74 · 13px · 5.41 |
| SCR-05 | 0 · 0 | 1,339(+full) | 273 · 13px · 5.99 |
| SCR-05-raw | 0 · 0 | 1,171(+full) | 120 · 13px · 4.82(placeholder) |

## 4. 실패·재시도 기록

| # | 증상 | 원인 | 수정 | 재검증 |
|---|---|---|---|---|
| 1 | 캡처 대비 검사 3.77:1(끊김 점멸 글자) | 점멸 애니메이션 꺼짐 반쪽(opacity .55)에서 잼 | 검사 때 애니메이션을 캡처와 같은 켜짐 상태로 멈추고 잼. **꺼짐 반쪽은 대비가 낮다**(점멸 설계, FMC-F008-AC1) — 사실로 남김 | 5.16:1 PASS |
| 2 | trace에 Step 경계마다 가짜 오르막 | 제외된 안정화 구간을 선이 이어 그림 | 점 간격 중앙값 × 2.5 넘으면 선을 끊음(`gapPx`) + 시험 | PASS |
| 3 | 정상인데 ±3σ 이탈 점(센서 11 × 8대 중 최대 4개) — 사용자 지적 "처음부터 이상"과 같은 문제 | 저속 센서에서 스파이크가 σ를 부풀려 남음, 학습 30매 σ 과소 | 이상치 σ를 중앙값·MAD로, 기준선 50매, 웨이퍼 간 흔들림 ±2.2σ 안, 최소 σ = 공칭 × 0.8(목업 값) | 이탈 0(1시간 뒤에도) PASS |
| 4 | 전처리 [적용] 실패 "could not be cloned" | Vue 반응형 Proxy를 `structuredClone` | JSON 복사로 바꿈(브라우저에서도 같은 오류였음 — 시험이 잡음) | PASS |

- 단계 중 실수: 지운 목업 JSON 3개를 `git rm --cached`로 스테이징했다가 `git restore --staged`로 그 3개만 되돌림(색인 원래대로, 커밋 없음).

## 5. 남은 것

| # | 내용 | 다음 |
|---|---|---|
| 1 | 실연동 캡처·주입 15초 반영(실측) 미실행 — 게이트웨이 미기동 | 통합(`app/scripts/dev-up.sh`) 뒤 `npm run capture:live`, `/api/demo/inject` → 화면 반영 시간 측정 |
| 2 | B(fmc-data)·A(fmc-live) 실제 응답 필드 미대조 | `P3_설계/api/fmc-data.yaml` 갱신본과 `fmcReal.ts` 정규화 함수 대조 |
| 3 | PPT 재생성 | 화면설계서 §5 S-13 |
| 4 | 조치 선택 기록 API 없음(화면만) | 화면설계서 §5 S-7 |
| 5 | `00_산출물목록.md` 행 — 이 작업 범위 밖이라 안 고침 | 넣을 행: `W1-P3-06-D | P4_개발/W1-P3-06_D_fmc-web_검증.md | fmc-web 재설계(SCR-01 정상 먼저·그래프, SCR-05 신규, 회색 예시) | 검증(목업)` |
