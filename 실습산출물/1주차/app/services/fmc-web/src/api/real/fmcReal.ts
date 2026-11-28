/**
 * fmc-data·시연 제어 실제 클라이언트(VITE_MOCK=false) — W1-P3-06 §3. 모두 api-gateway 같은 출처 /api 경유.
 *   GET  /api/fmc/line/summary · /equipment · /equipment/{id}/path · /equipment/{id}/sensors
 *        /equipment/{id}/trend?svid=&wafers=&mode= · /equipment/{id}/wafers/{wafer}/trace?svid=&mode=
 *        /tttm?svid= · /alerts · /preprocess/config · /sql/examples
 *   PUT  /api/fmc/preprocess/config · POST /api/fmc/sql
 *        /equipment/{id}/judgement(값 이상 계통 전부 anomalies[], 0.3.0)
 *        /equipment/{id}/snapshot(장비 그림 센서 최신값 — W1-P3-06 N: 엔드포인트가 생겨 추세 대체 계산·404 재질의는 뺐다)
 *   GET  /api/demo/state · POST /api/demo/inject · POST /api/demo/clear (fmc-live, 로컬 전용)
 * 실패하면 ApiError(http.ts)를 던진다 — 스토어가 잡아 "갱신 실패"를 보이고 다음 주기에 다시 조회한다.
 * 응답 정규화는 ../shape.ts(목업과 공통): 목록 {items} 풀기, 추세 점별 띠, KPI null — fmc-data 0.2.0 실측(W1-P3-06 E).
 */
import type {
  DemoState, EquipmentSnapshot, InjectKind, LineSummary, LogsQuery, PathStatus, PreprocessConfig, RawPathStatus,
  SqlOutcome, SqlRejected, SqlResult, Trace, Trend,
} from '../types'
import { normAlerts, normEquipment, normExamples, normJudgement, normLineSummary, normLogs, normSensors, normSnapshot, normTrace, normTrend, normTttm } from '../shape'
import { toPathStatus } from './adapt'
import { getJson, query, sendJson } from './http'

const enc = encodeURIComponent
const F = '/api/fmc'

export { normAlert, normEquipment } from '../shape'

export const realLive = {
  lineSummary: async () => normLineSummary(await getJson<LineSummary>(`${F}/line/summary`)),
  equipment: async () => normEquipment(await getJson<unknown>(`${F}/equipment`)),
  path: async (id: string): Promise<PathStatus> => toPathStatus(await getJson<RawPathStatus>(`${F}/equipment/${enc(id)}/path`)),
  sensors: async (id: string) => normSensors(await getJson<unknown>(`${F}/equipment/${enc(id)}/sensors`)),
  trend: async (id: string, svid: number, wafers: number, mode: 'pre' | 'raw') =>
    normTrend(await getJson<Trend>(`${F}/equipment/${enc(id)}/trend${query({ svid, wafers, mode })}`)),
  trace: async (id: string, waferId: string, svid: number, mode: 'pre' | 'raw') =>
    normTrace(await getJson<Trace>(`${F}/equipment/${enc(id)}/wafers/${enc(waferId)}/trace${query({ svid, mode })}`)),
  /** 장비 그림 센서 최신값(fmc-data, W1-P3-06 K §6). 판정 루프 스냅숏과 같은 시각(as_of) */
  snapshot: async (id: string): Promise<EquipmentSnapshot> => ({ ...normSnapshot(await getJson<unknown>(`${F}/equipment/${enc(id)}/snapshot`)), source: 'snapshot' as const }),
  tttm: async (svid: number) => normTttm(await getJson<unknown>(`${F}/tttm${query({ svid })}`)),
  alerts: async () => normAlerts(await getJson<unknown>(`${F}/alerts${query({ limit: 50 })}`)),
  /** 수집 로그(계약 0.3.0 listLogs). 아직 없는 서버면 ApiError → 화면이 "로그 조회 실패"를 보이고 나머지는 그대로 쓴다 */
  logs: async (q: LogsQuery = {}) => {
    const limit = Math.min(300, Math.max(1, Math.round(q.limit ?? 200)))
    return normLogs(await getJson<unknown>(`${F}/logs${query({ limit, equipment_id: q.equipment_id, source: q.source, level: q.level, q: q.q })}`), limit)
  },
  judgement: async (id: string) => normJudgement(await getJson<unknown>(`${F}/equipment/${enc(id)}/judgement`)),
  getPreprocess: () => getJson<PreprocessConfig>(`${F}/preprocess/config`),
  putPreprocess: async (c: PreprocessConfig) => {
    const r = await sendJson<PreprocessConfig & SqlRejected>('PUT', `${F}/preprocess/config`, c)
    if (!r.ok) throw new Error(r.body.reason ?? `HTTP ${r.status}`)
    return r.body as PreprocessConfig
  },
  runSql: async (sql: string): Promise<SqlOutcome> => {
    const r = await sendJson<SqlResult & SqlRejected & { message?: string }>('POST', `${F}/sql`, { sql })
    if (r.ok) return { ok: true, result: r.body }
    return { ok: false, status: r.status, error: { code: r.body.code ?? `HTTP_${r.status}`, reason: r.body.reason ?? r.body.message ?? `HTTP ${r.status}` } }
  },
  sqlExamples: async () => normExamples(await getJson<unknown>(`${F}/sql/examples`)),
  demoState: () => getJson<DemoState>('/api/demo/state'),
  inject: async (equipment_id: string, kind: InjectKind) => {
    const r = await sendJson<DemoState & SqlRejected>('POST', '/api/demo/inject', { equipment_id, kind })
    if (!r.ok) throw new Error(r.body.reason ?? `주입 실패 HTTP ${r.status}`)
    return r.body.injected ? r.body : getJson<DemoState>('/api/demo/state')
  },
  /** kind 를 주면 그 주입 하나만 해제(fmc-live 2026-11-28) */
  clear: async (equipment_id?: string, kind?: InjectKind) => {
    const r = await sendJson<DemoState & SqlRejected>('POST', '/api/demo/clear', { ...(equipment_id ? { equipment_id } : {}), ...(kind ? { kind } : {}) })
    if (!r.ok) throw new Error(r.body.reason ?? `해제 실패 HTTP ${r.status}`)
    return r.body.injected ? r.body : getJson<DemoState>('/api/demo/state')
  },
}
