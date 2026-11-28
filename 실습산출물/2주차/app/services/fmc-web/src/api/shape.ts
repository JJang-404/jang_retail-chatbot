/**
 * 응답 → 화면 모양 정규화(목업·실제 공통 어댑터) — W1-P3-06 E 실연동.
 * fmc-data 0.2.0 실제 응답(P4_개발/W1-P3-06_B_fmc-data_검증.md §7):
 *   - 목록은 맨 배열이 아니라 {items, …}로 감싼다(/equipment·/sensors·/tttm·/alerts·/sql/examples).
 *   - 추세 점은 점별 expected·ucl·lcl 을 갖는다(세정 후 매수 톱니). 진행 중 웨이퍼는 value null.
 *   - KPI fp_rate·detection_rate 는 셀 웨이퍼가 없으면 null.
 * 목업(sim)도 같은 봉투로 돌려주고(api/index.ts mockApi) 여기 함수를 똑같이 지나간다 → 두 경로가 한 어댑터를 쓴다.
 * 판정은 하지 않는다(ADR-203): flagged·상태는 서버 값을 그대로 옮긴다.
 */
import { toHopState, toPathFault } from './real/adapt'
import type {
  EquipmentSnapshot, LineSummary, LiveAlert, LiveEquipment, LiveState, LogLevel, LogLine, LogSource, LogsResult, RawEquipmentSummary, RawPathFault,
  SensorInfo, SnapshotSensor, SnapshotSensorState, SqlExample, Trace, Trend, TrendPoint, TttmRow, ValueAlarm, ValueAnomalyBrief,
} from './types'

/** {items:[…]} 또는 맨 배열 → 배열. 둘 다 아니면 빈 배열 */
export function items<T>(body: unknown): T[] {
  if (Array.isArray(body)) return body as T[]
  const it = (body as { items?: unknown } | null | undefined)?.items
  return Array.isArray(it) ? (it as T[]) : []
}

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

const STATE_RANK: Record<LiveState, number> = { down: 4, anomaly: 3, requal: 2, delayed: 1, normal: 0 }
const isLiveState = (x: unknown): x is LiveState => typeof x === 'string' && x in STATE_RANK

function normBrief(x: Record<string, unknown>): ValueAnomalyBrief {
  return {
    group: String(x.group ?? ''),
    label: String(x.label ?? '분류 없음'),
    svid: Number(x.svid ?? 0),
    sensor: String(x.sensor ?? ''),
    z: Number(x.z ?? NaN),
    since: typeof x.since === 'string' ? x.since : null,
  }
}

/**
 * 새 계약은 state, W1-P4 계약은 worst_state·value_alarm — 둘 다 받는다.
 * 0.3.0 states·value_anomalies·path_faults 는 있을 때만 옮긴다(없으면 undefined → 화면이 state 하나로 본다)
 */
export function normEquipment(body: unknown): LiveEquipment[] {
  type Row = Omit<Partial<LiveEquipment>, 'states' | 'value_anomalies' | 'path_faults'> & Partial<RawEquipmentSummary> &
    { states?: unknown; value_anomalies?: unknown; path_faults?: unknown }
  return items<Row>(body).map((r) => {
    const states = Array.isArray(r.states) ? r.states.filter(isLiveState) : undefined
    let state = (isLiveState(r.state) ? r.state : undefined) as LiveState | undefined
    if (!state && states?.length) state = [...states].sort((a, b) => STATE_RANK[b] - STATE_RANK[a])[0]
    if (!state && r.worst_state) {
      const h = toHopState(r.worst_state)
      state = h === 'comm' ? 'down' : h === 'delayed' ? 'delayed' : r.value_alarm ? 'anomaly' : 'normal'
    }
    return {
      equipment_id: r.equipment_id ?? '?',
      state: state ?? 'normal',
      last_rx_age_s: Math.round(r.last_rx_age_s ?? 0),
      lot_id: r.lot_id ?? '—',
      wafer_id: r.wafer_id ?? '—',
      recipe_id: r.recipe_id ?? '—',
      step_id: r.step_id ?? '—',
      chamber_id: r.chamber_id ?? '—',
      ...(states ? { states } : {}),
      ...(Array.isArray(r.value_anomalies) ? { value_anomalies: (r.value_anomalies as Record<string, unknown>[]).map(normBrief) } : {}),
      ...(Array.isArray(r.path_faults) ? { path_faults: (r.path_faults as RawPathFault[]).map((f) => toPathFault(f)) } : {}),
    }
  })
}

/**
 * fmc-data 0.2.0 실제 값 이상 7항목 = value_anomaly {classification:{label,code,…}, sensor, svid, value, expected, rule,
 * recommended_action, wafer_id, sensors:[{svid,name,value,expected,z}]} → 화면 ValueAlarm. 단위는 응답에 없어 빈 값(화면이 센서 목록으로 채움).
 */
function fromValueAnomaly(v: Record<string, unknown>): ValueAlarm {
  const cls = v.classification as { label?: string } | string | undefined
  const sensors = (v.sensors as { svid: number; name?: string; value?: number; expected?: number; z: number }[] | undefined) ?? []
  const svid = Number(v.svid ?? sensors[0]?.svid ?? 0)
  return {
    classification: typeof cls === 'string' ? cls : cls?.label ?? '분류 없음',
    svid,
    sensor_name: String(v.sensor ?? v.sensor_name ?? ''),
    unit: String(v.unit ?? ''),
    value: Number(v.value),
    expected: Number(v.expected),
    z: Number(sensors.find((s) => s.svid === svid)?.z ?? v.z ?? NaN),
    rule: String(v.rule ?? ''),
    recommended_action: String(v.recommended_action ?? ''),
    affected_wafers: (v.affected_wafers as string[] | undefined) ?? (v.wafer_id ? [String(v.wafer_id)] : []),
    ...(v.group ? { group: String(v.group) } : {}),
    ...(v.since !== undefined ? { since: typeof v.since === 'string' ? v.since : null } : {}),
    ...(sensors.length ? { sensors } : {}),
  }
}

/**
 * 값 판정(GET /equipment/{id}/judgement) → 값 이상 계통 전부.
 * 0.3.0 anomalies[] 가 있으면 그것, 없으면(이전 서버) alarm=true 일 때 단일 필드(대표 = |z| 최대 센서) 1건, 알람 없으면 빈 배열.
 */
export function normJudgement(body: unknown): ValueAlarm[] {
  const b = (body ?? {}) as Record<string, unknown>
  if (Array.isArray(b.anomalies)) return (b.anomalies as Record<string, unknown>[]).map((a) => fromValueAnomaly({ equipment_id: b.equipment_id, ...a }))
  if (!b.alarm || !b.classification) return []
  const sensors = [...((b.sensors as { svid: number; name?: string; value: number; expected: number; z: number }[] | undefined) ?? [])].sort((x, y) => Math.abs(y.z) - Math.abs(x.z))
  const top = sensors[0]
  return [fromValueAnomaly({ ...b, sensor: b.sensor ?? top?.name ?? '', svid: b.svid ?? top?.svid, value: b.value ?? top?.value, expected: b.expected ?? top?.expected, sensors })]
}

/** 값 이상 7항목은 value_anomaly(실제 0.2.0) · value_alarm 묶음 · 평평한 필드 셋 다 받는다 */
export function normAlert(x: Record<string, unknown>): LiveAlert {
  const vaRaw = x.value_anomaly as Record<string, unknown> | undefined
  const va = vaRaw ? fromValueAnomaly(vaRaw) : ((x.value_alarm ?? null) as ValueAlarm | null)
  const flat = x.classification !== undefined && x.sensor_name !== undefined
  const value_alarm: ValueAlarm | null = va ?? (flat
    ? {
        classification: String(x.classification), svid: Number(x.svid ?? 0), sensor_name: String(x.sensor_name), unit: String(x.unit ?? ''),
        value: Number(x.value), expected: Number(x.expected), z: Number(x.z ?? NaN), rule: String(x.rule ?? ''),
        recommended_action: String(x.recommended_action ?? ''), affected_wafers: (x.affected_wafers as string[]) ?? [],
      }
    : null)
  const kind = (x.kind as LiveAlert['kind']) ?? (x.hop_id ? 'path' : value_alarm ? 'value' : 'path')
  return {
    alert_id: Number(x.alert_id), at_ts: String(x.at_ts), equipment_id: String(x.equipment_id), hop_id: (x.hop_id as string) ?? null,
    kind, from_state: String(x.from_state ?? ''), to_state: String(x.to_state ?? ''), message: String(x.message ?? ''),
    owner: (x.owner as string) ?? undefined, action: (x.action as string) ?? value_alarm?.recommended_action, value_alarm,
  }
}
export const normAlerts = (body: unknown) => items<Record<string, unknown>>(body).map(normAlert)

export function normLineSummary(b: LineSummary): LineSummary {
  const k = (b.kpi ?? {}) as Partial<LineSummary['kpi']>
  return { ...b, kpi: { fp_rate: num(k.fp_rate), detection_rate: num(k.detection_rate), judged_wafers: num(k.judged_wafers) ?? 0, alarm_wafers: num(k.alarm_wafers) ?? undefined,
    injected_events: num(k.injected_events) ?? undefined, detected_events: num(k.detected_events) ?? undefined,
    // 없음(이전 서버) = undefined → 탐지 지연 타일 숨김 · null(아직 알람 없음) = '—'
    detect_delay_wafers_p50: k.detect_delay_wafers_p50 === undefined ? undefined : num(k.detect_delay_wafers_p50) } }
}

const LOG_SOURCES: LogSource[] = ['trace', 'heartbeat', 'alert']
const LOG_LEVELS: LogLevel[] = ['info', 'warn', 'alarm']

/**
 * 수집 로그(GET /api/fmc/logs, 계약 0.3.0) → 화면 모양. 모르는 종류·심각도는 trace·info 로 둔다(화면이 다시 판정하지 않는다).
 * 서버가 {items,truncated,simulated} 대신 맨 배열을 주면 truncated=false 로 본다.
 */
export function normLogs(body: unknown, limit: number): LogsResult {
  const b = (body ?? {}) as { truncated?: unknown; simulated?: unknown }
  const raw = items<Record<string, unknown>>(body)
  const lines: LogLine[] = raw.map((x) => ({
    ts: String(x.ts ?? ''),
    source: LOG_SOURCES.includes(x.source as LogSource) ? (x.source as LogSource) : 'trace',
    level: LOG_LEVELS.includes(x.level as LogLevel) ? (x.level as LogLevel) : 'info',
    equipment_id: String(x.equipment_id ?? '—'),
    hop_id: typeof x.hop_id === 'string' ? x.hop_id : null,
    wafer_id: typeof x.wafer_id === 'string' ? x.wafer_id : null,
    text: String(x.text ?? ''),
    detail: x.detail && typeof x.detail === 'object' ? (x.detail as Record<string, unknown>) : null,
  }))
  return {
    items: lines,
    truncated: typeof b.truncated === 'boolean' ? b.truncated : lines.length >= limit,
    simulated: b.simulated === true,
  }
}

export const normSensors = (body: unknown) => items<SensorInfo>(body)
export const normTttm = (body: unknown) => items<TttmRow>(body).filter((r) => num(r.mean) !== null && num(r.delta_sigma) !== null)
export const normExamples = (body: unknown) => items<SqlExample>(body)

/**
 * 추세: 점별 expected·ucl·lcl 이 없으면(목업·이전 계약) 기준선 값으로 채운다. value 는 숫자가 아니면 null(그리지 않음).
 * flagged 는 서버 값 그대로 — 화면이 다시 판정하지 않는다(값이 null 이면 그릴 점이 없으므로 false).
 */
export function normTrend(t: Trend): Trend {
  const b = t.baseline
  const points: TrendPoint[] = (t.points ?? []).map((p) => {
    const value = num(p.value)
    return {
      ...p,
      value,
      expected: num(p.expected) ?? b.mean,
      ucl: num(p.ucl) ?? b.ucl,
      lcl: num(p.lcl) ?? b.lcl,
      flagged: value !== null && p.flagged === true,
      rule: p.rule ?? null,
    }
  })
  return { ...t, points }
}

export function normTrace(t: Trace): Trace {
  return { ...t, steps: t.steps ?? [], points: (t.points ?? []).map((p) => ({ ...p, value: num(p.value) })) }
}

/**
 * LOT·웨이퍼 짧게 — 실제 ID는 'LOT-01-261127131356-W10'(LOT-장비-생성시각-웨이퍼)처럼 길다.
 * 표에는 'LOT 마지막 4자리 · W10'만, 전체는 title 로. 형식이 다르면 뒤 14자.
 */
export function shortWafer(waferId: string | null | undefined, lotId?: string | null): string {
  if (!waferId || waferId === '—') return '—'
  const m = /^(.*)-(W\d+)$/.exec(waferId)
  if (!m) return waferId.length > 14 ? `…${waferId.slice(-13)}` : waferId
  const lot = lotId && waferId.startsWith(lotId) ? lotId : m[1]!
  const tail = lot.split('-').at(-1) ?? lot
  return `${tail.length > 4 ? `…${tail.slice(-4)}` : lot} · ${m[2]}`
}

const LIVE_STATES: LiveState[] = ['normal', 'delayed', 'down', 'anomaly', 'requal']
const SENSOR_STATES: SnapshotSensorState[] = ['normal', 'anomaly', 'missing']

/**
 * 장비 스냅샷(GET /equipment/{id}/snapshot, W1-P3-06 L) → 화면 모양. 센서는 sensors 또는 items 배열.
 * 값이 숫자가 아니면 null(이름표 '—'), 모르는 상태 글자는 normal(판정은 서버 — 화면이 새로 판정하지 않음).
 */
export function normSnapshot(body: unknown): EquipmentSnapshot {
  const b = (body ?? {}) as Partial<EquipmentSnapshot> & { items?: unknown }
  const raw = Array.isArray(b.sensors) ? b.sensors : items<Partial<SnapshotSensor>>(b)
  const sensors: SnapshotSensor[] = (raw as Partial<SnapshotSensor>[]).map((x) => ({
    svid: Number(x.svid),
    sensor_name: String(x.sensor_name ?? ''),
    unit: String(x.unit ?? ''),
    value: num(x.value),
    expected: num(x.expected),
    state: SENSOR_STATES.includes(x.state as SnapshotSensorState) ? (x.state as SnapshotSensorState) : 'normal',
    last_ts: typeof x.last_ts === 'string' ? x.last_ts : null,
  }))
  return {
    equipment_id: String(b.equipment_id ?? '?'),
    state: LIVE_STATES.includes(b.state as LiveState) ? (b.state as LiveState) : 'normal',
    step_id: String(b.step_id ?? ''),
    wafer_id: String(b.wafer_id ?? '—'),
    lot_id: String(b.lot_id ?? '—'),
    as_of: String(b.as_of ?? ''),
    sensors,
    ...(b.source ? { source: b.source } : {}),
  }
}
