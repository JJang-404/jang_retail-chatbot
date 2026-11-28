/**
 * 목업 시뮬레이터(VITE_MOCK=true) — W1-P3-06 §3 API 모양을 브라우저 안에서 만든다.
 *
 * - PECVD 8대(EQP-01~08), 15초마다 웨이퍼 1매, 시작할 때 과거 120매(≥ 60매) 이력. 기본은 전부 정상.
 * - 센서 11종·기준값·σ는 시제품 E(산출물/최종/FMC/시제품_E_모니터링/만든방법.md §2)와 같다(가정값).
 * - 웨이퍼 1매 = Step 3개(S1 안정화 12초 · S2 증착 36초 · S3 퍼지 12초) trace. 스파이크·결측을 일부 섞는다 → 전처리(§6)가 의미 있게.
 * - 주입(§3-2): 값 이상 A05~A08은 **주입 다음 웨이퍼부터** 서서히 적용(15초/매로 쌓임 — 알람은 3~5매째, 실제 서비스와 같은 모양),
 *   경로 장애는 **90초 전부터 조용함**(끊김 판정 75초를 바로 넘김), 지연은 40초 늦게 도착.
 * - 동시 다발(W1-P3-06 Q): 한 장비에 값 이상 여러 종류·경로 이상 여러 종류가 함께 걸린다(같은 종류 다시 주입 = 시작 시각만 새로).
 *   값 이상은 센서 계통(rf·gas·thermal·vacuum·oes)마다 따로 — fmc-data 0.3.0 Judgement.anomalies·EquipmentSummary.states 와 같은 모양.
 * - 판정은 화면 확인용 흉내다(정본 판정은 fmc-data, ADR-203): 기준선 = 처음 50매, 웨이퍼 요약값 z = (값 − 기준 평균)/σ,
 *   |z|>3 이탈 점 · 3매 연속 3σ 밖 · 5σ 이상 단발.
 * 난수는 (장비·웨이퍼·센서·샘플) 해시로 고정 → 같은 웨이퍼는 언제 그려도 같은 값.
 */
import pathsJson from '@/mock/data/paths.json'
import type {
  DemoState,
  EquipmentSnapshot,
  InjectKind,
  LineSummary,
  LiveAlert,
  LiveEquipment,
  LiveState,
  LogLevel,
  LogSource,
  LogLine,
  LogsQuery,
  LogsResult,
  PathStatus,
  PreprocessConfig,
  SensorInfo,
  Trace,
  TracePoint,
  Trend,
  TrendPoint,
  TttmRow,
  PathFaultInfo,
  RawPathFault,
  ValueAlarm,
  ValueAnomalyBrief,
} from '../types'

export const WAFER_PERIOD_S = 15
const HISTORY = 120
const BASELINE_N = 50
const EQUIPMENT = Array.from({ length: 8 }, (_, i) => `EQP-0${i + 1}`)

export interface SensorDef { svid: number; sensor_name: string; unit: string; base: number; sigma: number; hz: number }
export const SENSORS: SensorDef[] = [
  { svid: 1004, sensor_name: 'HTR_PV', unit: '℃', base: 350, sigma: 0.15, hz: 1 },
  { svid: 1010, sensor_name: 'HTR_OUT', unit: '%', base: 40, sigma: 0.3, hz: 1 },
  { svid: 1001, sensor_name: 'HF_VRMS', unit: 'V', base: 252, sigma: 0.4, hz: 2 },
  { svid: 1012, sensor_name: 'HF_LOAD', unit: '%', base: 45, sigma: 0.2, hz: 2 },
  { svid: 1013, sensor_name: 'HF_TUNE', unit: '%', base: 55, sigma: 0.2, hz: 2 },
  { svid: 1006, sensor_name: 'RF_REF_POWER', unit: 'W', base: 5, sigma: 0.3, hz: 2 },
  { svid: 1003, sensor_name: 'CHAMBER_PRESSURE', unit: 'Torr', base: 2.7, sigma: 0.01, hz: 1 },
  { svid: 1011, sensor_name: 'APC_POS', unit: '%', base: 30, sigma: 0.3, hz: 1 },
  { svid: 9701, sensor_name: 'SPOES_N367', unit: 'count', base: 80, sigma: 0.8, hz: 0.5 },
  { svid: 2001, sensor_name: 'NH3_FLOW', unit: 'sccm', base: 80, sigma: 0.3, hz: 1 },
  { svid: 2002, sensor_name: 'SIH4_FLOW', unit: 'sccm', base: 50, sigma: 0.2, hz: 1 },
]
const sensorOf = (svid: number) => SENSORS.find((s) => s.svid === svid) ?? SENSORS[0]!

/** Step: 시작 초·길이·수준(σ 단위) */
export const STEPS = [
  { step_id: 'S1', name: '안정화', start: 0, len: 12, level: -2 },
  { step_id: 'S2', name: '증착', start: 12, len: 36, level: 0 },
  { step_id: 'S3', name: '퍼지', start: 48, len: 12, level: -3 },
]
const WAFER_LEN_S = 60

export const DEFAULT_PREPROCESS: PreprocessConfig = {
  steps: ['S1', 'S2', 'S3'],
  settle_s: 3,
  outlier: { method: 'sigma', k: 4 },
  missing: 'interpolate',
  resample_hz: 1,
  summary: ['mean'],
}

/* ── 주입 종류별 영향(σ 단위) · 분류 · 권장 조치 ───────────────────── */
const RAMP_N = 10 // 1매당 6/10 = 0.6σ — 1매째는 ±3σ 안, 알람은 3~6매째
const ramp = (j: number) => Math.min(1, j / RAMP_N)
/** 주입 건을 셀 수 있게 되는 판정 웨이퍼 수(fmc-data 와 같은 10매) */
const COUNT_AFTER_N = 10
interface KindDef { svid: number; classification: string; action: string; effect(svid: number, j: number): number }
export const VALUE_KINDS: Record<'A05' | 'A06' | 'A07' | 'A08', KindDef> = {
  // 챔버 상태 패턴(Vrms +1.25, Load +0.75, Tune −0.45, 히터 출력 +1.67, APC +0.5) × 1매당 0.4
  A05: {
    svid: 1010,
    classification: '챔버 상태(Sliding·드리프트)',
    action: '자동 재인증',
    effect: (s, j) => 0.4 * j * ({ 1001: 1.25, 1012: 0.75, 1013: -0.45, 1010: 1.67, 1011: 0.5 } as Record<number, number>)[s]! || 0,
  },
  // A06~A08 은 한 번에 뛰지 않고 RAMP_N 매에 걸쳐 커진다(W1-P3-06 §R — 실제 장비처럼 서서히)
  A06: { svid: 9701, classification: 'OES 창 오염', action: '장비 정지 · 창 세정', effect: (s, j) => (s === 9701 ? -6 * ramp(j) : 0) },
  A07: { svid: 2001, classification: 'MFC 이상(NH3)', action: '장비 정지 · MFC 점검', effect: (s, j) => (s === 2001 ? 6 * ramp(j) : 0) },
  A08: { svid: 1004, classification: '온도 제어 이상', action: '장비 정지 · 히터 점검', effect: (s, j) => (s === 1004 ? 6 * ramp(j) : s === 1010 ? -3 * ramp(j) : 0) },
}
/** 센서 계통(fmc-data SensorGroup, fmc-simulator config/live.yaml) */
export const SENSOR_GROUPS: Record<'rf' | 'gas' | 'thermal' | 'vacuum' | 'oes', number[]> = {
  rf: [1001, 1012, 1013, 1006],
  gas: [2001, 2002],
  thermal: [1004, 1010],
  vacuum: [1003, 1011],
  oes: [9701],
}
export const RULE_LABEL: Record<string, string> = {
  sigma3: '±3σ 밖',
  run3_sigma3: '3매 연속 ±3σ 밖',
  sigma5_single: '5σ 이상 단발',
}

/* ── 고정 난수 ───────────────────────────────────────────── */
function hash(...xs: (number | string)[]): number {
  let h = 2166136261
  for (const x of xs) {
    const s = String(x)
    for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619)
    h = Math.imul(h ^ 0x9e3779b9, 16777619)
  }
  h ^= h >>> 15
  h = Math.imul(h, 2246822507)
  h ^= h >>> 13
  return (h >>> 0) / 4294967296
}
function gauss(...xs: (number | string)[]): number {
  const u = Math.max(hash(...xs, 'a'), 1e-9)
  const v = hash(...xs, 'b')
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v)
}
/** |값| ≤ lim 인 정규 난수(넘으면 다시 뽑음) — 목업 정상 구간에서 우연한 3σ 이탈이 나오지 않게(정상 화면 = 색 0건) */
function gaussIn(lim: number, ...xs: (number | string)[]): number {
  for (let k = 0; k < 6; k++) {
    const g = gauss(...xs, k)
    if (Math.abs(g) <= lim) return g
  }
  return 0
}

/* ── 상태 ────────────────────────────────────────────────── */
interface Wafer { idx: number; ts: number }
interface Anomaly { kind: keyof typeof VALUE_KINDS; from: number; to: number | null; since: number; alertId?: number }
interface PathFault { kind: 'path:LINK' | 'path:PC' | 'path:COL' | 'path:delay'; since: number; silentFrom: number }
interface EqSim { id: string; n: number; wafers: Wafer[]; anomalies: Anomaly[]; faults: PathFault[] }
/** 값 이상 계통 1개(목업 판정 흉내): 대표 센서 = 이탈 센서 중 |z| 최대, 원인 = 그 센서에 영향이 가장 큰 주입 */
interface GroupHit { group: keyof typeof SENSOR_GROUPS; anomaly: Anomaly; svid: number; z: number; sensors: { svid: number; value: number; expected: number; z: number }[] }
const isDownKind = (k: PathFault['kind']) => k !== 'path:delay'

/**
 * 오늘 지난 상태 전이 이력 씨앗(W1-P3-06 T 1) — **장비마다 시각·건수·종류가 다르다**.
 * 사용자 지적 "장비를 클릭하는데 이력이 왜 동일한가": 지난 목업은 씨앗이 EQP-06 2건뿐이라
 * 장비 선택 상자에 '전체·EQP-06'만 나왔다. 8대 모두에 서로 다른 이력을 둔다(EQP-07은 일부러 비움 — '기록 없음' 표시 확인용).
 * ago_min = 지금부터 몇 분 전 시작 · dur_s = 몇 초 뒤 회복. 시각이 지금 기준이라 언제 열어도 '오늘'이고, 씨앗이 고정이라 같은 데이터가 나온다.
 */
interface SeedEpisode {
  ago_min: number
  dur_s: number
  kind: 'comm' | 'delayed' | 'value' | 'requal'
  hop?: 'LINK' | 'PC' | 'COL'
  what: string
  owner: string
  action: string
}
export const HISTORY_SEED: Record<string, SeedEpisode[]> = {
  'EQP-01': [
    { ago_min: 268, dur_s: 150, kind: 'delayed', hop: 'LINK', what: '스위치 포트 혼잡', owner: '네트워크 담당', action: '스위치 포트 확인' },
  ],
  'EQP-02': [
    { ago_min: 331, dur_s: 95, kind: 'delayed', hop: 'LINK', what: '스위치 포트 혼잡', owner: '네트워크 담당', action: '스위치 포트 확인' },
    { ago_min: 274, dur_s: 420, kind: 'comm', hop: 'PC', what: '장비 PC 재부팅', owner: '설비 담당', action: '장비 PC 상태 확인' },
    { ago_min: 188, dur_s: 300, kind: 'value', what: 'MFC 이상(NH3)', owner: '설비 엔지니어', action: '장비 정지 · MFC 점검' },
    { ago_min: 177, dur_s: 240, kind: 'requal', what: '자동 재인증(더미 2매)', owner: '설비 엔지니어', action: '승인 대기' },
    { ago_min: 62, dur_s: 85, kind: 'delayed', hop: 'LINK', what: '스위치 포트 혼잡', owner: '네트워크 담당', action: '스위치 포트 확인' },
  ],
  'EQP-03': [
    { ago_min: 352, dur_s: 210, kind: 'comm', hop: 'LINK', what: '광 모듈 교체', owner: '네트워크 담당', action: 'LINK 구간 확인' },
    { ago_min: 143, dur_s: 660, kind: 'value', what: 'OES 창 오염', owner: '설비 엔지니어', action: '장비 정지 · 창 세정' },
    { ago_min: 46, dur_s: 120, kind: 'delayed', hop: 'COL', what: '수집기 적재 지연', owner: '수집 담당', action: '수집기 상태 확인' },
  ],
  'EQP-04': [
    { ago_min: 205, dur_s: 540, kind: 'value', what: '온도 제어 이상', owner: '설비 엔지니어', action: '장비 정지 · 히터 점검' },
    { ago_min: 94, dur_s: 165, kind: 'comm', hop: 'LINK', what: '케이블 접촉 불량', owner: '네트워크 담당', action: 'LINK 구간 확인' },
  ],
  'EQP-05': [
    { ago_min: 298, dur_s: 75, kind: 'delayed', hop: 'PC', what: '장비 PC 부하', owner: '설비 담당', action: '장비 PC 상태 확인' },
    { ago_min: 231, dur_s: 915, kind: 'value', what: '챔버 상태(Sliding·드리프트)', owner: '설비 엔지니어', action: '자동 재인증' },
    { ago_min: 215, dur_s: 300, kind: 'requal', what: '자동 재인증(더미 2매)', owner: '설비 엔지니어', action: '승인 대기' },
    { ago_min: 28, dur_s: 110, kind: 'delayed', hop: 'LINK', what: '스위치 포트 혼잡', owner: '네트워크 담당', action: '스위치 포트 확인' },
  ],
  'EQP-06': [
    { ago_min: 384, dur_s: 95, kind: 'delayed', hop: 'LINK', what: '스위치 포트 혼잡', owner: '네트워크 담당', action: '스위치 포트 확인' },
    { ago_min: 119, dur_s: 255, kind: 'comm', hop: 'COL', what: '수집기 재기동', owner: '수집 담당', action: '수집기 상태 확인' },
  ],
  // EQP-07: 오늘 이력 없음 — 장비 선택 상자에는 나오고, 고르면 '기록 없음'
  'EQP-08': [
    { ago_min: 317, dur_s: 480, kind: 'value', what: 'MFC 이상(NH3)', owner: '설비 엔지니어', action: '장비 정지 · MFC 점검' },
    { ago_min: 161, dur_s: 135, kind: 'comm', hop: 'PC', what: '장비 PC 재부팅', owner: '설비 담당', action: '장비 PC 상태 확인' },
    { ago_min: 73, dur_s: 190, kind: 'delayed', hop: 'COL', what: '수집기 적재 지연', owner: '수집 담당', action: '수집기 상태 확인' },
  ],
}

/** 로그 화면(SCR-06) 생성 범위 — 장비마다 최근 trace 25매 · heartbeat 15회(60초 간격) */
const LOG_TRACE_N = 25
const LOG_HB_N = 15
const LOG_HB_PERIOD_S = 60
/** 같은 시각일 때 줄 차례 */
const SOURCE_RANK: Record<LogSource, number> = { alert: 0, heartbeat: 1, trace: 2 }

/** 목업 추세 점은 늘 값이 있다(실제는 진행 중 웨이퍼 null — 화면 어댑터 shape.ts 가 처리) */
export type SimTrendPoint = TrendPoint & { value: number }
export type SimTrend = Omit<Trend, 'points'> & { points: SimTrendPoint[] }

const fmtTs = (ms: number) => new Date(ms).toISOString()
/** 깊은 복사 — Vue 반응형 Proxy도 되도록 JSON으로(structuredClone은 Proxy를 못 복사) */
const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x)) as T
const pad2 = (n: number) => String(n).padStart(2, '0')

export class MockFmc {
  private eqs: EqSim[]
  private alerts: LiveAlert[] = []
  private alertSeq = 1000
  private cfg: PreprocessConfig = clone(DEFAULT_PREPROCESS)
  private cache = new Map<string, number>()

  constructor(private readonly now: () => number = Date.now) {
    const t = this.now()
    this.eqs = EQUIPMENT.map((id, i) => {
      const phase = i * 1900
      const last = t - phase - 2000
      const wafers = Array.from({ length: HISTORY }, (_, k) => ({ idx: k, ts: last - (HISTORY - 1 - k) * WAFER_PERIOD_S * 1000 }))
      return { id, n: i + 1, wafers, anomalies: [], faults: [] }
    })
    this.seedHistory(t)
  }

  /**
   * 지난 상태 전이 이력(HISTORY_SEED) — 장비마다 다른 시각·건수·종류. 1건 = 시작 전이 + 회복 전이 2행.
   * 시각 순으로 넣어 alert_id 가 시간 순이 되게 한다(이력 화면 상세 '같은 구간 흐름'이 자연스럽게).
   */
  private seedHistory(t: number) {
    const rows: ({ at: number } & Omit<LiveAlert, 'alert_id' | 'at_ts'>)[] = []
    for (const [eqId, episodes] of Object.entries(HISTORY_SEED)) {
      const n = Number(eqId.slice(-2))
      for (const ep of episodes) {
        const start = t - ep.ago_min * 60_000
        const hop = ep.hop === 'PC' ? eqId : ep.hop === 'COL' ? 'COL-01' : ep.hop ? `LINK-${pad2(n)}` : null
        if (ep.kind === 'comm' || ep.kind === 'delayed') {
          const down = ep.kind === 'comm'
          const gap = down ? 90 : 38
          rows.push({
            at: start, equipment_id: eqId, hop_id: hop, kind: 'path', from_state: 'ok', to_state: down ? 'down' : 'delayed',
            message: `${hop} ${gap}초 조용함(기대 15초 × ${(gap / 15).toFixed(1)}) → ${down ? '끊김' : '지연'} · ${ep.what}`,
            owner: ep.owner, action: ep.action,
          })
          rows.push({
            at: start + ep.dur_s * 1000, equipment_id: eqId, hop_id: hop, kind: 'path', from_state: down ? 'down' : 'delayed', to_state: 'ok',
            message: `${hop} 수신 회복(멈춘 시간 ${ep.dur_s}초)`, owner: ep.owner, action: '—',
          })
        } else if (ep.kind === 'value') {
          rows.push({
            at: start, equipment_id: eqId, hop_id: null, kind: 'value', from_state: 'normal', to_state: 'anomaly',
            message: `${ep.what} 의심 · 판정 규칙 3매 연속 ±3σ 밖`, owner: ep.owner, action: ep.action,
          })
          rows.push({
            at: start + ep.dur_s * 1000, equipment_id: eqId, hop_id: null, kind: 'value', from_state: 'anomaly', to_state: 'normal',
            message: `${ep.what} 해소 · 2매 연속 띠 안으로 복귀`, owner: ep.owner, action: '—',
          })
        } else {
          rows.push({
            at: start, equipment_id: eqId, hop_id: null, kind: 'requal', from_state: 'anomaly', to_state: 'requal',
            message: `${ep.what} 시작 · 더미 투입·시즈닝`, owner: ep.owner, action: ep.action,
          })
          rows.push({
            at: start + ep.dur_s * 1000, equipment_id: eqId, hop_id: null, kind: 'requal', from_state: 'requal', to_state: 'normal',
            message: `${ep.what} 통과 · 재개는 사람 승인`, owner: ep.owner, action: '—',
          })
        }
      }
    }
    for (const r of rows.sort((a, b) => a.at - b.at)) this.pushAlert(r)
  }

  /** 끊김 주입(LINK·PC·COL)이 하나라도 있으면 데이터가 멈춘다 */
  private isDown(e: EqSim) {
    return e.faults.some((f) => isDownKind(f.kind))
  }
  /** 지연만 있으면 40초 늦게 보인다(끊김이 함께면 멈춤이 이김) */
  private lagOf(e: EqSim) {
    return !this.isDown(e) && e.faults.some((f) => f.kind === 'path:delay') ? 40_000 : 0
  }

  /* 시간 진행: 15초마다 1매. 끊김이면 멈추고, 지연이면 40초 늦게 보인다 */
  private advance() {
    const t = this.now()
    for (const e of this.eqs) {
      const lag = this.lagOf(e)
      if (this.isDown(e)) continue
      let last = e.wafers[e.wafers.length - 1]!
      while (last.ts + WAFER_PERIOD_S * 1000 + lag <= t) {
        last = { idx: last.idx + 1, ts: last.ts + WAFER_PERIOD_S * 1000 }
        e.wafers.push(last)
      }
    }
  }
  private eq(id: string): EqSim {
    const e = this.eqs.find((x) => x.id === id)
    if (!e) throw new Error(`장비 없음: ${id}`)
    return e
  }
  private visible(e: EqSim): Wafer[] {
    const t = this.now()
    const lag = this.lagOf(e)
    return e.wafers.filter((w) => w.ts + lag <= t)
  }
  waferLabel(e: { n: number }, idx: number) {
    const lot = 120 + e.n * 7 + Math.floor(idx / 25)
    return { lot_id: `LOT-${lot}`, wafer_id: `LOT-${lot}-W${pad2((idx % 25) + 1)}` }
  }

  /** 웨이퍼 ID → 이력 번호(없으면 마지막 웨이퍼) */
  waferIndex(eqId: string, waferId: string): number {
    const e = this.eq(eqId)
    return (e.wafers.find((x) => this.waferLabel(e, x.idx).wafer_id === waferId) ?? e.wafers.at(-1)!).idx
  }

  /* ── trace(원본) → 전처리 → 요약값 ─────────────────────────── */
  private offsetSigma(e: EqSim, svid: number, idx: number): number {
    let off = (hash(e.id, svid, 'eq') * 2 - 1) * 0.7
    if (e.id === 'EQP-05' && svid === 1010) off += 3 // 설비 비교(TTTM) 시연: EQP-05 히터 출력 높음(시제품 E와 같음)
    off += gaussIn(2.2, e.id, svid, idx, 'w') * 0.8
    for (const a of e.anomalies) {
      if (idx >= a.from && (a.to === null || idx < a.to)) off += VALUE_KINDS[a.kind].effect(svid, idx - a.from + 1)
    }
    return off
  }

  /** 원본 샘플: 센서 고유 주기, 스파이크 1.5%, 결측 2% */
  rawSamples(eqId: string, svid: number, idx: number) {
    const e = this.eq(eqId)
    const s = sensorOf(svid)
    const off = this.offsetSigma(e, svid, idx)
    const n = Math.round(WAFER_LEN_S * s.hz)
    const out: { t: number; v: number | null; step: string }[] = []
    for (let k = 0; k < n; k++) {
      const t = k / s.hz
      const st = STEPS.find((x) => t >= x.start && t < x.start + x.len) ?? STEPS[STEPS.length - 1]!
      const since = t - st.start
      if (hash(e.id, svid, idx, k, 'miss') < 0.02) {
        out.push({ t, v: null, step: st.step_id })
        continue
      }
      let z = st.level + off + gauss(e.id, svid, idx, k, 'n') * 0.5
      z += 5 * Math.exp(-since / 0.8) // Step 시작 직후 출렁임(안정화 구간)
      if (hash(e.id, svid, idx, k, 'spk') < 0.015) z += (hash(e.id, svid, idx, k, 'sd') < 0.5 ? -1 : 1) * (6 + 4 * hash(e.id, svid, idx, k, 'sa'))
      out.push({ t, v: s.base + z * s.sigma, step: st.step_id })
    }
    return out
  }

  /** 전처리(§6): Step·안정화 → 이상치 → 결측 → 리샘플. raw=true면 원본 샘플에 상태·사유만 단다 */
  process(eqId: string, svid: number, idx: number, cfg: PreprocessConfig = this.cfg, raw = false) {
    const samples = this.rawSamples(eqId, svid, idx)
    const pts = samples.map((p) => ({ ...p, status: 'kept' as TracePoint['status'], reason: null as string | null }))
    for (const p of pts) {
      const st = STEPS.find((x) => x.step_id === p.step)!
      if (!cfg.steps.includes(p.step)) Object.assign(p, { status: 'excluded', reason: `Step ${p.step} 미선택` })
      else if (p.t - st.start < cfg.settle_s) Object.assign(p, { status: 'excluded', reason: `안정화 구간(Step 시작 뒤 ${cfg.settle_s}초)` })
    }
    if (cfg.outlier.method !== 'none') {
      for (const st of STEPS) {
        const vals = pts.filter((p) => p.step === st.step_id && p.status === 'kept' && p.v !== null).map((p) => p.v as number)
        if (vals.length < 3) continue
        let lo: number, hi: number, why: string
        if (cfg.outlier.method === 'sigma') {
          // σ는 중앙값·MAD(×1.4826)로 잰다 — 스파이크가 σ를 부풀려 자기 자신을 숨기지 않게(샘플 수가 적은 저속 센서)
          const sorted = [...vals].sort((a, b) => a - b)
          const med = sorted[Math.floor(sorted.length / 2)]!
          const mad = [...vals.map((v) => Math.abs(v - med))].sort((a, b) => a - b)[Math.floor(vals.length / 2)]! * 1.4826 || 1e-9
          ;[lo, hi, why] = [med - cfg.outlier.k * mad, med + cfg.outlier.k * mad, `이상치(±${cfg.outlier.k}σ 밖)`]
        } else {
          const sorted = [...vals].sort((a, b) => a - b)
          const q = (f: number) => sorted[Math.floor(f * (sorted.length - 1))]!
          const iqr = q(0.75) - q(0.25)
          ;[lo, hi, why] = [q(0.25) - cfg.outlier.k * iqr, q(0.75) + cfg.outlier.k * iqr, `이상치(IQR×${cfg.outlier.k} 밖)`]
        }
        for (const p of pts) if (p.step === st.step_id && p.status === 'kept' && p.v !== null && (p.v < lo || p.v > hi)) Object.assign(p, { status: 'excluded', reason: why })
      }
    }
    // 결측: 보간(앞뒤 남은 값 선형) 또는 제외
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i]!
      if (p.v !== null || p.status === 'excluded') continue
      if (cfg.missing === 'drop') {
        Object.assign(p, { status: 'excluded', reason: '결측(제외)' })
        continue
      }
      const prev = [...pts.slice(0, i)].reverse().find((x) => x.v !== null && x.status === 'kept')
      const next = pts.slice(i + 1).find((x) => x.v !== null && x.status === 'kept')
      const v = prev && next ? prev.v! + ((next.v! - prev.v!) * (p.t - prev.t)) / (next.t - prev.t) : (prev?.v ?? next?.v ?? null)
      Object.assign(p, v === null ? { status: 'excluded', reason: '결측(앞뒤 값 없음)' } : { v, status: 'filled', reason: '결측(앞뒤 값 선형 보간)' })
    }
    if (raw) return pts
    // 리샘플: 1/hz 칸 평균. 칸 안이 모두 보간 값이면 'filled'
    const dt = 1 / cfg.resample_hz
    const bins = new Map<number, typeof pts>()
    for (const p of pts) {
      if (p.status === 'excluded' || p.v === null) continue
      const b = Math.floor(p.t / dt + 1e-9)
      bins.set(b, [...(bins.get(b) ?? []), p])
    }
    return [...bins.entries()].sort((a, b) => a[0] - b[0]).map(([b, ps]) => ({
      t: b * dt,
      v: ps.reduce((a, x) => a + (x.v as number), 0) / ps.length,
      step: ps[0]!.step,
      status: (ps.every((x) => x.status === 'filled') ? 'filled' : 'kept') as TracePoint['status'],
      reason: ps.every((x) => x.status === 'filled') ? '결측(보간 값만으로 만든 칸)' : null,
    }))
  }

  /** 웨이퍼 요약값(전처리 설정의 첫 통계). mode=raw는 원본 전체(결측 빼고)로 같은 통계 */
  summary(eqId: string, svid: number, idx: number, mode: 'pre' | 'raw' = 'pre'): number {
    const stat = this.cfg.summary[0] ?? 'mean'
    const key = `${eqId}|${svid}|${idx}|${mode}|${stat}|${JSON.stringify(this.cfg)}`
    const hit = this.cache.get(key)
    if (hit !== undefined) return hit
    const pts =
      mode === 'raw'
        ? this.rawSamples(eqId, svid, idx).filter((p) => p.v !== null).map((p) => ({ t: p.t, v: p.v as number }))
        : this.process(eqId, svid, idx).map((p) => ({ t: p.t, v: p.v as number }))
    const vs = pts.map((p) => p.v)
    let r: number
    if (!vs.length) r = NaN
    else if (stat === 'max') r = Math.max(...vs)
    else if (stat === 'min') r = Math.min(...vs)
    else if (stat === 'slope') {
      const mt = pts.reduce((a, p) => a + p.t, 0) / pts.length
      const mv = vs.reduce((a, b) => a + b, 0) / vs.length
      const num = pts.reduce((a, p) => a + (p.t - mt) * (p.v - mv), 0)
      const den = pts.reduce((a, p) => a + (p.t - mt) ** 2, 0)
      r = den ? num / den : 0
    } else r = vs.reduce((a, b) => a + b, 0) / vs.length
    this.cache.set(key, r)
    return r
  }

  /* ── §3 API ─────────────────────────────────────────────── */
  sensors(): SensorInfo[] {
    return SENSORS.map((s) => ({ svid: s.svid, sensor_name: s.sensor_name, unit: s.unit, sampling_hz: s.hz, fdc_item: true }))
  }

  trend(eqId: string, svid: number, wafers = 50, mode: 'pre' | 'raw' = 'pre'): SimTrend {
    this.advance()
    const e = this.eq(eqId)
    const s = sensorOf(svid)
    const vis = this.visible(e)
    const base = vis.slice(0, BASELINE_N).map((w) => this.summary(eqId, svid, w.idx, mode))
    const mean = base.reduce((a, b) => a + b, 0) / base.length
    // σ 하한(최소 σ) = 센서 공칭 σ × 0.8 — 학습 구간이 우연히 조용하면 한계가 좁아져 오경보가 나는 것을 막는다(FDC Limit 설정의 최소 σ와 같은 뜻, 목업 값)
    const learned = Math.sqrt(base.reduce((a, b) => a + (b - mean) ** 2, 0) / (base.length - 1))
    const sigma = mode === 'raw' || this.cfg.summary[0] !== 'mean' ? learned || s.sigma : Math.max(learned, s.sigma * 0.8)
    const shown = vis.slice(-wafers)
    const zs = shown.map((w) => (this.summary(eqId, svid, w.idx, mode) - mean) / sigma)
    const points: SimTrendPoint[] = shown.map((w, i) => {
      const z = zs[i]!
      const out = Math.abs(z) > 3
      const run = i >= 2 && [zs[i - 2]!, zs[i - 1]!, z].every((x) => Math.abs(x) > 3 && Math.sign(x) === Math.sign(z))
      const rule = Math.abs(z) >= 5 ? 'sigma5_single' : run ? 'run3_sigma3' : out ? 'sigma3' : null
      // 점별 기대값·한계: 목업 기준선은 평평하므로 모든 점이 같다(실제 fmc-data는 세정 후 매수 톱니)
      return { ...this.waferLabel(e, w.idx), ts: fmtTs(w.ts), value: mean + z * sigma, expected: mean, ucl: mean + 3 * sigma, lcl: mean - 3 * sigma, flagged: out, rule }
    })
    const stat = this.cfg.summary[0] ?? 'mean'
    return { svid, sensor_name: s.sensor_name, unit: s.unit, stat, baseline: { mean, sigma, ucl: mean + 3 * sigma, lcl: mean - 3 * sigma, learned_from_wafers: base.length }, points }
  }

  trace(eqId: string, waferId: string, svid: number, mode: 'pre' | 'raw' = 'pre'): Trace {
    this.advance()
    const e = this.eq(eqId)
    const w = e.wafers.find((x) => this.waferLabel(e, x.idx).wafer_id === waferId) ?? this.visible(e).at(-1)!
    const pts = this.process(eqId, svid, w.idx, this.cfg, mode === 'raw')
    return {
      svid,
      unit: sensorOf(svid).unit,
      steps: STEPS.map((st) => ({ step_id: st.step_id, start_ts: fmtTs(w.ts + st.start * 1000), end_ts: fmtTs(w.ts + (st.start + st.len) * 1000) })),
      points: pts.map((p) => ({ ts: fmtTs(w.ts + p.t * 1000), value: p.v, step_id: p.step, status: p.status, reason: p.reason })),
    }
  }

  tttm(svid: number): TttmRow[] {
    this.advance()
    const means = this.eqs.map((e) => {
      const ws = this.visible(e).slice(-20)
      return ws.reduce((a, w) => a + this.summary(e.id, svid, w.idx), 0) / ws.length
    })
    const line = means.reduce((a, b) => a + b, 0) / means.length
    const sig = this.eqs.map((e) => this.trend(e.id, svid, 1).baseline.sigma).reduce((a, b) => a + b, 0) / this.eqs.length
    return this.eqs.map((e, i) => {
      const d = (means[i]! - line) / sig
      return { equipment_id: e.id, mean: means[i]!, delta_sigma: d, matching_check: Math.abs(d) >= 3 }
    })
  }

  private ageOf(e: EqSim): number {
    const t = this.now()
    const down = e.faults.filter((f) => isDownKind(f.kind))
    if (down.length) return Math.round((t - Math.min(...down.map((f) => f.silentFrom))) / 1000)
    const hb = Math.floor((t / 1000 + e.n) % 3) // heartbeat 3초 주기
    return this.lagOf(e) ? 40 + hb : hb
  }

  /**
   * 값 이상 계통(심한 순 = |z| 큰 것부터). 진행 중 주입이 영향을 주는 센서만 보고(정상 화면 = 색 0건),
   * 최근 5매 안에 이탈 점이 있는 센서가 있으면 그 계통이 이상. 끊긴 장비는 마지막 수신 웨이퍼까지로 본다.
   */
  private groupHits(e: EqSim): GroupHit[] {
    const active = e.anomalies.filter((a) => a.to === null)
    if (!active.length) return []
    const hits: GroupHit[] = []
    for (const [group, svids] of Object.entries(SENSOR_GROUPS) as [keyof typeof SENSOR_GROUPS, number[]][]) {
      const flagged: GroupHit['sensors'] = []
      for (const svid of svids) {
        if (!active.some((a) => VALUE_KINDS[a.kind].effect(svid, 5) !== 0)) continue
        const tr = this.trend(e.id, svid, 5)
        const last = [...tr.points].reverse().find((p) => p.flagged)
        if (last) flagged.push({ svid, value: last.value, expected: tr.baseline.mean, z: (last.value - tr.baseline.mean) / tr.baseline.sigma })
      }
      if (!flagged.length) continue
      flagged.sort((a, b) => Math.abs(b.z) - Math.abs(a.z))
      const top = flagged[0]!
      const anomaly = [...active].sort((a, b) => Math.abs(VALUE_KINDS[b.kind].effect(top.svid, 5)) - Math.abs(VALUE_KINDS[a.kind].effect(top.svid, 5)))[0]!
      hits.push({ group, anomaly, svid: top.svid, z: top.z, sensors: flagged })
    }
    return hits.sort((a, b) => Math.abs(b.z) - Math.abs(a.z))
  }

  /** 함께 있는 상태 전부(fmc-data 0.3.0 states) — 끊김·지연 + 값 이상 */
  private statesOf(e: EqSim, hits = this.groupHits(e)): LiveState[] {
    const out: LiveState[] = []
    if (this.isDown(e)) out.push('down')
    else if (e.faults.length) out.push('delayed')
    if (hits.length) out.push('anomaly')
    return out.length ? out : ['normal']
  }
  private stateOf(states: LiveState[]): LiveState {
    const rank: Record<LiveState, number> = { down: 4, anomaly: 3, requal: 2, delayed: 1, normal: 0 }
    return [...states].sort((a, b) => rank[b] - rank[a])[0]!
  }

  /** 목록 응답은 fmc-data 원형(구간 상태 down·delayed·unknown)으로 — 화면 어댑터 normEquipment 가 바꾼다 */
  equipment(): (Omit<LiveEquipment, 'value_anomalies' | 'path_faults'> & { value_anomalies: ValueAnomalyBrief[]; path_faults: RawPathFault[] })[] {
    this.advance()
    return this.eqs.map((e) => {
      const last = this.visible(e).at(-1)!
      const lbl = this.waferLabel(e, last.idx)
      const t = (this.now() - last.ts) / 1000
      const step = STEPS.find((s) => t >= s.start && t < s.start + s.len)?.step_id ?? 'S1'
      const hits = this.groupHits(e)
      const states = this.statesOf(e, hits)
      const faults = e.faults.length ? this.path(e.id).faults ?? [] : []
      return {
        equipment_id: e.id,
        state: this.stateOf(states),
        states,
        last_rx_age_s: this.ageOf(e),
        lot_id: lbl.lot_id,
        wafer_id: lbl.wafer_id,
        recipe_id: 'RCP-SIN-A',
        step_id: step,
        chamber_id: e.n % 3 === 1 && e.n > 3 ? 'CH-B' : 'CH-A',
        value_anomalies: hits.map((h) => ({
          group: h.group, label: VALUE_KINDS[h.anomaly.kind].classification, svid: h.svid, sensor: sensorOf(h.svid).sensor_name, z: h.z, since: fmtTs(h.anomaly.since),
        })),
        path_faults: faults.map((f): RawPathFault => ({ ...f, state: f.state === 'comm' ? 'down' : f.state })),
      }
    })
  }

  /**
   * 장비 스냅샷(W1-P3-06 L, 실제 GET /equipment/{id}/snapshot 과 같은 모양) — 장비 그림 이름표용 센서 최신값.
   * 값 = 마지막 보이는 웨이퍼의 원본 샘플 중 지금 시각(웨이퍼 시작 뒤 초)에 가장 가까운 값(결측이면 앞 값).
   * 기대값 = 그 Step 수준(σ 단위)의 공칭값. 이상 = 진행 중 주입 센서(영향 σ ≠ 0)의 추세 마지막 점이 이탈. 끊김이면 마지막 값 + missing.
   */
  snapshot(eqId: string): EquipmentSnapshot {
    this.advance()
    const e = this.eq(eqId)
    const row = this.equipment().find((x) => x.equipment_id === eqId)!
    const last = this.visible(e).at(-1)!
    const down = row.state === 'down'
    const t = down ? WAFER_LEN_S - 1 : Math.min(WAFER_LEN_S - 1, Math.max(0, (this.now() - last.ts) / 1000))
    const st = STEPS.find((x) => t >= x.start && t < x.start + x.len) ?? STEPS[STEPS.length - 1]!
    // 이상 센서 = 이상 계통의 이탈 센서 전부(끊긴 장비도 끊기기 전 시작된 이상은 마지막 값으로 적색 — W1-P3-06 Q)
    const bad = new Set(this.groupHits(e).flatMap((h) => h.sensors.map((x) => x.svid)))
    const sensors = SENSORS.map((s) => {
      const smp = this.rawSamples(eqId, s.svid, last.idx).filter((p) => p.v !== null && p.t <= t)
      const p = smp.at(-1)
      return {
        svid: s.svid,
        sensor_name: s.sensor_name,
        unit: s.unit,
        value: p ? (p.v as number) : null,
        expected: s.base + st.level * s.sigma,
        state: (bad.has(s.svid) ? 'anomaly' : down ? 'missing' : 'normal') as 'normal' | 'anomaly' | 'missing',
        last_ts: p ? fmtTs(last.ts + p.t * 1000) : null,
      }
    })
    return { equipment_id: eqId, state: row.state, step_id: row.step_id, wafer_id: row.wafer_id, lot_id: row.lot_id, as_of: fmtTs(this.now()), sensors }
  }

  lineSummary(): LineSummary {
    const eqs = this.equipment()
    const count = (s: LiveState) => eqs.filter((e) => e.state === s).length
    const today = new Date(this.now()).toDateString()
    return {
      equipment_total: eqs.length,
      normal: count('normal'),
      delayed: count('delayed'),
      down: count('down'),
      anomaly: count('anomaly'),
      freshness_max_s: Math.max(...eqs.map((e) => e.last_rx_age_s)),
      alarms_today: this.alerts.filter((a) => new Date(a.at_ts).toDateString() === today && a.to_state !== 'ok' && a.to_state !== 'normal').length,
      // FP 는 목업 고정값(시제품 E 시뮬레이션 결과 수준). 탐지는 주입 건 단위로 계산 — fmc-data 와 같은 규칙
      kpi: { fp_rate: 0.004, judged_wafers: this.eqs.reduce((a, e) => a + this.visible(e).length, 0), ...this.eventKpi() },
    }
  }

  /**
   * 탐지율(건) — 값 이상 주입 건마다 첫 알람 웨이퍼를 찾는다. 알람이 났거나, 해제됐거나, 판정 10매가 쌓인 건만 센다
   * (방금 주입한 건은 아직 놓친 것으로 세지 않는다). 지연 = 주입 시작부터 첫 알람까지 웨이퍼 수의 중앙값.
   */
  private eventKpi() {
    let injected = 0
    const delays: number[] = []
    for (const e of this.eqs) {
      if (!e.anomalies.length) continue
      const vis = this.visible(e)
      for (const a of e.anomalies) {
        const k = vis.findIndex((w) => w.idx >= a.from)
        if (k < 0) continue
        const pts = this.trend(e.id, VALUE_KINDS[a.kind].svid, vis.length).points
        const hit = pts.findIndex((p, i) => i >= k && p.flagged)
        if (hit >= 0) delays.push(hit - k)
        if (hit >= 0 || a.to !== null || vis.length - k >= COUNT_AFTER_N) injected++
      }
    }
    delays.sort((x, y) => x - y)
    const mid = delays.length >> 1
    const p50 = delays.length ? (delays.length % 2 ? delays[mid]! : (delays[mid - 1]! + delays[mid]!) / 2) : null
    return { detection_rate: injected ? delays.length / injected : null, injected_events: injected, detected_events: delays.length, detect_delay_wafers_p50: p50 }
  }

  /** 경로 주입 종류 → 그 주입이 멈추게 하는 구간 */
  private hopOf(e: EqSim, kind: PathFault['kind']) {
    return kind === 'path:PC' ? e.id : kind === 'path:COL' ? 'COL-01' : `LINK-${pad2(e.n)}`
  }

  path(eqId: string): PathStatus {
    this.advance()
    const e = this.eq(eqId)
    const t = this.now()
    const OWNER: Record<string, string> = { equipment: '설비 담당', link: '네트워크 담당', collector: '수집 담당', stage: '수집 담당' }
    const anyDown = this.isDown(e)
    const age = this.ageOf(e)
    const hops = pathsJson.hops_template.map((h) => {
      const id = h.id.replace('{EQP}', eqId).replace('{N}', pad2(e.n))
      const hb = Math.floor((t / 1000 + e.n) % 3)
      const mine = e.faults.filter((f) => this.hopOf(e, f.kind) === id)
      const down = mine.filter((f) => isDownKind(f.kind))
      let a = h.kind === 'stage' ? h.age_s + hb : hb + (h.kind === 'collector' ? 0 : 1)
      if (down.length) a = Math.round((t - Math.min(...down.map((f) => f.silentFrom))) / 1000)
      else if (mine.length) a = 40 + hb
      else if (anyDown && h.kind === 'stage') a = age + (h.age_s - 20)
      const expected = h.expected_s
      const state = mine.length ? (a > expected * 5 ? 'comm' : a > expected * 2 ? 'delayed' : 'ok') : 'ok'
      const since = mine.length ? Math.min(...mine.map((f) => f.since)) : null
      return { id, kind: h.kind as PathStatus['hops'][number]['kind'], label: h.label, expected_s: expected, age_s: a, last_seen: kstClock(t - a * 1000), state: state as 'ok' | 'delayed' | 'comm' | 'unknown', since }
    })
    // 원인 구간에 가려 판정할 수 없는 구간 = 확인 불가 — fmc-data 0.3.0 과 같은 규칙(W1-P3-06 K §6·N, upstream_note):
    //   원인 = 수집기에 가장 가까운 끊김 구간(없으면 수집기에 가장 가까운 지연 구간).
    //   그보다 장비 쪽 구간(LINK 원인 → 장비 PC, 수집기 원인 → 장비 PC·LINK)은 unknown +
    //   note = 원인이 끊김이면 '확인 불가(상류 끊김)', 지연이면 '확인 불가(상류 지연)'(장비 PC 신호도 원인 구간을 지나 같이 늦다).
    //   끊김이면 원인 뒤 적재 단계(Bronze·Silver·Gold)도 이 장비 데이터가 오지 않으므로 unknown(목업에만 있는 구간).
    //   지연이면 데이터가 늦게라도 오므로 적재 단계는 그대로. 수집기(공용)는 다른 장비로 살아 있어 그대로.
    let cut = -1
    hops.forEach((h, i) => {
      if (h.kind !== 'stage' && h.state === 'comm') cut = i
    })
    let causeState: 'comm' | 'delayed' = 'comm'
    if (cut < 0) {
      hops.forEach((h, i) => {
        if (h.kind !== 'stage' && h.state === 'delayed') cut = i
      })
      causeState = 'delayed'
    }
    if (cut >= 0) {
      const note = causeState === 'comm' ? '확인 불가(상류 끊김)' : '확인 불가(상류 지연)'
      hops.forEach((h, i) => {
        if ((i < cut && h.kind !== 'stage') || (causeState === 'comm' && i > cut && h.kind === 'stage')) Object.assign(h, { state: 'unknown', note })
      })
    }
    const suspect = cut >= 0 ? hops[cut]! : undefined
    const faultHop = suspect?.id ?? null
    const proto = pathsJson.equipment.find((x) => x.id === eqId)?.protocol ?? 'SECS/GEM(HSMS)'
    const reason = suspect
      ? `${suspect.id}만 ${suspect.age_s}초 조용함(기대 15초 × ${(suspect.age_s / 15).toFixed(1)}), 다른 구간은 정상 → ${suspect.state === 'delayed' ? '지연' : '끊김'}. 데이터는 ${suspect.state === 'delayed' ? '늦게 도착 중' : '이 구간에서 멈춤'}`
      : null
    // 0.3.0 faults: ok 아닌 구간 전부(경로 순서). 적재 단계는 fmc-data 경로에 없는 목업 구간이라 뺀다
    const faults: PathFaultInfo[] = hops
      .filter((h) => h.state !== 'ok' && h.kind !== 'stage')
      .map((h) => ({
        hop_id: h.id, hop_kind: h.kind, label: h.label, state: h.state, since: h.state === 'unknown' || h.since === null ? null : fmtTs(h.since),
        gap_s: h.age_s, expected_s: h.expected_s, owner: OWNER[h.kind] ?? '', cause: h.id === faultHop, note: (h as { note?: string }).note ?? null,
      }))
    return {
      equipment_id: eqId,
      protocol: proto,
      hops: hops.map(({ since: _since, ...h }) => h),
      suspect_hop: faultHop,
      owner: suspect ? OWNER[suspect.kind] ?? null : null,
      reason,
      faults,
    }
  }

  /** 값 판정(fmc-data GET /equipment/{id}/judgement 0.3.0 모양) — anomalies = 이상 계통 전부(심한 순) */
  judgement(eqId: string) {
    this.advance()
    const e = this.eq(eqId)
    const anomalies = this.groupHits(e).map((h) => {
      const v = this.valueAlarm(e, h)
      return {
        equipment_id: eqId, classification: { label: v.classification, similarity: 0.9 }, sensor: v.sensor_name, svid: v.svid, value: v.value, expected: v.expected,
        rule: v.rule, recommended_action: v.recommended_action, sensors: v.sensors, group: v.group, since: v.since, affected_wafers: v.affected_wafers,
      }
    })
    return { equipment_id: eqId, as_of: fmtTs(this.now()), alarm: anomalies.length > 0, anomalies, simulated: true }
  }

  /** 값 이상 7항목. 계통(hit)을 주면 그 계통 대표 센서, 주입(Anomaly)만 주면 그 주입의 대표 센서 */
  private valueAlarm(e: EqSim, x: Anomaly | GroupHit): ValueAlarm {
    const hit = 'group' in x ? x : null
    const a = hit ? hit.anomaly : (x as Anomaly)
    const k = VALUE_KINDS[a.kind]
    const svid = hit ? hit.svid : k.svid
    const s = sensorOf(svid)
    const tr = this.trend(e.id, svid, 50)
    const flagged = tr.points.filter((p) => p.flagged)
    const last = flagged.at(-1) ?? tr.points.at(-1)!
    return {
      classification: k.classification,
      svid,
      sensor_name: s.sensor_name,
      unit: s.unit,
      value: last.value,
      expected: tr.baseline.mean,
      z: (last.value - tr.baseline.mean) / tr.baseline.sigma,
      rule: last.rule ?? 'sigma3',
      recommended_action: k.action,
      affected_wafers: flagged.map((p) => p.wafer_id),
      since: fmtTs(a.since),
      ...(hit ? { group: hit.group, sensors: hit.sensors.map((d) => ({ ...d, name: sensorOf(d.svid).sensor_name })) } : {}),
    }
  }

  /** 값 이상 알람은 판정에 처음 걸린 때 낸다(주입 즉시 X) — 한 건당 한 번 */
  private raiseValueAlerts() {
    for (const e of this.eqs) {
      for (const a of e.anomalies) {
        if (a.to !== null || a.alertId) continue
        const hit = this.groupHits(e).find((h) => h.anomaly === a)
        if (!hit) continue
        const va = this.valueAlarm(e, hit)
        this.pushAlert({ at: this.now(), equipment_id: e.id, hop_id: null, kind: 'value', from_state: 'normal', to_state: 'anomaly', message: `${va.classification} 의심 · ${va.sensor_name} ${va.value.toFixed(2)} ${va.unit}(기대 ${va.expected.toFixed(2)})`, owner: '설비 엔지니어', action: va.recommended_action, value_alarm: va })
        a.alertId = this.alertSeq
      }
    }
  }

  alertsList(): LiveAlert[] {
    this.advance()
    this.raiseValueAlerts()
    // 진행 중 값 이상 알람은 7항목을 지금 값으로 다시 채운다
    for (const al of this.alerts) {
      if (al.kind !== 'value' || !al.value_alarm) continue
      const e = this.eq(al.equipment_id)
      const a = e.anomalies.find((x) => x.to === null && x.alertId === al.alert_id)
      if (!a) continue
      const hit = this.groupHits(e).find((h) => h.anomaly === a)
      al.value_alarm = this.valueAlarm(e, hit ?? a)
    }
    return [...this.alerts].sort((a, b) => b.at_ts.localeCompare(a.at_ts))
  }

  /**
   * 수집 로그(GET /api/fmc/logs, 계약 0.3.0 — W1-P3-06 T 2) — trace·heartbeat·alert 를 시간 역순 한 줄로 합친다.
   * 한 번에 limit 줄까지(기본 200, 계약 상한 300). 더 있으면 truncated=true → 화면이 "최근 300줄만" 안내.
   * 끊긴 장비는 heartbeat 가 멈춘 시각 뒤로 줄이 없다(로그에 빈 구간이 보이게).
   */
  logs(q: LogsQuery = {}): LogsResult {
    this.advance()
    this.raiseValueAlerts()
    const limit = Math.min(300, Math.max(1, Math.round(q.limit ?? 200)))
    const t = this.now()
    const lines: LogLine[] = []
    const stepIds = STEPS.map((s) => s.step_id)
    const samples = SENSORS.reduce((a, s) => a + Math.round(WAFER_LEN_S * s.hz), 0)
    for (const e of this.eqs) {
      if (q.equipment_id && q.equipment_id !== e.id) continue
      const lagS = this.lagOf(e) / 1000
      const link = `LINK-${pad2(e.n)}`
      for (const w of this.visible(e).slice(-LOG_TRACE_N)) {
        const lbl = this.waferLabel(e, w.idx)
        lines.push({
          ts: fmtTs(w.ts + lagS * 1000),
          source: 'trace',
          level: lagS ? 'warn' : 'info',
          equipment_id: e.id,
          hop_id: link,
          wafer_id: lbl.wafer_id,
          text: `${lbl.wafer_id} 수집 완료 · Step ${stepIds.join('·')} · 센서 ${SENSORS.length}종 · 샘플 ${samples}개${lagS ? ` · ${lagS}초 늦게 도착` : ''}`,
          detail: { lot_id: lbl.lot_id, wafer_id: lbl.wafer_id, svid_count: SENSORS.length, samples, step_ids: stepIds, recipe_id: 'RCP-SIN-A', spool_delay_s: lagS },
        })
      }
      const down = e.faults.filter((f) => isDownKind(f.kind))
      const stop = down.length ? Math.min(...down.map((f) => f.silentFrom)) : t
      for (let k = 0; k < LOG_HB_N; k++) {
        const ts = stop - k * LOG_HB_PERIOD_S * 1000
        if (ts > t) continue
        lines.push({
          ts: fmtTs(ts),
          source: 'heartbeat',
          level: lagS ? 'warn' : 'info',
          equipment_id: e.id,
          hop_id: link,
          wafer_id: null,
          text: `${e.id} 구간 3개 heartbeat 수신(장비 PC · ${link} · COL-01)${lagS ? ` · 도착 ${lagS}초 늦음` : ''}`,
          detail: { hops: [e.id, link, 'COL-01'], period_s: LOG_HB_PERIOD_S, latency_s: lagS },
        })
      }
    }
    for (const a of this.alerts) {
      if (q.equipment_id && q.equipment_id !== a.equipment_id) continue
      lines.push({
        ts: a.at_ts,
        source: 'alert',
        level: alertLevel(a.to_state),
        equipment_id: a.equipment_id,
        hop_id: a.hop_id,
        wafer_id: null,
        text: `상태 전이 ${a.from_state} → ${a.to_state} · ${a.message}`,
        detail: { alert_id: a.alert_id, kind: a.kind, from_state: a.from_state, to_state: a.to_state, owner: a.owner ?? '—', action: a.action ?? '—' },
      })
    }
    const needle = (q.q ?? '').trim().toLowerCase()
    const all = lines
      .filter((l) => (!q.source || l.source === q.source) && (!q.level || l.level === q.level))
      .filter((l) => !needle || `${l.text} ${l.equipment_id} ${l.hop_id ?? ''}`.toLowerCase().includes(needle))
      // 같은 시각이면 상태 전이(alert)를 먼저 — 평소 수집 줄에 묻히지 않게
      .sort((a, b) => b.ts.localeCompare(a.ts) || SOURCE_RANK[a.source] - SOURCE_RANK[b.source] || a.equipment_id.localeCompare(b.equipment_id))
    return { items: all.slice(0, limit), truncated: all.length > limit, simulated: true }
  }

  getPreprocess(): PreprocessConfig {
    return clone(this.cfg)
  }
  putPreprocess(c: PreprocessConfig): PreprocessConfig {
    if (!c.steps.length) throw new Error('Step을 1개 이상 고르세요')
    if (!(c.resample_hz > 0 && c.resample_hz <= 10)) throw new Error('리샘플 주기는 0 초과 10 Hz 이하')
    this.cfg = clone(c)
    return this.getPreprocess()
  }

  demoState(): DemoState {
    const injected: DemoState['injected'] = []
    for (const e of this.eqs) {
      for (const a of e.anomalies) if (a.to === null) injected.push({ equipment_id: e.id, kind: a.kind, since: fmtTs(a.since) })
      for (const f of e.faults) injected.push({ equipment_id: e.id, kind: f.kind, since: fmtTs(f.since) })
    }
    return { running: true, wafer_period_s: WAFER_PERIOD_S, injected }
  }

  /** 한 장비에 여러 종류가 함께 걸린다(fmc-live 2026-11-28). 같은 종류를 다시 주입하면 시작 시각만 새로 */
  inject(eqId: string, kind: InjectKind) {
    this.advance()
    const e = this.eq(eqId)
    const t = this.now()
    if (kind.startsWith('path:')) {
      const k = kind as PathFault['kind']
      const same = e.faults.find((f) => f.kind === k)
      if (same) {
        same.since = t
        return this.demoState()
      }
      const wasDown = this.isDown(e)
      const silentFrom = k === 'path:delay' ? t - 40_000 : t - 90_000
      e.faults.push({ kind: k, since: t, silentFrom })
      if (isDownKind(k) && !wasDown) {
        const preLast = e.wafers.at(-1)!.idx
        e.wafers = e.wafers.filter((w) => w.ts <= silentFrom)
        // 끊기기 전에 시작된 값 이상은 남긴다 — 시작 웨이퍼가 잘려 나갔으면 남은 마지막 5매부터(목업 시간 압축)
        const lastIdx = e.wafers.at(-1)!.idx
        for (const a of e.anomalies) if (a.to === null && a.from > lastIdx && a.from <= preLast) a.from = Math.max(0, lastIdx - 4)
        this.dropCache(eqId)
      }
      const hop = this.hopOf(e, k)
      const p = this.path(eqId)
      const owner = p.faults?.find((f) => f.hop_id === hop)?.owner ?? ''
      this.pushAlert({ at: t, equipment_id: eqId, hop_id: hop, kind: 'path', from_state: 'ok', to_state: k === 'path:delay' ? 'delayed' : 'down', message: p.reason ?? '', owner, action: k === 'path:delay' ? '구간 부하·스위치 포트 확인' : `${hop} 확인(${owner})` })
    } else {
      const same = e.anomalies.find((a) => a.to === null && a.kind === kind)
      if (same) {
        same.since = t
        return this.demoState()
      }
      // 다음 웨이퍼부터 적용 — 이미 만들어진 웨이퍼는 건드리지 않는다(W1-P3-06 §R). 알람은 이상이 쌓여 판정에 걸릴 때(alertsList) 낸다
      const from = e.wafers.at(-1)!.idx + 1
      e.anomalies.push({ kind: kind as Anomaly['kind'], from, to: null, since: t })
      this.dropCache(eqId)
    }
    return this.demoState()
  }

  /** kind 를 주면 그 주입 하나만, 장비만 주면 그 장비 전부, 둘 다 없으면 전체 */
  clear(eqId?: string, kind?: InjectKind) {
    this.advance()
    const t = this.now()
    for (const e of this.eqs.filter((x) => !eqId || x.id === eqId)) {
      const lastIdx = (e.wafers.at(-1)?.idx ?? 0) + 1
      for (const a of e.anomalies.filter((x) => x.to === null && (!kind || x.kind === kind))) {
        a.to = lastIdx
        this.dropCache(e.id)
        this.pushAlert({ at: t, equipment_id: e.id, hop_id: null, kind: 'value', from_state: 'anomaly', to_state: 'normal', message: `${VALUE_KINDS[a.kind].classification} 주입 해제 → 다음 웨이퍼부터 정상 값`, owner: '설비 엔지니어', action: '—' })
      }
      const gone = e.faults.filter((f) => !kind || f.kind === kind)
      if (!gone.length) continue
      const wasDown = this.isDown(e)
      for (const f of gone) {
        const hop = this.hopOf(e, f.kind)
        this.pushAlert({ at: t, equipment_id: e.id, hop_id: hop, kind: 'path', from_state: f.kind === 'path:delay' ? 'delayed' : 'down', to_state: 'ok', message: `${hop} 수신 회복`, owner: '네트워크 담당', action: '—' })
      }
      e.faults = e.faults.filter((f) => !gone.includes(f))
      // 끊긴 동안의 웨이퍼는 없음(이력에 빈 구간). 끊김이 모두 풀리면 다음 웨이퍼는 지금부터
      if (wasDown && !this.isDown(e)) {
        const last = e.wafers.at(-1)!
        e.wafers.push({ idx: last.idx + 1, ts: t - 1000 })
      }
    }
    return this.demoState()
  }

  /** 요약값 캐시에서 그 장비 것을 버린다 — 주입·해제 전에 계산해 둔 웨이퍼 값(예: 설비 비교 TTTM이 다른 장비 센서로 계산)이 남지 않게 */
  private dropCache(eqId: string) {
    for (const k of [...this.cache.keys()]) if (k.startsWith(`${eqId}|`)) this.cache.delete(k)
  }

  private pushAlert(a: { at: number } & Omit<LiveAlert, 'alert_id' | 'at_ts'>) {
    const { at, ...rest } = a
    this.alerts.push({ alert_id: ++this.alertSeq, at_ts: fmtTs(at), ...rest })
  }
}

/** 상태 전이 → 로그 심각도(계약 0.3.0): alarm = 끊김·값 이상 · warn = 지연·재인증 · 그 밖 info */
export function alertLevel(toState: string): LogLevel {
  if (toState === 'down' || toState === 'anomaly' || toState === 'alarm') return 'alarm'
  if (toState === 'delayed' || toState === 'requal') return 'warn'
  return 'info'
}

export function kstClock(ms: number): string {
  return new Date(ms).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'Asia/Seoul' })
}
