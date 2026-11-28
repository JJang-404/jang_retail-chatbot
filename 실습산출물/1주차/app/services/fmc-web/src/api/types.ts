/**
 * 화면이 쓰는 데이터 모양 — 판정 결과를 받기만 한다(판정은 fmc-data, ADR-203).
 * 경로는 W1-P3-01 아키텍처설계서 §5.3 엔드포인트 인벤토리 기준.
 * 스트림 이벤트(StreamEvent)는 P3_설계/api/chat.yaml에 맞췄다. W1-P3-06 §3 모양은 맨 아래.
 * 실연동(W1-P4-05): fmc-data 응답 원형은 아래 Raw* 타입(P3_설계/api/fmc-data.yaml)이고, real/adapt.ts 가 화면 모양으로 바꾼다.
 */
/** 장비 카드 상태. comm = 통신 끊김(네이비 점멸), delayed = 통신 지연 */
export type EqState = 'ok' | 'alarm' | 'requal' | 'comm' | 'delayed'
/** unknown = 확인 불가(상류 끊김·상류 지연): 원인 구간에 가려 이 구간은 판정할 수 없음(fmc-data RawHopState 'unknown'). 원인 구간이 아니라 중립 표시 */
export type HopState = 'ok' | 'delayed' | 'comm' | 'unknown'

export interface Hop {
  id: string
  kind: 'equipment' | 'link' | 'collector' | 'stage'
  label: string
  expected_s: number
  age_s: number
  last_seen: string
  state: HopState
  /** 서버 보충 글자(fmc-data Hop.note, 0.3.0: unknown = '확인 불가(상류 끊김)' 또는 '확인 불가(상류 지연)'). 없으면 null */
  note?: string | null
}

export interface PathStatus {
  equipment_id: string
  protocol: string
  hops: Hop[]
  suspect_hop: string | null
  owner: string | null
  reason: string | null
  /** 0.3.0 — ok 아닌 구간 전부(경로 순서). 서버에 없으면 hops 에서 만든다(real/adapt.ts toPathStatus) */
  faults?: PathFaultInfo[]
}

/** 0.3.0 센서 계통(fmc-data SensorGroup) — 값 이상은 계통마다 따로 판정한다 */
export type SensorGroup = 'rf' | 'gas' | 'thermal' | 'vacuum' | 'oes'

/** 0.3.0 ok 아닌 경로 구간 1개(fmc-data PathFault, 상태는 화면 이름 comm·delayed·unknown) */
export interface PathFaultInfo {
  hop_id: string
  hop_kind: string
  label: string
  state: HopState
  since: string | null
  gap_s: number | null
  expected_s: number | null
  owner: string
  /** 원인 구간(diagnosis.hop_id)이면 true */
  cause: boolean
  /** '확인 불가(상류 끊김)'·'확인 불가(상류 지연)'(원인이 지연). 없으면 null */
  note: string | null
}

/** 0.3.0 값 이상 계통 1개 요약(fmc-data ValueAnomalyBrief) — 장비 표·배너 머리 */
export interface ValueAnomalyBrief {
  group: SensorGroup | string
  label: string
  svid: number
  sensor: string
  z: number
  since: string | null
}

export interface AlertRow {
  alert_id: number
  at_ts: string
  equipment_id: string
  hop_id: string | null
  kind: 'path' | 'value' | 'requal'
  from_state: string
  to_state: string
  message: string
  action: string
  owner: string
}

/**
 * SSE 이벤트 5종 — FMC-F006-AC1 (agent·citation·token·done·error).
 * 모양은 P3_설계/api/chat.yaml components.schemas(AgentEvent·CitationEvent·TokenEvent·DoneEvent·ErrorEvent)를 따른다.
 * x_ 로 시작하는 필드는 계약에 없는 목업 전용이다(화면설계서 §4에 계약 추가 제안).
 */
export type AgentNode = 'router' | 'diag_agent' | 'nl2sql_agent' | 'faq_agent' | 'critic' | 'clarify' | 'responder'
export type StreamEvent =
  | { type: 'agent'; node: AgentNode; status: 'start' | 'end'; detail?: string }
  | { type: 'citation'; id: string; source_type: 'path_status' | 'alert' | 'query' | 'protocol' | 'guide'; title: string; snippet?: string; score?: number | null; url?: string }
  | { type: 'token'; text: string }
  | {
      type: 'done'
      route: string[]
      simulated: boolean
      conversation_id?: string
      message_id?: string
      needs_review?: boolean
      sql?: string | null
      refusal?: { kind: 'sql_rejected' | 'no_evidence'; reason: string } | null
      clarify?: { options: string[] }
      latency_ms?: { ttft: number; total: number }
      x_sql_result?: { columns: string[]; rows: (string | number)[][] }
      x_path_table?: { columns: string[]; rows: string[][] }
    }
  | { type: 'error'; code: ErrorCode; message: string; request_id: string }

/** 계약 4종 + 브라우저 쪽에서 만드는 코드(real/chatReal.ts) */
export type ErrorCode =
  | 'UPSTREAM_TIMEOUT' | 'UPSTREAM_ERROR' | 'BAD_REQUEST' | 'INTERNAL'
  | 'NETWORK_ERROR' | 'CLIENT_TIMEOUT' | 'STREAM_INCOMPLETE' | `HTTP_${number}`

export type CitationEvent = Extract<StreamEvent, { type: 'citation' }>
export type DoneEvent = Extract<StreamEvent, { type: 'done' }>
export type ErrorEvent = Extract<StreamEvent, { type: 'error' }>

/* ── fmc-data 응답 원형(P3_설계/api/fmc-data.yaml components.schemas) ───────────────────── */
export type RawHopState = 'ok' | 'delayed' | 'down' | 'unknown' | 'pending'
export interface RawDiagnosis { hop_id: string | null; state: RawHopState; message: string; owner?: string }
export interface RawEquipmentSummary { equipment_id: string; worst_state: RawHopState; diagnosis: RawDiagnosis; value_alarm?: boolean }
export interface RawEquipmentList { as_of: string; run_id?: string; items: RawEquipmentSummary[]; simulated?: boolean }
export interface RawHop {
  hop_id: string
  hop_kind: string
  label?: string
  state: RawHopState
  last_seen: string | null
  gap_s?: number | null
  expected_s: number
  owner?: string
  /** unknown 구간 설명(fmc-data 0.2.x, W1-P3-06 K §6) */
  note?: string | null
}
export interface RawPathFault {
  hop_id: string
  hop_kind: string
  label?: string
  state: RawHopState
  since?: string | null
  gap_s?: number | null
  expected_s?: number | null
  owner?: string
  cause?: boolean
  note?: string | null
}
export interface RawPathStatus { equipment_id: string; as_of: string; run_id?: string; hops: RawHop[]; diagnosis: RawDiagnosis; faults?: RawPathFault[]; simulated: boolean }
export interface RawJudgement {
  equipment_id: string
  as_of: string
  alarm: boolean
  wafer_id?: string
  chamber_id?: string
  rule?: 'sigma5_single' | 'sigma4_double' | 'ewma' | null
  sensors?: { svid: number; name?: string; value: number; expected: number; z: number }[]
  classification?: { label: string; similarity: number; is_chamber_state?: boolean }
  recommended_action?: string
  why?: string
  checks?: string[]
  auto_requalify?: boolean
  /** 0.3.0 — 지금 이상인 값 계통 전부(심한 순). 맨 앞 = 위 단일 필드와 같은 이상 */
  anomalies?: Record<string, unknown>[]
  simulated: boolean
}
export interface RawAlert { alert_id: number; equipment_id: string; hop_id: string | null; from_state: string; to_state: string; at_ts: string; message: string }
export interface RawAlertList { run_id?: string; items: RawAlert[] }

/* ── W1-P3-06 모니터링 재설계 §3 API 모양(목업·실제 공통) ─────────────────────────────────
 * 경로는 모두 /api 아래(게이트웨이 경유). fmc-data = /api/fmc/**, 시연 제어 = /api/demo/**(fmc-live, 로컬 전용).
 * 근거: P3_설계/W1-P3-06_모니터링재설계.md §3 (B 담당 fmc-data 구현과 같은 날 병렬 작성 — 필드가 다르면 real/live.ts 에서 맞춘다)
 */
export type LiveState = 'normal' | 'delayed' | 'down' | 'anomaly' | 'requal'

export interface LineSummary {
  equipment_total: number
  normal: number
  delayed: number
  down: number
  anomaly: number
  freshness_max_s: number
  alarms_today: number
  /** 0.3.0 — 라인 전체 이상 건수(값 이상 계통 + ok 아닌 경로 구간). 이전 서버면 없음 */
  faults_total?: number
  /** fp_rate·detection_rate 는 셀 웨이퍼가 없으면 null(fmc-data judge_loop: 정상 0매면 FP null, 이상(주입) 0매면 탐지율 null) */
  kpi: {
    fp_rate: number | null
    /** 건 단위(W1-P3-06 §R): 알람이 난 주입 건 / 셀 수 있는 주입 건. null = 집계 전 */
    detection_rate: number | null
    judged_wafers: number
    alarm_wafers?: number
    /** 셀 수 있는 주입 건(분모) — 이전 서버면 없음 */
    injected_events?: number
    /** 알람이 난 주입 건(분자) — 이전 서버면 없음 */
    detected_events?: number
    /** 주입부터 그 건의 첫 알람까지 웨이퍼 수 중앙값. null = 아직 없음, 이전 서버면 없음 */
    detect_delay_wafers_p50?: number | null
  }
}

export interface LiveEquipment {
  equipment_id: string
  state: LiveState
  last_rx_age_s: number
  lot_id: string
  wafer_id: string
  recipe_id: string
  step_id: string
  chamber_id: string
  /** 0.3.0 — 함께 있는 상태 전부(예: ['down','anomaly']). 이전 서버·목업이면 없음 → state 하나로 본다 */
  states?: LiveState[]
  /** 0.3.0 — 이상 값 계통 전부(심한 순). 없으면 undefined(이전 서버) */
  value_anomalies?: ValueAnomalyBrief[]
  /** 0.3.0 — ok 아닌 경로 구간 전부(경로 순서) */
  path_faults?: PathFaultInfo[]
}

export interface SensorInfo {
  svid: number
  sensor_name: string
  unit: string
  sampling_hz: number
  fdc_item: boolean
}

export interface TrendPoint {
  wafer_id: string
  lot_id: string
  ts: string
  /** 진행 중 웨이퍼는 아직 요약값이 없어 null(fmc-data 실측) — 그리지 않고 선을 끊는다 */
  value: number | null
  flagged: boolean
  rule: string | null
  /** 점별 기대값·한계(fmc-data 0.2.0). 세정 후 매수에 따라 정상 값이 톱니처럼 움직여 띠도 점마다 다르다. 없으면 baseline 값으로 채운다(adapt) */
  expected: number
  ucl: number
  lcl: number
  wafers_since_clean?: number
}
export interface Trend {
  svid: number
  sensor_name: string
  unit: string
  stat: string
  baseline: { mean: number; sigma: number; ucl: number; lcl: number; learned_from_wafers: number; slope_per_wafer?: number }
  points: TrendPoint[]
}

export type TraceStatus = 'kept' | 'excluded' | 'filled'
export interface TracePoint {
  ts: string
  value: number | null
  step_id: string
  status: TraceStatus
  reason: string | null
}
export interface Trace {
  svid: number
  unit: string
  steps: { step_id: string; start_ts: string; end_ts: string; selected?: boolean }[]
  points: TracePoint[]
}

export interface TttmRow {
  equipment_id: string
  mean: number
  delta_sigma: number
  n_wafers?: number
  /** 서버 매칭 점검 판정(세정 후 매수 보정 · 나머지 장비 대비 3σ · 10매 이상 — fmc-data W1-P3-06 O). 없으면 |Δσ| ≥ 3 */
  matching_check?: boolean
}

/** 값 이상 알람 7항목(FMC-F008-AC2). 경로 알람이면 없음 */
export interface ValueAlarm {
  classification: string
  svid: number
  sensor_name: string
  unit: string
  value: number
  expected: number
  z: number
  rule: string
  recommended_action: string
  affected_wafers: string[]
  /** 0.3.0 — 센서 계통·이 계통 이상 시작 시각 */
  group?: SensorGroup | string
  since?: string | null
  /** 판정에 쓴 센서 편차 전부(서버 sensors[]). 장비 그림에서 이 센서 이름표를 모두 적색으로 */
  sensors?: { svid: number; name?: string; value?: number; expected?: number; z?: number }[]
}
export interface LiveAlert {
  alert_id: number
  at_ts: string
  equipment_id: string
  hop_id: string | null
  kind: 'path' | 'value' | 'requal'
  from_state: string
  to_state: string
  message: string
  owner?: string
  action?: string
  value_alarm?: ValueAlarm | null
}

/* ── 수집 로그(SCR-06, fmc-data.yaml 0.3.0 `GET /api/fmc/logs` — W1-P3-06 T 2) ───────────────── */
/** 로그 줄 종류: trace = 웨이퍼 수집 · heartbeat = 구간 생존 · alert = 상태 전이 */
export type LogSource = 'trace' | 'heartbeat' | 'alert'
/** 심각도: alarm = 끊김·값 이상 전이 · warn = 지연 전이·스풀 재전송 · 그 밖 info */
export type LogLevel = 'info' | 'warn' | 'alarm'
export interface LogLine {
  ts: string
  source: LogSource
  level: LogLevel
  equipment_id: string
  hop_id?: string | null
  wafer_id?: string | null
  text: string
  /** 원본 보조 값(svid·value·spooled·from_state·to_state 등) — 화면은 접어 둔다 */
  detail?: Record<string, unknown> | null
}
/** 조회 조건(계약 query) — limit 1~300, 나머지는 없으면 전체 */
export interface LogsQuery {
  limit?: number
  equipment_id?: string
  source?: LogSource
  level?: LogLevel
  q?: string
}
export interface LogsResult {
  items: LogLine[]
  /** limit 에 걸려 더 있는가 */
  truncated: boolean
  simulated: boolean
}

export type OutlierMethod = 'sigma' | 'iqr' | 'none'
export type SummaryStat = 'mean' | 'max' | 'min' | 'slope'
export interface PreprocessConfig {
  steps: string[]
  settle_s: number
  outlier: { method: OutlierMethod; k: number }
  missing: 'interpolate' | 'drop'
  resample_hz: number
  summary: SummaryStat[]
}

export interface SqlResult {
  columns: string[]
  rows: (string | number | boolean | null)[][]
  row_count: number
  truncated: boolean
  elapsed_ms: number
  executed_sql: string
  /** 목업 전용 안내(실제 응답에는 없음) */
  x_note?: string
}
export interface SqlRejected {
  code: string
  reason: string
}
export type SqlOutcome = { ok: true; result: SqlResult } | { ok: false; status: number; error: SqlRejected }

export interface SqlExample {
  id: string
  kind: 'sql' | 'question'
  title: string
  text: string
  purpose: string
  practice_note: string
}

/**
 * 장비 스냅샷(W1-P3-06 L) — GET /api/fmc/equipment/{id}/snapshot. 장비 그림(EquipmentDiagram) 이름표에 쓰는 센서 최신값.
 * state: normal | anomaly(이상 센서) | missing(미수신 — 값은 마지막 값).
 */
export type SnapshotSensorState = 'normal' | 'anomaly' | 'missing'
export interface SnapshotSensor {
  svid: number
  sensor_name: string
  unit: string
  value: number | null
  expected: number | null
  state: SnapshotSensorState
  last_ts: string | null
}
export interface EquipmentSnapshot {
  equipment_id: string
  state: LiveState
  step_id: string
  wafer_id: string
  lot_id: string
  as_of: string
  sensors: SnapshotSensor[]
  /** 화면 표시용: snapshot = 엔드포인트 응답(목업도 같은 모양). W1-P3-06 N에서 추세 대체(fallback)는 뺐다 */
  source?: 'snapshot'
}

export type InjectKind = 'A05' | 'A06' | 'A07' | 'A08' | 'path:LINK' | 'path:PC' | 'path:COL' | 'path:delay'
export interface DemoState {
  running: boolean
  wafer_period_s: number
  /** 한 장비에 여러 종류가 함께 걸릴 수 있다(fmc-live 2026-11-28). label = 서버 표시 이름(없을 수 있음) */
  injected: { equipment_id: string; kind: InjectKind; since: string; label?: string }[]
  /** 끊김 해제 뒤 장비 PC 버퍼(스풀) 재전송 마지막 1건(fmc-live, 실제 모드만). max_delay_s = 가장 오래 묵은 레코드가 늦게 도착한 초 */
  last_flush?: { equipment_id: string; count: number; seconds: number; at: string; max_delay_s: number } | null
}
