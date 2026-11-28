# W1-P4-L06 fmc-web 학습 가이드 — 화면 코드 읽는 순서와 자동 배치·크기 조절

| 항목 | 내용 |
|---|---|
| 문서 ID | W1-P4-L06 |
| 주차·단계 | 1주차 · P4 개발(학습) |
| 작성일 | 2026-11-28 (갱신: 같은 날 W1-P3-06 Q — 동시 다발 이상 화면·색 네이비 반영) |
| 입력(근거) | `app/services/fmc-web/` 소스 전체(`src/**`, `vite.config.ts`, `vitest.config.ts`, `package.json`, `scripts/*.mjs`, `Dockerfile`), 저장소 `.claude/launch.json`(fmc-web-mock·fmc-web-live), `P3_설계/W1-P3-06_모니터링재설계.md` §2~§6, `P4_개발/W1-P3-06_N_최종화면_검증.md`, `P4_개발/W1-P3-06_P_이름표배치_크기조절_검증.md` |
| 상태 | 초안 |

- 아래 `파일:줄`은 모두 2026-11-28 10시경 **읽은 시점 기준**이다. 코드가 바뀌면 줄 번호가 밀린다(`grep -n`으로 다시 찾는다).
- 경로는 `src/` 기준으로 쓴다. 전체 경로는 `jang_retail-chatbot/실습산출물/1주차/app/services/fmc-web/src/`.
- 이 문서를 쓰면서 빌드·테스트·dev 서버는 실행하지 않았다. 명령은 `package.json`에 적힌 그대로 옮겼다.

---

## 1) 한 줄 요약

- FMC 모니터링 웹은 **화면(View) → Pinia 스토어 → `api/index.ts` 한 곳**으로 데이터를 받고, `api/index.ts`가 환경 변수 `VITE_MOCK`으로 **브라우저 안 시뮬레이터(목업)** 또는 **실제 `/api`(Vite 프록시 → api-gateway)** 를 고른다. 그래프·장비 그림은 라이브러리 없이 SVG를 직접 그린다.

---

## 2) 폴더 구조(중요 파일만)

```
fmc-web/
├─ package.json              npm 스크립트(dev·test·capture …)와 고정 버전
├─ vite.config.ts            포트 5183, /api 프록시(FMC_API_TARGET, 기본 :18080)
├─ vitest.config.ts          jsdom, VITE_MOCK=true 고정
├─ scripts/                  Playwright 캡처·색 검사·배치 검사(.mjs)
└─ src/
   ├─ main.ts                앱 시작: Pinia + Router + CSS 2개
   ├─ App.vue                상단 바·시연 줄(DemoBar)·폴링 시작
   ├─ config.ts              USE_MOCK, POLL_MS(VITE_* 해석)
   ├─ router/index.ts        5개 화면 경로
   ├─ views/                 화면 5개(Monitor·PathMap·Data·Chat·History)
   ├─ stores/monitor.ts      라인 상태·장비 8대·경로·알람·시연(주기 조회)
   ├─ stores/chat.ts         질문 창 메시지·SSE 이벤트 누적
   ├─ api/
   │  ├─ index.ts            FmcApi 인터페이스, 목업/실제 선택
   │  ├─ types.ts            응답·화면 타입
   │  ├─ shape.ts            응답 → 화면 모양(목업·실제 공통)
   │  ├─ labels.ts           센서·규칙 한국어 이름, % 표시
   │  ├─ mock.ts             목업 질문 SSE(chat.json)
   │  ├─ schemaApi.ts        스키마 브라우저 전용 API(목업/실제 자체 선택)
   │  ├─ real/               fmcReal(데이터·시연), chatReal(SSE), sse(파서), http, adapt
   │  └─ sim/                sim.ts(8대 시뮬레이터), sql.ts(목업 SQL 검사·실행)
   ├─ charts/model.ts        그래프 좌표 계산(순수 함수)
   ├─ components/            그래프·장비 그림·입력칸·칩·시연 줄
   │  └─ diagram/            layout.ts(그림 좌표·센서 자리), place.ts(이름표 자동 배치)
   ├─ composables/           useWidth(요소 폭), useResize(끌어서 크기 조절)
   ├─ styles/                base.css(회색·글자 크기), comm.css(끊김·지연 네이비 전용)
   ├─ mock/data/             chat.json(질문 4가지), paths.json(경로 구간 틀)
   └─ dev/                   장비 그림 미리보기 하네스(라우터에 없음)
```

---

## 3) 구조도

### 3-1. 데이터가 흐르는 길(flowchart)

```mermaid
flowchart LR
  subgraph V["화면 View"]
    MV["MonitorView"]
    PV["PathMapView"]
    DV["DataView"]
    CV["ChatView"]
    HV["HistoryView"]
    DB["DemoBar<br/>App.vue 안"]
  end
  subgraph S["Pinia 스토어"]
    MS["stores/monitor.ts"]
    CS["stores/chat.ts"]
  end
  IDX{"api/index.ts<br/>USE_MOCK ?"}
  SB["SchemaBrowser"] --> SAPI{"api/schemaApi.ts<br/>USE_MOCK ?"}
  subgraph MOCK["목업 = 브라우저 안"]
    SIM["sim/sim.ts MockFmc"]
    SQL["sim/sql.ts"]
    MCH["api/mock.ts + chat.json"]
  end
  subgraph REAL["실제"]
    FR["real/fmcReal.ts"]
    CR["real/chatReal.ts + sse.ts"]
  end
  SH["shape.ts 정규화"]
  PX["Vite 프록시 /api<br/>FMC_API_TARGET"]
  GW["api-gateway :18080"]

  MV --> MS
  PV --> MS
  HV --> MS
  DB --> MS
  MV -- "추세·trace·스냅샷 직접" --> IDX
  DV --> IDX
  DV --> SB
  CV --> CS --> IDX
  MS --> IDX
  IDX -- "true" --> SIM
  IDX -- "true" --> SQL
  IDX -- "true" --> MCH
  IDX -- "false" --> FR
  IDX -- "false" --> CR
  SIM --> SH
  FR --> SH
  FR --> PX
  CR --> PX
  SAPI -- "false" --> PX
  PX --> GW
```

- 라인 상태(장비 8대·경로·알람)는 스토어가 받는다. 추세·trace·스냅샷·SQL은 화면이 `api`를 직접 부른다.
- 스키마 브라우저는 `api/index.ts`를 쓰지 않고 `schemaApi.ts`가 따로 목업/실제를 고른다(`api/schemaApi.ts:406`).

### 3-2. 모니터 화면 폴링 한 바퀴(sequenceDiagram)

```mermaid
sequenceDiagram
  participant App as App.vue
  participant MS as monitor 스토어
  participant API as api(index.ts)
  participant GW as Vite 프록시 → 게이트웨이
  participant MV as MonitorView
  App->>MS: onMounted: load() + startPolling()
  loop POLL_MS마다(기본 5초)
    MS->>API: lineSummary·equipment·alerts·demoState (동시에)
    API->>GW: GET /api/fmc/line/summary, /equipment, /alerts, /api/demo/state
    GW-->>API: JSON
    API-->>MS: shape.ts로 정규화한 값
    MS->>MS: 저장, 초점 장비 정하기(pinned 아니면 가장 나쁜 장비)
    MS->>API: path(id) × 8
    MS->>MS: lastLoaded = 지금
    MS-->>MV: lastLoaded 바뀜(watch)
    MV->>API: trend + tttm → trace, snapshot
    API-->>MV: 그래프·그림 값 갱신
  end
```

- 조회가 끝나기 전에 다시 부르면 겹쳐 부르지 않고, 끝난 뒤 한 번 더 부른다(`stores/monitor.ts:74-90`, `views/MonitorView.vue:129-147`).

### 3-3. 주입 버튼 → 그림 이름표가 빨갛게(sequenceDiagram)

```mermaid
sequenceDiagram
  actor U as 사용자
  participant DB as DemoBar
  participant MS as monitor 스토어
  participant API as api
  participant LIVE as fmc-live·fmc-data
  participant MV as MonitorView
  participant ED as EquipmentDiagram
  U->>DB: 장비 EQP-05, 주입 A06, [주입]
  DB->>MS: inject(eq, kind)
  MS->>API: api.inject
  API->>LIVE: POST /api/demo/inject {equipment_id, kind}
  LIVE-->>API: DemoState(injected 목록)
  MS->>MS: selected = eq, pinned = false, load()
  Note over LIVE: 실제 모드는 fmc-data 판정 루프가 알람을 만들 때까지<br/>다음 조회들에서 바뀐다(N 검증 실측 18~38초)
  MS->>API: equipment·alerts (다음 조회)
  API-->>MS: state='anomaly', 알람의 value_anomaly
  MS-->>MV: equipment·alerts·lastLoaded 바뀜
  MV->>MV: activeAlert → vaRaw → va(알람 센서 svid)
  MV->>API: snapshot(EQP-05)
  MV->>ED: diagramSensors(알람 svid는 state 'anomaly')
  ED->>ED: .dtag.bad 적색 테두리, 부품 .part-bad 적색 선
```

- 목업이면 `API->>LIVE` 대신 `mockSim.inject`가 브라우저 안에서 바로 바꾼다. 값 이상은 **직전 5매부터** 적용한다(`api/sim/sim.ts:554`).
- 그림 이름표를 적색으로 바꾸는 곳: `views/MonitorView.vue:92-108`(알람 센서면 `state: 'anomaly'`), 스타일 `components/EquipmentDiagram.vue:616`.

### 3-3b. A07 + A08 동시 주입 → 계통별 판정 → 배너 2개 [최근 변경(W1-P3-06 Q·R, 2026-11-28)]

```mermaid
sequenceDiagram
  actor U as 사용자
  participant DB as DemoBar(체크 박스)
  participant MS as monitor 스토어
  participant LIVE as fmc-live
  participant DATA as fmc-data
  participant MV as MonitorView
  U->>DB: EQP-05 고르고 A07 체크
  DB->>MS: inject(EQP-05, A07)
  MS->>LIVE: POST /api/demo/inject
  U->>DB: 같은 장비 A08 체크
  DB->>MS: inject(EQP-05, A08)
  MS->>LIVE: POST /api/demo/inject (앞 주입은 그대로 남음)
  Note over DATA: 판정 루프가 계통(gas·thermal)마다 따로 전이<br/>ops.alert VALUE 행 2개
  MS->>DATA: equipment·path·judgement 폴링
  DATA-->>MS: value_anomalies 2건(gas, thermal), judgement.anomalies
  MS->>MS: faults 계산 → sortFaults(끊김 > 지연 > 값 이상, 시작 순)
  MS-->>MV: faults 2건
  MV->>MV: 배너 2개 · 오른쪽 패널 '값 이상 2건' · 그림 이름표 NH3·히터 적색
  U->>DB: A07 체크 해제
  DB->>MS: clear(EQP-05, A07) → POST /api/demo/clear {equipment_id, kind}
  Note over MV: 폴링 뒤 A08 배너만 남음
```

- 체크 상태는 `/demo/state`의 `injected`를 따른다(`DemoBar.vue:25` `onKinds`, `:28-33` `toggle` — 체크 = `mon.inject`, 해제 = `mon.clear(eq, kind)`, 끝나면 서버 상태로 되돌려 맞춤).

---

## 4) 라우트·화면 표

- **Vue Router**: 주소(`/monitor` 등)에 맞는 화면 컴포넌트를 바꿔 끼우는 공식 라이브러리. `createWebHistory`라 주소에 `#`이 없다.

| 주소 | 이름 | 화면 파일 | 화면 ID·제목 | 불러오기 | 주요 데이터 |
|---|---|---|---|---|---|
| `/` | — | → `/monitor`로 보냄 | — | — | — |
| `/monitor` | monitor | `views/MonitorView.vue` | SCR-01 모니터링 | 처음부터(즉시 import) | 스토어 + 추세·trace·TTTM·스냅샷 |
| `/path-map` | path-map | `views/PathMapView.vue` | SCR-02 수집 경로 지도 | 처음 열 때(지연 import) | 스토어 `paths` |
| `/data` | data | `views/DataView.vue` | SCR-05 데이터 확인 | 지연 | SQL·전처리·trace·스키마 |
| `/chat` | chat | `views/ChatView.vue` | SCR-03 질문 창 | 지연 | chat 스토어(SSE) |
| `/history` | history | `views/HistoryView.vue` | SCR-04 알람·상태 이력 | 지연 | 스토어 `alerts` |
| 그 밖 | — | → `/monitor` | — | — | — |

- 근거: `router/index.ts:8-14`. 탭 이름은 `App.vue:13-20`, 화면 제목은 `router.afterEach`(`router/index.ts:18-20`)가 `document.title`에 넣는다.
- `App.vue`는 모든 화면 위에 상단 바와 시연 줄(`DemoBar`)을 두고, 화면 오른쪽 아래에 화면 ID(`route.meta.scr`)를 보인다(`App.vue:55`, `App.vue:60`).
- `dev/`(`preview.html`·`preview-main.ts`·`DiagramPreview.vue`)는 라우터에 없다. 장비 그림만 따로 띄우는 개발용 페이지다(`/src/dev/preview.html?state=normal|anomaly|down`).

---

## 5) 스토어

- **Pinia**: Vue 공식 상태 저장소. 여러 화면이 같은 값을 나눠 쓰게 한다. 여기서는 `defineStore('이름', () => { … })` 함수 모양(setup 스토어)으로 쓴다 — `ref`가 상태, `computed`가 계산 값, 일반 함수가 액션.

### 5-1. `stores/monitor.ts` — 라인 상태

| 구분 | 이름 | 뜻 | 줄 |
|---|---|---|---|
| 상태 | `summary` | 라인 현황(정상 대수·최대 수신 지연·KPI) | 34 |
| 상태 | `equipment` | 장비 8대 행 | 35 |
| 상태 | `paths` | 장비별 수집 경로 8개 | 36 |
| 상태 | `alerts` | 알람·상태 전이 목록 | 37 |
| 상태 | `demo` | 시연 주입 상태(`/api/demo/state`) | 38 |
| 상태 | `selected`·`pinned` | 초점 장비, 사용자가 직접 골랐는지 | 39-41 |
| 상태 | `loadError`·`demoError`·`busy`·`lastLoaded` | 조회 실패 글자, 시연 실패 글자, 주입 중, 마지막 조회 시각 | 42-45 |
| 액션 | `loadOnce()` | 4개 동시 조회 → 저장 → 초점 장비 → 경로 8개 → `lastLoaded` | 52-69 |
| 액션 | `load()` | 한 번에 하나만. 도중에 또 부르면 끝난 뒤 1번 더 | 74-90 |
| 액션 | `select(id)` | 초점 장비 고정(`pinned = true`) | 92-95 |
| 액션 | `startPolling()`·`stopPolling()` | `setInterval(load, POLL_MS)` | 97-104 |
| 액션 | `inject()`·`clear(equipmentId?, kind?)` | 시연 주입·해제 → 바로 `load()`. **[최근 변경 Q]** `clear`에 kind를 주면 그 주입 하나만 해제 | 139, 154 |
| 계산 | `problems` | 정상이 아닌 장비, 나쁜 순 | 133 |
| 계산 | `lineState`·`lineLabel` | 상단 '라인 상태' 글자·색 | 135-144 |
| 함수 | `activeAlert(eqId)` | 그 장비의 진행 중 알람(최근이 '회복'이면 없음) | 147-154 |
| 함수 **[최근 변경 Q]** | `statesOf(e)` | 장비의 상태 전부(서버 `states[]`, 없으면 `state` 하나), 나쁜 순 | 20-24 |
| 함수 **[최근 변경 Q]** | `valueFaults(eqId)`·`pathFaults(eqId)` | 그 장비의 이상 계통 전부(judgement `anomalies[]`) · ok 아닌 구간 전부(경로 `faults[]` → 장비 `path_faults[]` 순) | 215-229 |
| 계산 **[최근 변경 Q]** | `faults` | 라인 전체 이상 목록. 이상 1건 = `Fault` 1개(구간 하나 또는 계통 하나). 배너가 이 목록을 그대로 그린다 | 235-251 |
| 함수 **[최근 변경 Q]** | `sortFaults(fs)` | 끊김 > 지연 > 값 이상, 같은 종류면 시작 시각 빠른 순 | 41 |

- **[최근 변경 Q] 이전 서버(0.2.0)가 새 필드를 안 주면** `states`는 `state` 하나로, 배너는 진행 중 알람 1건으로 되돌아간다(`stores/monitor.ts` 머리 주석 6-7줄). 화면이 새 필드를 못 받아도 깨지지 않는다.
- 나쁜 순서: 끊김 4 > 장비 이상 3 > 재인증 2 > 지연 1 > 정상 0(`SEVERITY`, 20줄).
- 초점 장비 규칙: 사용자가 고르지 않았으면(`pinned=false`) 가장 나쁜 장비로 옮긴다. 모두 정상이면 그대로 둔다(59-62줄).
- `demoState()` 실패는 `null`로 넘긴다(54줄). 시연 서버가 없어도 모니터 화면은 뜬다.
- 조회 실패: 이전 값을 그대로 두고 `loadError`만 바꾼다(65-68줄). `App.vue:56`이 "갱신 실패(이전 값 표시 중…)"를 보인다.
- 폴링은 `App.vue:24-28`에서 한 번만 시작한다. 화면을 바꿔도 타이머는 하나다. `PathMapView`·`HistoryView`는 첫 조회 전이면 `mon.load()`를 한 번 더 부르지만 `load()`가 겹침을 막는다.
- `MonitorView`의 추가 조회: 스토어의 `lastLoaded`가 바뀔 때마다 추세·스냅샷을 다시 받는다(`views/MonitorView.vue:220-223`). 즉 그래프 주기 = 스토어 주기.

### 5-2. `stores/chat.ts` — 질문 창

| 구분 | 이름 | 뜻 | 줄 |
|---|---|---|---|
| 상태 | `messages` | 질문·답 목록(답은 `text`·`citations`·`steps`·`done`·`error`) | 41 |
| 상태 | `busy`·`conversationId` | 답 받는 중, 대화 이어 가기 ID | 42-43 |
| 상태 | `counts` | 이벤트 5종 개수 | 44 |
| 내부 | `fill(msg, text)` | 스트림 이벤트를 하나씩 받아 답 메시지에 붙임 | 48-71 |
| 액션 | `ask(text)` | 질문·빈 답 추가 → `fill` | 73-83 |
| 액션 | `retry(id)` | 오류 난 답을 비우고 같은 질문으로 다시 | 86-96 |
| 함수 | `agentChips(steps)` | agent 시작·끝 이벤트 → 진행 칩 목록 | 27-38 |

- 이벤트별 처리: `agent` → `steps`, `citation` → `citations`, `token` → `text`에 이어 붙임, `done` → `done` + `conversation_id` 저장, `error` → `error` 글자(51-63줄).
- 주기 조회는 없다. 질문할 때만 스트림을 연다.

---

## 6) api 어댑터

### 6-1. 목업과 실제를 무엇으로 고르나

- `config.ts:10` — `USE_MOCK`은 `VITE_MOCK`이 **없거나 빈 값이면 true**, `'false'`일 때만 false다.
  ```ts
  export const USE_MOCK: boolean = mockEnv === undefined || mockEnv === '' ? true : mockEnv !== 'false'
  ```
- `api/index.ts:91` — `export const api = USE_MOCK ? mockApi : realApi`. 화면·스토어는 이 `api`만 쓴다.
- `api/index.ts:19` — `apiMode`('mock'|'real'). 상단 바 '목업 API / 실제 API' 글자(`App.vue:53`)와 화면 설명 글자에 쓴다.
- 두 쪽 모두 같은 인터페이스 `FmcApi`(`api/index.ts:28-47`)를 지킨다 → 화면은 어느 쪽인지 몰라도 된다.

| 함수 | 목업(`mockApi`, index.ts:65-83) | 실제(`realLive`, real/fmcReal.ts:25-61) |
|---|---|---|
| `lineSummary`·`equipment`·`sensors`·`trend`·`trace`·`tttm`·`alerts`·`snapshot` | `mockSim.*` 결과를 봉투(`envelope`)에 싸서 `shape.ts` 통과 | `GET /api/fmc/...` → `shape.ts` 통과 |
| `path` | `mockSim.path()`가 화면 모양을 바로 돌려줌 | `GET .../path` → `real/adapt.ts toPathStatus` |
| `runSql` | `sim/sql.ts runMockSql`(검사 + 흉내 실행) | `POST /api/fmc/sql` |
| `sqlExamples` | `sim/sql.ts exampleList` | `GET /api/fmc/sql/examples` |
| `getPreprocess`·`putPreprocess` | `mockSim` 설정 | `GET`·`PUT /api/fmc/preprocess/config` |
| `demoState`·`inject`·`clear` | `mockSim` | `GET /api/demo/state`, `POST /api/demo/inject`·`/clear` |
| `streamChat` | `api/mock.ts`(chat.json 스크립트) | `real/chatReal.ts`(`POST /api/chat/stream`) |

- 목업 시뮬레이터는 페이지를 새로 고치면 처음 상태(8대 정상)로 돌아간다(`api/index.ts:49-53`).
- 목업 동작 요약(`api/sim/sim.ts:1-12`): 8대, 15초마다 웨이퍼 1매(`WAFER_PERIOD_S`, 33줄), 처음 120매 이력, 난수는 해시로 고정. 끊김 주입은 90초 전부터 조용함(546줄), 지연은 40초 늦게 보임.
- HTTP 도우미 `real/http.ts`
  - `getJson`(21줄): 2xx가 아니면 `ApiError`를 던진다 → 스토어가 잡아 '갱신 실패'.
  - `sendJson`(48줄): POST·PUT. 예외로 바꾸지 않고 `{ok, status, body}`를 돌려준다 → SQL 거절 사유(400)를 화면에 그대로 보이려고.

### 6-2. `shape.ts` — 서버 응답을 화면 모양으로

- 원칙: **판정하지 않는다**. 상태·이탈 여부는 서버 값을 옮기기만 한다(`api/shape.ts:8`).

| 함수 | 하는 일 | 줄 |
|---|---|---|
| `items(body)` | `{items:[…]}` 봉투든 맨 배열이든 배열로 | 17-21 |
| `normEquipment` | 새 계약 `state` 또는 옛 계약 `worst_state`·`value_alarm`을 `LiveState`로, 빈 칸은 `'—'` | 26-44 |
| `normAlert(s)` | 값 이상 7항목을 `value_anomaly`·`value_alarm`·평평한 필드 셋 중 무엇이 와도 `ValueAlarm`으로 | 50-87 |
| `normLineSummary` | KPI 숫자가 아니면 `null`(화면은 '판정 중' 글자) | 89-92 |
| `normTrend` | 점별 `expected`·`ucl`·`lcl`이 없으면 기준선 값으로 채움, 값 없는 점은 `null`·`flagged=false` | 102-117 |
| `normTrace` | 값이 숫자가 아니면 `null` | 119-121 |
| `normSnapshot` | 센서 배열(`sensors` 또는 `items`), 모르는 상태 글자는 `normal` | 143-165 |
| `shortWafer` | 긴 웨이퍼 ID를 'LOT 뒤 4자리 · W10'으로 | 127-134 |

- 경로는 `real/adapt.ts`가 맡는다: `toHopState`(13-15줄, `down`→`comm`, `unknown`은 중립), `toPathStatus`(56-76줄, 구간 목록·원인 구간·담당·사유).

### 6-3. SSE 파서(`real/sse.ts`)

- **SSE(Server-Sent Events)**: 서버가 HTTP 응답 하나를 열어 둔 채 `event:`·`data:` 줄을 계속 보내는 방식. 빈 줄이 이벤트 하나의 끝이다.
- 브라우저 `EventSource`는 GET만 된다. 질문은 POST라서 `fetch` 응답 본문(ReadableStream)을 직접 읽는다(`sse.ts:6`).
- 층 3개:
  1. `readSse(body)`(114-131줄): 바이트 → 글자. `TextDecoder(..., {stream:true})`가 잘린 한글(UTF-8) 글자를 다음 조각과 이어 준다. 끝나면 `flush()`. 중간에 멈추면 `reader.cancel()`.
  2. `SseParser.push(chunk)`(44-76줄): 줄 끝(`\n`·`\r\n`·`\r`)마다 한 줄씩 처리. 덜 온 줄은 `buffer`에 남긴다. 조각이 `\r`로 끝나면 `pendingCR`로 기억해 다음 조각 첫 `\n`을 건너뛴다(52줄, 67줄) — 빈 줄로 착각하지 않게.
  3. `processLine`(92-103줄): 빈 줄 → `dispatch()`로 이벤트 완성. `:`로 시작 → 주석(keep-alive) 무시. `event`·`data`만 쓰고 `data` 여러 줄은 `\n`으로 잇는다. 콜론 뒤 공백은 하나만 뗀다(`event:agent`·`event: agent` 둘 다 됨).
- `toStreamEvent(raw)`(146-170줄): JSON이 아니면 버리고(null), 종류는 SSE `event` 이름 → 없으면 `data.type`. `token.text`·`agent.node`·`citation.id`가 없으면 버림. `done.route`가 없으면 빈 배열.
- `chatReal.ts`의 약속(5-15줄): 어떤 실패도 예외로 던지지 않고 `error` 이벤트 하나로 끝낸다(HTTP 오류, `NETWORK_ERROR`, `CLIENT_TIMEOUT` 180초, `STREAM_INCOMPLETE`). 그래서 chat 스토어는 목업·실제 구분 없이 이벤트만 본다.

---

## 7) 그래프·컴포넌트

### 7-1. 그래프 좌표 계산(`charts/model.ts`)

- **SVG viewBox**: SVG 안쪽 좌표계(`0 0 폭 높이`). 실제 그려지는 크기와 다르면 비율대로 늘거나 준다.
- 추세·trace·SQL 그래프는 `viewBox`를 **실제 픽셀 폭**으로 둔다(`TrendChart.vue:29`, `TraceChart.vue:22`, `ResultCharts.vue:23`). 그래서 SVG 1단위 = 화면 1px, 축 글자가 늘거나 줄지 않는다. 폭은 `composables/useWidth.ts`(ResizeObserver로 잰 요소 폭)가 준다.
- 공통 도구

| 함수 | 하는 일 | 줄 |
|---|---|---|
| `linear(d0,d1,r0,r1)` | 값 범위 → 화면 범위 1차 변환(범위 0이면 1로) | 13-16 |
| `niceTicks(min,max,count)` | 1·2·2.5·5·10 × 10ⁿ 간격 눈금 | 19-28 |
| `frame(box)` | 여백(기본 왼 64·오 16·위 12·아래 30) 뺀 그림 영역 | 45-48 |
| `timeBreaks(ts)` | 시각 간격이 중앙값 × 2.5를 넘으면 그 앞에서 선을 끊음 | 77-82 |
| `segPath(pts)` | 값이 `null`이거나 끊김 표시면 `M`(펜 들기), 아니면 `L` | 85-97 |

- `trendModel(t, box, overlay, ruleLabel)`(104-182줄) — 웨이퍼 요약값 추세
  - x = 점 순서(웨이퍼 1매 = 1칸). 최근 점이 늘 오른쪽 끝(`off = n - shown.length`, 121줄).
  - y 범위 = 값·ucl·lcl·겹쳐 보기 값의 최소~최대 + 8% 여백(109-117줄).
  - 선을 끊는 곳: 값 없는 점, 시각 빈 구간, 세정(세정 후 매수가 줄어듦)(123-126줄).
  - 띠 = 점별 `lcl~ucl`을 위 경계 →, 아래 경계 ←로 닫은 다각형. 구간마다 따로(138-154줄).
  - 겹쳐 보기 = 직전 구간의 **정상 점만**(flagged 아님 + 자기 띠 안). 아니면 끊음(178줄).
  - 이탈 점 = 서버 `flagged` 그대로(180줄).
- `traceModel(tr, box, {markers})`(214-248줄) — 웨이퍼 한 장 안 시계열
  - x = 첫 시각부터 초. Step 바탕 띠는 다음 Step 시작까지.
  - `markers=false`(전처리 보기)면 제외 점을 그리지도, y 범위에 넣지도 않는다(218줄).
  - 선은 Step이 바뀌거나 간격이 중앙값 × 2.5를 넘으면 끊는다(`tracePath`, 203-206줄).
- `resultSeries(r)`(261-277줄) — SQL 결과를 그래프로: 시각 열(이름 + ISO 값)이 있으면 x, ID 같은 열(`_id`·`svid`·`n`)은 빼고 숫자 열 최대 4개. `seriesModel`(280-298줄)이 칸 하나를 그린다.

### 7-2. 컴포넌트 표

| 컴포넌트 | 쓰는 곳 | 하는 일 |
|---|---|---|
| `TrendChart.vue` | MonitorView | `trendModel` 결과 그리기, 점 누르면 `pick`(그 웨이퍼 trace) |
| `TraceChart.vue` | MonitorView(작게, 전처리), DataView(크게, 원본/전처리) | `traceModel` 결과 그리기, 제외 ×·보정 □ |
| `ResultCharts.vue` | DataView | SQL 숫자 열마다 작은 그래프 |
| `EquipmentDiagram.vue` | MonitorView | PECVD 그림 + 센서 이름표(8절) |
| `GhostInput.vue` | DataView(SQL), ChatView(질문) | 회색 예시 입력칸 |
| `SchemaBrowser.vue` | DataView 왼쪽 | 표·열 보기, head·info·describe·value_counts |
| `SqlBlock.vue` | **ChatView** | 답에 실린 '실행한 SQL' 접이식 |
| `HopChip.vue` | MonitorView 경로 띠 | 구간 칩(끊김 네이비, 확인 불가 중립) |
| `AgentChips.vue`·`CitationChips.vue` | ChatView | 진행 칩, 출처 칩 |
| `DemoBar.vue` | App.vue(모든 화면) | 시연 주입·해제 |

### 7-2b. MonitorView — 이상이 여럿일 때 [최근 변경(W1-P3-06 Q·R, 2026-11-28)]

| 영역 | 규칙 | 코드 |
|---|---|---|
| 상단 배너 | 이상 1건마다 1개. 장비 수·건수 제한 없음(예전: 문제 장비 앞 3대·장비마다 1건). 7항목은 건마다: 값 이상(장비·원인 분류·센서·값·기대값·판정 규칙·권장 조치) / 경로(장비·구간·경과·마지막 수신·미수신·담당·조치) | `MonitorView.vue:262-311` `valueBanner`·`pathBanner`·`banners` |
| 6건 넘으면 | 6건만 펼치고 '나머지 n건 펼치기' 단추(`banner-more`) | `:313-316` `BANNER_MAX = 6`, 템플릿 `:369-373` |
| 장비 표 상태 칸 | 함께 있는 상태 전부 태그로(예: `통신 끊김` + `장비 이상 2`). 이상 계통이 2개 이상이면 건수를 붙임 | `:252-255`, 칸 `:396` |
| 오른쪽 패널 | 선택 장비의 경로 이상 구간 전부(`side-path-fault`) + 값 이상 계통 전부(`side-value-anomaly`, 분류·센서·값/기대·규칙·시작·영향 웨이퍼) | `:322` `sideMode`, `:519-596` |
| 장비 그림 | 이상 계통의 센서 이름표 전부 적색(`focusValues` 계통마다 알람 센서 `state: 'anomaly'`) | `:92-108` |
| 수집 경로 화면 | 마지막 열에 이상 구간 전부(`PathStatus.faults`, 원인 구간 표시, 확인 불가는 맨 뒤) | `PathMapView.vue:41` `faultsOf`, `:127-135` |
| 끊김 중인 장비의 값 이상 | 끊기기 전에 시작된 값 이상은 계속 보인다(마지막 값 기준 — 새 판정은 없음) | 설계 §Q |

### 7-3. 회색 예시 입력(`GhostInput.vue`)

- 입력칸이 비면 예시 하나를 `placeholder`로 보인다(24줄 `ghost`). 색 `--ghost #666` + 기울임(98줄).
- 키(36-47줄): **Tab** = 예시 채움(`accept` → `update:modelValue`), **↓** 또는 '다른 예시' 버튼 = 다음 예시(끝이면 처음), 여러 줄 모드에서 **Ctrl/⌘+Enter** = `submit`.
- 글자를 치면 `placeholder` 기본 동작으로 예시가 사라진다.
- 예시 원천: `api.sqlExamples()`. SQL 창은 `kind === 'sql'`만(`DataView.vue:30`), 질문 창은 질문·SQL을 번갈아(`ChatView.vue:31-40`). 설계 §5와 같다.

### 7-4. SQL 창(`DataView.vue`·`SchemaBrowser.vue`, 그리고 `SqlBlock.vue`)

- DataView ① SQL 창: `GhostInput`(multiline) → [실행] → `api.runSql(sql)`(37-49줄).
  - 성공: 행 수·시간(212-214줄), '실행한 SQL' `<details>`(225-228줄), 결과 표, `resultSeries`가 있으면 `ResultCharts`.
  - 거절: `code === 'SQL_REJECTED'`면 "거절 — SQL 검사기 · DB 호출 0회"(217-221줄).
- 목업 검사기 `sim/sql.ts checkSql`(19줄~): 주석 제거 → 세미콜론 두 문장 금지 → 첫 단어 SELECT/WITH → 쓰기 키워드 금지 → FROM/JOIN 표에 허용 스키마(bronze·silver·gold·ops) → LIMIT ≤ 1,000. 실행은 예시와 글자가 같으면 시뮬레이터 계산, 아니면 첫 표 앞 행만 + `x_note`(151-173줄).
- 스키마 브라우저 → SQL 창 연결(`DataView.vue:194`)
  - `insert-sql` → `onInsertSql`: SQL 창 내용을 통째로 바꿈(66-70줄).
  - `insert-column` → `onInsertColumn`: 커서 자리에 끼우고 앞뒤 빈칸을 맞춤(72-84줄).
  - 데이터: `schemaApi.ts`. 실제는 `GET /api/fmc/schema`, `/schema/{표}/head|info|describe|value_counts`(61-90줄).
- `SqlBlock.vue`는 DataView가 아니라 **ChatView 답**에서 쓴다(`ChatView.vue:89`). `result`는 목업 전용 필드(`x_sql_result`)다.

### 7-5. 시연 줄(`DemoBar.vue` → `/api/demo`)

- **[최근 변경(W1-P3-06 Q·R, 2026-11-28)] 체크 박스 방식.** 장비(기본 EQP-05)를 고르고 **체크 박스 8개**(값 A05~A08 · 경로 LINK·PC·COL·지연)를 켜고 끈다. 체크 = 그 장비에 그 종류 주입(`mon.inject(eq, kind)`), 해제 = 그 주입만 해제(`mon.clear(eq, kind)`)(`DemoBar.vue:28-33`). 체크 상태는 `/demo/state`의 `injected`에서 읽는다(`:25`). 옛 [주입] 단추·종류 고르기는 없어졌다.
- [정상으로(장비)] = `mon.clear(eq)`(그 장비 전부, `:65`), 주입이 있으면 [전체 정상으로] = `mon.clear()`(`:66`). 아래 "주입 중 n건" 줄(`:68-71`)이 목록을 보인다.
- 주입 종류 목록: `stores/monitor.ts:22-31`(값 이상 A05~A08, 경로 LINK·PC·COL·지연).
- 실제 요청: `real/fmcReal.ts:51-60` — `POST /api/demo/inject {equipment_id, kind}`, 해제는 `POST /api/demo/clear {equipment_id?, kind?}`. 응답에 `injected`가 없으면 `GET /api/demo/state`로 다시 묻는다(54줄).
- 주입 뒤 스토어가 초점을 그 장비로 옮기고(`pinned=false`) 바로 다시 조회한다(`stores/monitor.ts:109-113`).
- 끊김 해제 뒤 재전송(스풀) 기록은 10분 안 1건만 보인다(`DemoBar.vue:21-25`).

---

## 8) 장비 그림 자동 배치 [최근 변경(W1-P3-06 P)]

- 이 절의 파일(`EquipmentDiagram.vue`, `diagram/layout.ts`, `diagram/place.ts`)은 W1-P3-06 P에서 바뀌었다. 아래는 그 변경이 끝난 뒤(2026-11-28) 코드 기준이다.
- 검증 기록: [`../W1-P3-06_P_이름표배치_크기조절_검증.md`](../W1-P3-06_P_이름표배치_크기조절_검증.md) — 창 3폭 × 그림 높이 3값에서 이름표 겹침 0.
- 이번 변경 요점: 지시선 길이 무게 `W_LEN` 1.6, 장애물 무게(그림 글자 2), 결과에 `textCover`·`maxLeader`·`leaderBlocked` 추가, 목록 보기 조건 확장, 목록 번호 자리(`numAt`), 이름표 폭만 8px 단위 올림(높이는 실측).

### 8-1. 왜 자동 배치가 필요한가

- 그림(SVG)은 `viewBox 0 0 800 520`(`layout.ts:14`)이라 화면 폭에 따라 줄어든다.
- 이름표(센서 값)는 HTML 버튼이고 글자는 16px로 고정이다. 그림만 작아지면 이름표끼리, 이름표와 부품 글자가 겹친다.
- 그래서 실제 화면 픽셀로 이름표 크기를 재고, 겹치지 않는 자리를 계산한다(`place.ts:1-16`).

### 8-2. 손으로 정한 기본 자리(`layout.ts`)

- `PLACEMENT`(`layout.ts:44-56`): 센서 11개(svid) → 부품 id(`part`), 짧은 이름, `anchor`(부품 쪽 끝점), `pin`(이름표 붙는 점), `align`(lm·rm·tc·bc: 핀의 왼쪽 가운데·오른쪽 가운데·위 가운데·아래 가운데에 붙임).
- 자동 배치 **전**(첫 그리기, jsdom 시험)에는 `tagStyle()`(59-71줄)이 핀 좌표를 %로 바꿔 놓는다.
- 자동 배치에서는 이 손 자리를 "같은 조건이면 이쪽"이라는 선호 자리(`prefer`)로만 쓴다(`EquipmentDiagram.vue:191-195 preferCenter`).

### 8-3. 배치 한 번이 도는 순서(`EquipmentDiagram.vue relayout`, 197-226줄)

1. **언제 도나**: 처음 마운트 + 그림 폭·`maxStageHeight`·Step·이름표 글자(값·상태·기대값)가 바뀔 때(227-232줄). `nextTick` 뒤 `requestAnimationFrame`에서 돈다 — 화면이 그려진 뒤 크기를 재려고.
2. **크기 재기**: 그림 칸 `clientWidth`·`clientHeight`(50px 미만이면 중단). 이름표 버튼마다 `offsetWidth`를 **8px 단위로 올림**, 높이는 올림(205-208줄). 하나라도 0이면 중단(jsdom).
3. **같으면 건너뛰기**: `폭x높이|Step|이름표 크기들`을 열쇠로 만들어 지난번과 같으면 끝(210-212줄). 5초 조회 때 값 자릿수가 조금 바뀌어도 이름표가 흔들리지 않게.
4. **배율**: `k = W / 800`(213줄). 그림 칸은 `aspect-ratio: 800/520`(565줄)이라 가로·세로 배율이 같다.
5. **장애물 모으기**(`drawingGeometry`, 149-188줄) — 이름표가 가리면 안 되는 것
   - 상자: `rect.box`·`rect.wafer`·`circle.box`. 단 가스 박스 큰 테두리는 안쪽을 비우고 네 변을 선으로 친다(158-160줄).
   - 글자·밸브: `text.lab`·`path.valve`의 `getBBox()` + 여백 2. **글자는 무게 2**(171줄) — 가리면 못 읽으니 더 피한다.
   - 선: `line.wire`·`line.link-line`·`line.tc`·`line.leader-static`, 관·벽 `path.pipe-o`·`path.wall`(M·H·V·L만 해석).
6. **배치 계산**: `placeTags({stage, tags, obstacles, lines})`(215-220줄, `place.ts:175`).
7. **결과 저장**: `laid`(이름표 왼쪽 위 px + 지시선)(221줄) → 이름표는 `left/top px`(243-246줄), 지시선은 그림 위 덮개 SVG(px viewBox)에 그린다(475-490줄).
8. **목록 보기 판정**(223줄, 아래 8-6).

### 8-4. 후보 자리(`place.ts candidates`, 120-136줄)

- 1번 후보 = 손으로 정한 자리(`prefer` 가운데).
- 그다음 = 부품 끝점(`anchor`) 둘레: **거리 10단계 × 방향 24개 = 240자리**, 합해서 이름표 하나당 후보 241개.
  - 거리(px): 4, 10, 20, 34, 52, 74, 100, 130, 166, 210(123줄).
  - 방향: 360°를 24등분(15°씩).
  - 이름표 **가장자리**가 anchor에서 그 거리만큼 떨어지게, 방향별 반폭 투영(`reach`)을 더한다(131줄).
- 후보 좌표는 반올림해 정수 px로 쓴다(165줄).

### 8-5. 비용(낮을수록 좋은 자리, `place.ts cost`, 143-159줄)

| 항목 | 계산 | 무게(상수) | 뜻 |
|---|---|---|---|
| 그림 밖 | 이름표 중 그림 밖 넓이(px²) | × 400 (`W_OUT`) | 사실상 금지 |
| 다른 이름표 | 4px 넓힌 이름표와 이미 놓은 이름표가 겹친 넓이 | × 400 (`W_TAG`) | 사실상 금지 |
| 부품·글자 가림 | 장애물과 겹친 넓이 × 장애물 무게(글자 2) | × 6 (`W_OBS`) | 그림을 가리지 않게 |
| 배관·전선 | 이름표 안을 지나는 선 길이 | × 3 (`W_LINE`) | 중간 |
| 지시선이 다른 이름표 통과 | 통과하면 1건마다 | + 900 (`W_LEADER_X`) | 어느 값인지 헷갈림 |
| 지시선이 부품 통과 | 장애물 안을 지나는 길이 | × 40 (`W_LEADER_OBS`) | 큼 |
| 지시선 길이 | anchor → 이름표 가장 가까운 점 | × 1.6 (`W_LEN`) | 부품 가까이 |
| 손 자리에서 멀어짐 | 이름표 가운데 ↔ `prefer` 거리 | × 0.08 (`W_PREF`) | 같은 조건이면 원래 자리 |

- 무게 상수 위치: `place.ts:74-81`. 지시선 = anchor에서 이름표 사각형의 가장 가까운 점까지(`leaderOf`, 138-141줄).
- 선분이 사각형 안을 지나는 길이는 Liang–Barsky 자르기로 구한다(`segInRect`, 90-107줄).

### 8-6. 놓는 순서와 다시 놓기(`placeTags`, 175-189줄)

1. **붐비는 이름표부터**: 다른 anchor가 `이름표 폭+높이` 거리 안에 몇 개인지 세서 많은 순, 같으면 svid 순(178-179줄). 자리가 적은 이름표가 먼저 고른다.
2. **탐욕 배치**: 순서대로 하나씩, 이미 놓은 이름표를 장애물로 보고 비용이 가장 낮은 후보를 고른다(`best`, 161-173줄).
3. **다시 놓기 2회**: 각 이름표를 빼고 나머지를 본 뒤 다시 고른다(183-189줄). 나중에 놓인 이름표를 알고 나서 앞 이름표가 자리를 고칠 기회.
4. 난수가 없다 → 같은 입력이면 같은 결과(`place.ts:15`).

### 8-7. 자리가 없을 때 → 목록 보기

- `placeTags`가 돌려주는 검사 값(197-211줄)
  - `ok`: 그림 밖으로 0.5px² 넘게 나간 이름표, 또는 0.5px² 넘게 겹친 이름표 쌍이 하나라도 있으면 false.
  - `textCover`: 그림 글자(무게 ≥ 2)를 가린 넓이 합.
  - `leaderBlocked`: 지시선이 장애물 안을 6px 넘게 지나는 이름표 수.
  - `maxLeader`: 가장 긴 지시선.
- 화면이 목록 보기로 바꾸는 조건(`EquipmentDiagram.vue:223`, 상수 145-146줄) — **하나라도** 맞으면:

  | 조건 | 기준 |
  |---|---|
  | `!res.ok` | 이름표끼리 겹침 또는 그림 밖 |
  | `res.textCover > 120` | 그림 글자를 120px² 넘게 가림(`LIST_TEXT_COVER`) |
  | `res.leaderBlocked > 0` | 부품을 가로지르는 지시선 1개 이상 |
  | `res.maxLeader > max(150, W × 0.3)` | 지시선이 너무 김(`LIST_LEADER_MIN` 150px) |

- 목록 보기 화면
  - 그림 위 이름표를 숨기고, 부품 옆에 번호 동그라미(반지름 화면 11px)를 그린다(453-458줄). 자리는 anchor에서 pin 방향으로 반지름 + 2만큼(`numAt`, 234-242줄).
  - 그림 아래에 같은 번호의 이름표 목록(517-538줄)과 안내 글 "그림이 작아 센서 값은 아래 목록…"(516줄).
  - 그림 크기 손잡이나 열 경계를 끌어 그림을 넓히면 다시 배치를 시도한다(9절).
- 그림에 자리가 없는 센서(`PLACEMENT`에 없는 svid)는 '그림에 없는 센서' 줄에 따로 보인다(540-556줄).

---

## 9) 크기 조절 [최근 변경(W1-P3-06 P)]

- 이 절의 파일(`composables/useResize.ts`, `views/MonitorView.vue`의 손잡이·열 경계, `App.vue` 상단 바)은 W1-P3-06 P에서 바뀌었다. 아래는 변경이 끝난 뒤(2026-11-28) 코드 기준이다.
- **composable**: Vue 3에서 상태와 동작을 묶어 여러 컴포넌트가 다시 쓰는 함수. 이름을 보통 `use…`로 짓는다(`useWidth`, `useResize`).

### 9-1. `storedSize(key, def, min, max)` — 값 하나를 브라우저에 기억(`useResize.ts:11-34`)

1. `localStorage.getItem(key)`이 숫자면 범위로 잘라(`clamp`) 시작값, 아니면 기본값(14-19줄).
2. 값이 바뀌면(`watch`) 범위 밖이면 잘라서 다시 넣고 끝, 범위 안이면 `localStorage.setItem` 저장(21-32줄).
3. 저장소를 못 쓰면(사생활 보호 모드 등) `try/catch`로 넘어가고 이번 화면에서만 유지.

### 9-2. `dragHandlers(v, {axis, sign, min, max, def})` — 손잡이 동작(`useResize.ts:45-89`)

| 입력 | 동작 | 줄 |
|---|---|---|
| 끌기(왼쪽 버튼) | 누른 점 기준 움직인 px × `sign`만큼 `v` 변경, 범위로 자름. `setPointerCapture`로 손잡이 밖으로 나가도 계속 받음. 놓으면 리스너 제거 | 48-73 |
| → 또는 ↓ | +16px × `sign`(Shift면 64px) | 74-79 |
| ← 또는 ↑ | −16px × `sign` | 79 |
| Home / End | 최소 / 최대 | 80-81 |
| 두 번 누름 | 기본값 | 85-87 |

- `axis`: 'x'면 가로 이동(`clientX`), 'y'면 세로 이동(`clientY`).
- `sign`: 오른쪽·아래로 끌 때 값이 커지면 1, 작아지면 −1.
- `dragging`(ref): 끄는 중 표시. MonitorView가 `.resizing` 클래스로 글자 선택을 막는다(`MonitorView.vue:317`, 546줄).

### 9-3. MonitorView의 손잡이 3개

| 손잡이 | 값·저장 키 | 기본 | 최소~최대 | axis·sign | 줄 |
|---|---|---|---|---|---|
| 그림 크기(그림 아래 `.grip`) | `diagramH` · `fmc-web.monitor.diagram-h` | 390 | 220~820 | y · 1 | 111-113, 384-400 |
| 왼쪽 열 경계 | `colL` · `fmc-web.monitor.col-left` | 396 | 360~600 | x · 1 | 115-122, 349-363 |
| 오른쪽 열 경계 | `colR` · `fmc-web.monitor.col-right` | 306 | 290~600 | x · −1 | 116-123, 435-449 |

- 오른쪽 경계는 `sign = -1`: 경계를 오른쪽으로 끌면 오른쪽 패널이 **좁아진다**.
- 열 배치: `grid-template-columns: {colL}px 10px minmax(0, 1fr) 10px {colR}px`(124줄). 가운데(그림·추세)가 남는 폭을 다 쓴다. 10px 칸 2개가 열 경계(`.col-split`).
- 손잡이 3개 모두 `role="separator"`, `aria-valuenow`·`aria-valuemin`·`aria-valuemax`, `tabindex="0"`이라 키보드로도 조절된다.
- 그림 접기는 다른 키(`fmc-web.monitor.diagram-folded`, 93-109줄)로 따로 기억한다.

### 9-4. 열 최소 폭과 표 가로 스크롤

- 최소 폭: 왼쪽 `COL_L_MIN = 360`, 오른쪽 `COL_R_MIN = 290`(`MonitorView.vue:118-119`). 주석 근거는 "장비 표 5칸·설비 비교 표 4칸이 줄바꿈 없이 들어가는 폭(1440×900 실측)"(117줄).
- 표 칸은 줄바꿈하지 않는다: `.eq-table td/th`(557-558줄), `.tttm td, .tttm th`(597줄)에 `white-space: nowrap`.
- 그래도 넘치면 패널이 가로로 스크롤된다: `.list, .side { min-width: 0; overflow-x: auto; }`(599줄).
- 정리: 열을 최소까지 줄여도 표 글자가 두 줄로 깨지지 않는다. 대신 좁으면 가로 스크롤이 생긴다.

### 9-5. 상단 바 반응형(`App.vue`)

- 왼쪽 위는 외부 로고 없이 `FMC 모니터링` 텍스트 제목만 둔다. 개인 프로젝트를 특정 기관·과정의 공식 결과물로 오해하지 않게 한 공개본 기준이다.
- 1500px 미만: 라인 이름(`.line-name`)·'라인 상태'(`.st-label`)를 숨긴다(`App.vue:79-82`). 라인 이름은 제목 `title`(39줄)로 마우스를 올리면 보인다.
- 1380px 미만: 상단 간격 10px, 탭 안쪽 여백 12px로 줄인다(83-86줄).
- 이유: 로고가 들어간 만큼 상단 바가 화면 밖으로 넘치지 않게.

### 9-6. 그림 높이 값이 실제 그림 크기가 되는 길

1. `diagramH` → `EquipmentDiagram`의 `maxStageHeight`(`MonitorView.vue:382`).
2. 그림 상자 최대 폭 = `maxStageHeight × 800 / 520`, 최소 폭 0(`EquipmentDiagram.vue:41-43`). 예: 390 → 최대 폭 600px.
3. 그림 칸 높이 = 폭 × 520/800(`aspect-ratio`, 565줄).
4. 그래서 **실제 높이 = min(diagramH, 가운데 열 폭 × 0.65)**. 가운데 열이 좁으면 손잡이 숫자보다 그림이 작다.
5. 폭이 바뀌면 `useWidth`(ResizeObserver) → `width` 변경 → `relayout` 다시(8-3 1번). SVG 글자 크기 `fs`도 폭에 맞춰 바뀐다(50줄, 작은 그림이면 13.5px 기준).

---

## 10) 색 규칙

- 원칙(ISA-101 "Going Gray", 화면설계서 §7): 회색 바탕·진회색 글자, **색은 비정상에만**. 장비 이상 = 적색, 재인증 = 적색 계열 테두리, 수집 지연·끊김 = 네이비(사용자 지정 `#516C8D`·`#304163`·`#28385E`).

| 규칙 | 코드 위치 |
|---|---|
| 회색 바탕·글자·선, 의미 색 변수(`--bad`·`--hold`·`--accent`) | `styles/base.css:12-34` |
| 상태 글자: 정상은 색 없음, 이상만 색 글자·테두리 | `styles/base.css:63-68` |
| 끊김·지연 네이비 변수 **[최근 변경 · 색 개정 3, 2026-11-28]** `--comm` #304163 · `--comm-strong` #28385E · `--delay` #516C8D · 연한 바탕 `--comm-bg` #C9D6E8 · `--delay-bg` #D9E5F5 | `styles/comm.css:16-25` |
| `[data-state="comm"]`·`[data-state="delayed"]` 아무 요소에나 네이비 적용(`!important`) | `styles/comm.css:30-50` |
| 점멸은 `.blink` + `data-state="comm"`에만 | `styles/comm.css:70-78` |
| SVG 안 끊김 선·덮개 | `styles/comm.css:87-89` |
| 상단 라인 상태 알약 | `App.vue:46-51`(`data-state`), 74-75줄(적색·재인증) |
| 장비 행·상태 글자 | `MonitorView.vue:226-227`, 329-338줄 |
| 그림: 이상 이름표 적색 2px, 미수신 이름표 점선, 이상 부품 적색 선 | `EquipmentDiagram.vue:616`, 618줄, 588줄 |
| 그림: 끊김 덮개·LINK 선 | `EquipmentDiagram.vue:421-430`, 461-471줄 |
| 경로 구간 칩(확인 불가는 `data-state="unknown"` 중립) | `components/HopChip.vue:21` |

- 쓰는 법: 끊김·지연인 요소에 `data-state="comm"` 또는 `"delayed"`만 달면 comm.css가 색을 입힌다. 컴포넌트는 네이비 값을 직접 쓰지 않는다.
- 정적 검사 `npm run check:colors`(`scripts/check-comm-colors.mjs`): comm.css·`data-state` 규칙 색에 무채색 0건, 색상 **205°~235°(네이비, 채도 > 0.15 — 저채도라 0.4 기준은 쓰지 않음)**, src 전체에 주황·황색·보라 0건.
- 전처리 제외·보정 점은 비정상이 아니라서 색 대신 모양(×, □)으로 구분한다(`TraceChart.vue` 머리 주석).

---

## 11) 설정·환경 변수

### 11-1. 브라우저 코드가 읽는 값(`VITE_*`, `env.d.ts:4-7`)

| 이름 | 뜻 | 값이 없을 때 | 읽는 곳 |
|---|---|---|---|
| `VITE_MOCK` | `'false'`면 실제 API, 그 밖(없음·빈 값 포함)은 목업 | 목업(true) | `config.ts:8-10` |
| `VITE_POLL_MS` | 라인 상태 조회 주기(ms). 0 이하·숫자 아님이면 기본, 15,000 넘으면 15,000 | 5,000 | `config.ts:12-14` |

- `VITE_`로 시작하는 값만 빌드 때 브라우저 코드에 들어간다(Vite 규칙). 이 폴더에는 `.env` 파일이 없다 → 명령줄에서 넘긴다.

### 11-2. Node 쪽 값(dev 서버·스크립트)

| 이름 | 뜻 | 기본 | 읽는 곳 |
|---|---|---|---|
| `FMC_API_TARGET` | 실제 모드 `/api` 프록시 대상(게이트웨이) | `http://localhost:18080` | `vite.config.ts:9` |
| `LIVE_BASE`·`MOCK_BASE` | 이미 떠 있는 dev 서버 주소(캡처 스크립트) | 5183·5184 | `scripts/capture-*.mjs`, `verify-live.mjs` |
| `CAPTURE_OUT_DIR`·`PW_CHANNEL`·`ONLY` 등 | 캡처 저장 폴더, 브라우저 채널, 일부 단계만 | 스크립트마다 | `scripts/*.mjs` |

- 저장소 `.claude/launch.json`의 두 실행 설정
  - `fmc-web-mock`: `VITE_MOCK=true`, 포트 5184.
  - `fmc-web-live`: `VITE_MOCK=false`, `FMC_API_TARGET=http://localhost:18080`, 포트 5183.
- 배포 이미지(`Dockerfile:14-17`)는 `VITE_MOCK=false`가 기본이고, 운영 nginx는 `/api/`를 처리하지 않는다(Ingress가 게이트웨이로 보냄, `nginx.conf:73-77`).

---

## 12) 실행·시험

- `package.json` 스크립트 그대로(`package.json:10-20`). 작업 폴더는 `app/services/fmc-web`.

| 명령 | 실제 내용 | 메모 |
|---|---|---|
| `npm run dev` | `vite` | 포트 5183. **`VITE_MOCK`을 안 주면 목업**으로 뜬다 |
| `npm run build` | `vue-tsc -b && vite build` | 타입 검사 후 빌드 |
| `npm run preview` | `vite preview` | 빌드 결과 미리보기 |
| `npm run typecheck` | `vue-tsc -b` | 타입만 |
| `npm test` | `vitest run` | jsdom, `VITE_MOCK=true` 고정(`vitest.config.ts`) |
| `npm run capture` | `node scripts/capture.mjs` | 목업 dev 서버(5198)를 띄워 화면별 1440×900 캡처 |
| `npm run check:colors` | `node scripts/check-comm-colors.mjs` | 끊김·지연 색 정적 검사 |
| `npm run capture:live` | `node scripts/capture-live.mjs` | 실제 모드 캡처(게이트웨이·백엔드 필요) |
| `npm run verify:live` | `node scripts/verify-live.mjs` | 이미 떠 있는 실제 모드 화면 시나리오 검증 |

- 실제 모드로 띄우기(launch.json `fmc-web-live`와 같은 값): `VITE_MOCK=false FMC_API_TARGET=http://localhost:18080 npm run dev`
- `package.json`에 없는 스크립트(직접 `node scripts/…`): `capture-diagram.mjs`(장비 그림 3상태, `dev/preview.html` 사용), `capture-mount.mjs`, `capture-final.mjs`, `check-diagram-layout.mjs`(창 폭 × 그림 높이별 이름표 겹침·크기 조절 검사).
- 단위 테스트 파일(대상 파일 옆, `grep -c "^\s*it("` 기준 개수)

| 파일 | 개수 | 보는 것 |
|---|---|---|
| `api/real/sse.test.ts` | 15 | 청크 경계·CRLF·한글 잘림·주석·녹화 SSE(fixtures) |
| `charts/model.test.ts` | 19 | 눈금·끊김·띠·trace·SQL 그래프 모델 |
| `components/EquipmentDiagram.test.ts` | 16 | 그림 상태·이름표·흐름 |
| `components/diagram/place.test.ts` | 8 | 자동 배치: 겹친 넓이·선분 길이·겹침 0·글자 비켜 가기·작은 그림 ok=false·같은 입력 같은 결과 (W1-P3-06 P 추가) |
| `composables/useResize.test.ts` | 5 | 저장값·범위 자르기·키보드·sign −1·끌기 (W1-P3-06 P 추가) |
| `views/Mounting.test.ts` | 20 | 화면 장착(그림·스키마 브라우저·시연 줄) |
| `api/sim/sim.test.ts` | 14 | 시뮬레이터 주입·해제·SQL |
| `components/HopChip.test.ts` | 10 | 구간 상태 → 색 클래스 |
| `views/Screens.test.ts` | 9 | 모니터·데이터 화면 |
| `components/ChatParts.test.ts` | 9 | 칩·SQL 접이식 |
| `api/shape.test.ts` | 8 | 정규화 |
| `api/schemaApi.test.ts`·`components/GhostInput.test.ts` | 7·7 | 스키마 API·회색 예시 키 |
| `api/real/fmcReal.test.ts` | 6 | 실제 클라이언트(가짜 fetch) |
| `components/SchemaBrowser.test.ts` | 5 | 스키마 브라우저 |
| `config.test.ts` | 1 | 기본 주기 5초·상한 15초 |

- 마지막 통과 기록은 `P4_개발/W1-P3-06_P_이름표배치_크기조절_검증.md` §3(16파일 168개)을 본다. 그 전 기록은 `W1-P3-06_N_최종화면_검증.md` §2(154/154). 이 문서 작성 때는 실행하지 않았다.
- 실화면 배치 검사: `node scripts/check-diagram-layout.mjs [BASE]` — 실제 모드 화면(기본 `http://localhost:5183`)을 창 폭 × 그림 높이별로 열어 겹침·가림 넓이·지시선 길이·목록 보기 여부·손잡이 동작을 잰다(파일 머리 주석 1-11줄).

---

## 13) 헷갈리기 쉬운 점

- **`npm run dev`만 치면 목업이다.** `VITE_MOCK`이 없으면 true(`config.ts:10`). 실제 백엔드를 보려면 `VITE_MOCK=false`를 꼭 준다.
- **상단 '가상 데이터 · 시뮬레이터' 글자는 실제 모드에서도 보인다**(`App.vue:41`). 실제 모드도 데이터 원천이 시뮬레이터(fmc-live)이기 때문. 모드 구분은 오른쪽 '목업 API / 실제 API' 글자(`App.vue:53`).
- **`SqlBlock.vue`는 SQL 창(DataView) 부품이 아니다.** 질문 창 답에 붙는 '실행한 SQL'이다(`ChatView.vue:89`). DataView는 자체 `<details>`로 실행한 SQL을 보인다(`DataView.vue:225-228`).
- **목업도 모두 `shape.ts`를 지나는 것은 아니다.** `shape.ts:7` 주석은 "같은 함수를 똑같이 지나간다"고 하지만, 목업 `path`·`runSql`·`getPreprocess`·`demoState`는 정규화 없이 바로 돌려준다(`api/index.ts:68`, 75-81줄). 실제 `path`만 `adapt.toPathStatus`를 지난다.
- **그림 높이 숫자 ≠ 실제 그림 높이.** 손잡이 글자 "그림 크기 390"은 최대 높이다. 가운데 열이 좁으면 더 작게 그려진다(9-6).
- **오른쪽 열 경계는 반대 방향.** 오른쪽으로 끌면 오른쪽 패널이 좁아진다(`sign: -1`, `MonitorView.vue:123`).
- **그래프 viewBox와 그림 viewBox가 다르다.** 추세·trace는 viewBox = 실제 px(늘지 않음), 장비 그림은 고정 800×520(늘고 줄음) + 글자 크기 보정(`EquipmentDiagram.vue:50`). 자동 배치 뒤 지시선은 다시 px viewBox 덮개에 그린다(475줄).
- **화면은 판정하지 않는다.** 이탈 점(`flagged`)·장비 상태·7항목은 서버 값이다. 목업 시뮬레이터의 판정은 화면 확인용 흉내다(`sim.ts:9-10`).
- **목업 Step 이름은 S1~S3, 실제는 STABILIZE·DEP·PURGE·PUMP.** 화면이 `STEP_ALIAS`로 맞춘다(`MonitorView.vue:69`, `DataView.vue:102`).
- **목록 보기일 때 이름표 크기를 무엇으로 재나.** 목록 보기에서는 아래 목록 버튼도 같은 `setTagEl`로 등록된다(`EquipmentDiagram.vue:521`). 그다음 배치는 목록 버튼(인라인 모양) 크기로 잴 수 있어, 그림 위 이름표 크기와 다를 수 있다. 다시 배치는 폭·높이·Step·값이 바뀔 때만 돈다(229-232줄). 확인해 볼 점으로 남긴다.
- **주석·문서와 코드 값이 다른 곳**(읽은 시점 기준)
  - `MonitorView.vue:10` 주석 "그림 높이 340px" ↔ 실제 기본값 `DIAGRAM_H = 390`(111줄).
  - `Dockerfile:16` `VITE_POLL_MS=10000` ↔ `config.ts` 기본 5초(W1-P3-06 O에서 10 → 5초로 바꿈). 이미지로 띄우면 10초 주기다.
  - `scripts/capture-mount.mjs` 머리 주석 "스냅샷 404 — 60초마다 다시 묻는 줄" ↔ `real/fmcReal.ts:7` "404 재질의는 뺐다".
  - `PathMapView.vue:5` "목업 JSON(= fmc-data 판정 결과)" ↔ 지금 목업 경로는 시뮬레이터가 만든다(`paths.json`은 구간 틀만, `sim.ts:461`).
  - `DemoBar.vue:51` "8대 정상 운전"은 대수를 글자로 고정했다(장비 수가 바뀌어도 8).

---

## 14) 스스로 확인해 볼 질문

1. `VITE_MOCK=False`(대문자 F)로 띄우면 목업인가 실제인가? 이유를 `config.ts:10`에서 찾아 보자.
2. 주입 직후 `load()`가 도는 중에 5초 타이머가 또 `load()`를 부르면 몇 번 조회되나? `stores/monitor.ts:74-90`의 `inflight`·`again`을 따라가 보자.
3. 사용자가 EQP-02 행을 누른 뒤 EQP-07이 끊기면 초점이 옮겨 가나? `stores/monitor.ts:61`과 `select()`(92-95줄), `inject()`(112줄)의 `pinned`를 비교해 보자.
4. 서버가 `event:token\r`까지만 보내고 다음 조각을 `\ndata:{"text":"가"}\n\n`으로 보내면 빈 줄이 생기나? `api/real/sse.ts:52`와 63-68줄을 읽고 `sse.test.ts`에서 같은 경우를 찾아 보자.
5. 추세에서 세정 직후 기대값이 뚝 떨어질 때 선이 이어지지 않는 이유는? `charts/model.ts:123-126`의 `cleanBreaks`를 보자.
6. 전처리 보기(`markers=false`)에서 RF 0 V 제외 값이 y축 범위에 들어가지 않는 이유는? `charts/model.ts:218`, 224줄.
7. 이름표 하나당 후보 자리는 몇 개인가? `components/diagram/place.ts:121-134`에서 직접 세어 보자(손 자리 1 + 거리 × 방향).
8. 그림 글자를 가리는 것과 배관을 가리는 것 중 무엇이 더 비싼가? 1px²·1px 기준으로 `place.ts:76-77`, 147-148줄과 `EquipmentDiagram.vue:171`(글자 무게 2)을 곱해 보자.
9. 창 폭 1280에서 지시선 최대 길이가 300px이면 목록 보기가 되나? `EquipmentDiagram.vue:223`의 `Math.max(LIST_LEADER_MIN, W * 0.3)`에 그림 폭을 넣어 보자(그림 폭은 1280이 아니라 그림 칸 폭이다).
10. 그림 크기 손잡이에 초점을 두고 Shift+↓를 3번 누르면 값이 얼마가 되나(기본 390에서)? `composables/useResize.ts:74-79`와 최대 820(`MonitorView.vue:112`).
11. 오른쪽 열 경계를 → 키로 한 번 누르면 `colR`은 커지나 작아지나? `useResize.ts:78`과 `MonitorView.vue:123`의 `sign: -1`.
12. 사생활 보호 창에서 `localStorage`가 막히면 크기 조절이 되나, 기억은 되나? `useResize.ts:14-19`, 27-31줄.
13. SQL 창에 `select * from bronze.trace; delete from ops.alert`를 넣으면 목업은 어느 줄에서 거절하나? `api/sim/sql.ts:19-27`.
14. 질문 창 회색 예시는 질문과 SQL을 어떤 순서로 섞나? `views/ChatView.vue:31-40`.
