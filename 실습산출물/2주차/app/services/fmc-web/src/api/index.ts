/**
 * API 선택 — VITE_MOCK이면 목업(브라우저 안 시뮬레이터 src/api/sim/), 아니면 실제(src/api/real/*).
 * 모양은 W1-P3-06 §3(P3_설계/W1-P3-06_모니터링재설계.md). 화면·스토어는 아래 FmcApi만 쓴다 — 목업·실제가 같은 모양을 돌려준다.
 * 실제: 같은 출처 /api(개발 중 Vite proxy → api-gateway, FMC_API_TARGET 기본 http://localhost:18080).
 *   POST /api/chat/stream (SSE: agent·citation·token·done·error)는 그대로(W1-P4-05).
 */
import { USE_MOCK } from '@/config'
import * as mockChat from './mock'
import { streamChatReal } from './real/chatReal'
import { realLive } from './real/fmcReal'
import { MockFmc } from './sim/sim'
import { exampleList, runMockSql } from './sim/sql'
import { normAlerts, normEquipment, normExamples, normJudgement, normLineSummary, normLogs, normSensors, normSnapshot, normTrace, normTrend, normTttm } from './shape'
import type {
  DemoState, EquipmentSnapshot, InjectKind, LineSummary, LiveAlert, LiveEquipment, LogsQuery, LogsResult, PathStatus, PreprocessConfig, SensorInfo,
  SqlExample, SqlOutcome, StreamEvent, Trace, Trend, TttmRow, ValueAlarm,
} from './types'

export const apiMode: 'mock' | 'real' = USE_MOCK ? 'mock' : 'real'

export interface StreamOptions {
  conversationId?: string
  signal?: AbortSignal
}

export type Mode = 'pre' | 'raw'

export interface FmcApi {
  lineSummary(): Promise<LineSummary>
  equipment(): Promise<LiveEquipment[]>
  path(id: string): Promise<PathStatus>
  sensors(id: string): Promise<SensorInfo[]>
  trend(id: string, svid: number, wafers: number, mode: Mode): Promise<Trend>
  /** 장비 그림용 센서 최신값(W1-P3-06 L·N) */
  snapshot(id: string): Promise<EquipmentSnapshot>
  trace(id: string, waferId: string, svid: number, mode: Mode): Promise<Trace>
  tttm(svid: number): Promise<TttmRow[]>
  alerts(): Promise<LiveAlert[]>
  /** 수집 로그(SCR-06, GET /fmc/logs 0.3.0) — trace·heartbeat·alert 를 시간 역순으로 합친 줄, 최대 300 */
  logs(q?: LogsQuery): Promise<LogsResult>
  /** 값 이상 계통 전부(GET /equipment/{id}/judgement anomalies[], 0.3.0). 이상 없으면 빈 배열 */
  judgement(id: string): Promise<ValueAlarm[]>
  getPreprocess(): Promise<PreprocessConfig>
  putPreprocess(c: PreprocessConfig): Promise<PreprocessConfig>
  runSql(sql: string): Promise<SqlOutcome>
  sqlExamples(): Promise<SqlExample[]>
  demoState(): Promise<DemoState>
  inject(equipmentId: string, kind: InjectKind): Promise<DemoState>
  /** kind 를 주면 그 주입 하나만, 장비만 주면 그 장비 전부, 둘 다 없으면 전체 */
  clear(equipmentId?: string, kind?: InjectKind): Promise<DemoState>
  streamChat(text: string, opts?: StreamOptions): AsyncGenerator<StreamEvent>
}

/** 목업 시뮬레이터 하나(페이지 새로 고침하면 처음 상태 = 8대 정상) */
export let mockSim = new MockFmc()
export function resetMock(now?: () => number) {
  mockSim = new MockFmc(now)
}
const wrap = <T>(f: () => T) => new Promise<T>((ok, fail) => {
  try {
    ok(f())
  } catch (e) {
    fail(e)
  }
})

/** 목업도 실제 fmc-data 0.2.0과 같은 봉투({items, …})로 돌려주고 shape.ts 어댑터를 똑같이 지나간다 */
const envelope = <T>(items: T[], extra: Record<string, unknown> = {}) => ({ as_of: new Date().toISOString(), run_id: 'mock', ...extra, items, simulated: true })

const mockApi: FmcApi = {
  lineSummary: () => wrap(() => mockSim.lineSummary()).then(normLineSummary),
  equipment: () => wrap(() => envelope(mockSim.equipment())).then(normEquipment),
  path: (id) => wrap(() => mockSim.path(id)),
  sensors: (id) => wrap(() => envelope(mockSim.sensors(), { equipment_id: id })).then(normSensors),
  trend: (id, svid, wafers, mode) => wrap(() => mockSim.trend(id, svid, wafers, mode)).then(normTrend),
  snapshot: (id) => wrap(() => mockSim.snapshot(id)).then((b) => ({ ...normSnapshot(b), source: 'snapshot' as const })),
  trace: (id, waferId, svid, mode) => wrap(() => mockSim.trace(id, waferId, svid, mode)).then(normTrace),
  tttm: (svid) => wrap(() => envelope(mockSim.tttm(svid), { svid })).then(normTttm),
  alerts: () => wrap(() => envelope(mockSim.alertsList())).then(normAlerts),
  logs: (q = {}) => wrap(() => mockSim.logs(q)).then((b) => normLogs(b, q.limit ?? 200)),
  judgement: (id) => wrap(() => mockSim.judgement(id)).then(normJudgement),
  getPreprocess: () => wrap(() => mockSim.getPreprocess()),
  putPreprocess: (c) => wrap(() => mockSim.putPreprocess(c)),
  runSql: (sql) => wrap(() => runMockSql(mockSim, sql)),
  sqlExamples: () => wrap(() => ({ items: exampleList() })).then(normExamples),
  demoState: () => wrap(() => mockSim.demoState()),
  inject: (id, kind) => wrap(() => mockSim.inject(id, kind)),
  clear: (id, kind) => wrap(() => mockSim.clear(id, kind)),
  streamChat: (text) => mockChat.streamChat(text),
}

const realApi: FmcApi = {
  ...realLive,
  streamChat: (text, opts = {}) =>
    streamChatReal({ message: text, mode: 'operator', ...(opts.conversationId ? { conversation_id: opts.conversationId } : {}) }, opts.signal),
}

export const api: FmcApi = USE_MOCK ? mockApi : realApi

export { QUESTIONS } from './mock'
