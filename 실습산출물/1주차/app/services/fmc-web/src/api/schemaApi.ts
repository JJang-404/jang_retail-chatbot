/**
 * 스키마 브라우저 API(W1-P3-06 G) — 계약 P3_설계/api/fmc-data.yaml `GET /api/fmc/schema/**`.
 * SQL을 치기 전에 표·열·값을 pandas처럼 본다: df.dtypes · head · info · describe · value_counts.
 *
 * 혼자 쓰는 모듈: 실제 = fetch(같은 출처 /api, 게이트웨이 경유), 목업 = 브라우저 안 가짜 데이터로 같은 모양을 계산한다.
 * 다른 api 어댑터(index.ts·real/*)는 건드리지 않는다 — SchemaBrowser.vue가 이 파일만 쓴다.
 * 목업 값은 실데이터(fmc-live, 2026-11-27 run 'live')의 센서별 평균·σ·단위를 본떠 만든 가상 값이다.
 */
import { USE_MOCK } from '@/config'

export type ColKind = 'numeric' | 'text' | 'datetime' | 'json'
export interface SchemaColumn { name: string; type: string; dtype: string; kind: ColKind; nullable: boolean; description?: string; example?: unknown }
export interface JsonbKey {
  key: string; path: string; type: string; dtype?: string; kind: 'numeric' | 'text' | 'json'
  example?: unknown; description?: string; seen_in_recent?: number; in_catalog?: boolean; sql: string
}
export interface SchemaTable {
  name: string; schema: string; table: string; kind: 'table' | 'view'; description?: string; primary_key?: string[]
  approx_rows?: number | null; run_rows?: number | null; time_column?: string | null; has_run_id: boolean
  columns: SchemaColumn[]; jsonb_keys: Record<string, JsonbKey[]>
}
export interface SchemaCatalog {
  run_id: string; tables: SchemaTable[]; empty_schemas: string[]; allowed_schemas: string[]
  limits?: { role?: string; max_rows?: number; timeout_s?: number }
  executed_sql: string; catalog_sql?: string; pandas: string; mssql_oracle_note?: string | null; simulated: true
}
export type Cell = string | number | boolean | null
export interface PandasView {
  table: string; run_id: string | null; result: { columns: string[]; rows: Cell[][] }
  row_count: number; truncated: boolean; elapsed_ms: number; executed_sql: string; pandas: string
  mssql_oracle_note: string | null; simulated: true
  n?: number; window_s?: number | null; flattened?: string[]; rows_total?: number; column?: string | null; kind?: string; top?: number
  columns_info?: { column: string; source: 'column' | 'jsonb'; pg_type: string; dtype: string; non_null: number; null: number }[]
  stats?: Record<string, Cell>[]
}
export interface SchemaApi {
  readonly mode: 'real' | 'mock'
  schema(runId?: string): Promise<SchemaCatalog>
  head(table: string, n?: number, runId?: string): Promise<PandasView>
  info(table: string, runId?: string): Promise<PandasView>
  describe(table: string, column?: string | null, runId?: string): Promise<PandasView>
  valueCounts(table: string, column: string, top?: number, runId?: string): Promise<PandasView>
}

export class SchemaApiError extends Error {
  constructor(message: string, readonly status: number, readonly code: string) {
    super(message)
    this.name = 'SchemaApiError'
  }
}

export const DEFAULT_RUN_ID = 'live'

/** jsonb 키면 SQL 식(record ->> 'sensor_name'), 일반 열이면 이름 — 'SQL 창에 넣기'·열 클릭이 쓰는 글자 */
export function sqlExprOf(path: string): string {
  const i = path.indexOf('.')
  return i > 0 ? `${path.slice(0, i)} ->> '${path.slice(i + 1)}'` : path
}

// ---------------- 실제(fetch) ----------------
export function createRealSchemaApi(base = '/api/fmc', fetchFn: typeof fetch = (...a) => fetch(...a)): SchemaApi {
  async function get<T>(path: string, params: Record<string, string | number | null | undefined>): Promise<T> {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
    const url = `${base}${path}${q.toString() ? `?${q}` : ''}`
    const res = await fetchFn(url, { headers: { Accept: 'application/json' } })
    if (!res.ok) {
      let code = `HTTP_${res.status}`
      let msg = `GET ${url} → HTTP ${res.status}`
      try {
        const b = (await res.json()) as { code?: string; message?: string }
        code = b.code ?? code
        if (b.message) msg = b.message
      } catch {
        // JSON 아님 — 상태 코드만
      }
      throw new SchemaApiError(msg, res.status, code)
    }
    return (await res.json()) as T
  }
  const t = (table: string) => `/schema/${encodeURIComponent(table)}`
  return {
    mode: 'real',
    schema: (runId = DEFAULT_RUN_ID) => get('/schema', { run_id: runId }),
    head: (table, n = 10, runId = DEFAULT_RUN_ID) => get(`${t(table)}/head`, { n, run_id: runId }),
    info: (table, runId = DEFAULT_RUN_ID) => get(`${t(table)}/info`, { run_id: runId }),
    describe: (table, column, runId = DEFAULT_RUN_ID) => get(`${t(table)}/describe`, { column, run_id: runId }),
    valueCounts: (table, column, top = 20, runId = DEFAULT_RUN_ID) =>
      get(`${t(table)}/value_counts`, { column, top, run_id: runId }),
  }
}

// ---------------- 목업 ----------------
type Row = Record<string, Cell>
interface MockTable { meta: SchemaTable; rows: Row[]; flat: string[] }

const TS = 'timestamp with time zone'
const col = (name: string, type: string, nullable: boolean, description: string, example?: unknown): SchemaColumn => {
  const kind: ColKind = ['integer', 'bigint', 'double precision'].includes(type) ? 'numeric' : type === TS ? 'datetime' : type === 'jsonb' ? 'json' : 'text'
  const dtype = { integer: 'int32', bigint: 'int64', 'double precision': 'float64', [TS]: 'datetime64[ns, UTC]', jsonb: 'object(dict)' }[type] ?? 'object'
  return { name, type, dtype, kind, nullable, description, example }
}
const jkey = (k: string, type: 'string' | 'number' | 'boolean' | 'object', example: unknown, inCatalog = true, description = ''): JsonbKey => ({
  key: k, path: `record.${k}`, type, dtype: { number: 'float64', string: 'object', boolean: 'bool', object: 'object(dict)' }[type],
  kind: type === 'number' ? 'numeric' : type === 'object' ? 'json' : 'text', example, description, seen_in_recent: 200, in_catalog: inCatalog,
  sql: `record ->> '${k}'`,
})

// 실데이터(run 'live') 센서별 평균·σ·단위
const SENSORS: [number, string, string, number, number][] = [
  [1001, 'HF_VRMS', 'V', 252.7, 3.1], [1003, 'CHAMBER_PRESSURE', 'Torr', 2.69, 0.02], [1004, 'HTR_PV', 'degC', 349.97, 0.19],
  [1006, 'RF_REF_POWER', 'W', 3.2, 0.6], [1010, 'HTR_OUT', 'pct', 45.07, 0.9], [1011, 'APC_POS', 'pct', 54.9, 1.2],
  [1012, 'HF_LOAD', 'pct', 46.96, 0.2], [1013, 'HF_TUNE', 'pct', 53.9, 0.3], [2001, 'NH3_FLOW', 'sccm', 99.9, 0.4],
  [2002, 'SIH4_FLOW', 'sccm', 49.99, 0.2], [9701, 'SPOES_N367', 'count', 54.2, 1.5],
]

function rng(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const gauss = (r: () => number) => Math.sqrt(-2 * Math.log(r() || 1e-9)) * Math.cos(2 * Math.PI * r())
const iso = (ms: number) => new Date(ms).toISOString().replace('Z', '+00:00')

function buildMock(now = Date.UTC(2026, 10, 27, 13, 30, 0)): Record<string, MockTable> {
  const r = rng(42)
  const trace: Row[] = []
  const hb: Row[] = []
  const steps = ['STABILIZE', 'DEP', 'PURGE', 'PUMP']
  let seq = 1
  for (let e = 1; e <= 8; e++) {
    const eq = `EQP-0${e}`
    const col_ = e <= 4 ? 'COL-01' : 'COL-02'
    const lot = `LOT-0${e}-261127130000`
    for (let w = 1; w <= 4; w++) {
      for (let s = 0; s < 6; s++) {
        const ts = now - ((4 - w) * 15 + (5 - s) * 2) * 1000 - e * 37
        for (const [svid, name, unit, mean, sd] of SENSORS) {
          const missing = r() < 0.004
          const value = missing ? null : Math.round((mean + gauss(r) * sd) * 1e4) / 1e4
          trace.push({
            collect_id: `${eq}:${col_}:${String(seq++).padStart(12, '0')}`, equipment_id: eq, svid, value,
            event_ts: iso(ts), received_ts: iso(ts + 110), ingested_ts: iso(ts + 115), run_id: 'live',
            'record.sensor_name': name, 'record.unit': unit, 'record.chamber_id': 'CH-A', 'record.lot_id': lot,
            'record.wafer_id': `${lot}-W${String(w).padStart(2, '0')}`, 'record.slot_no': String(w), 'record.recipe_id': 'RCP-SIN-A',
            'record.step_id': steps[Math.min(3, Math.floor(s / 2) + (s > 3 ? 1 : 0))]!, 'record.step_no': String(Math.min(4, Math.floor(s / 2) + 1)),
            'record.link_id': `LINK-0${e}`, 'record.collector_id': col_, 'record.is_simulated': 'true',
          })
        }
      }
    }
    for (let k = 0; k < 12; k++) {
      const ts = now - k * 5000 - e * 41
      for (const [hop, kind, hk, iv] of [[eq, 'equipment', 'equipment_alive', 5], [`LINK-0${e}`, 'link', 'linktest', 10], [col_, 'collector', 'collector_alive', 5]] as const) {
        if (kind === 'link' && k % 2) continue
        hb.push({
          collect_id: `${eq}:${col_}:${String(seq++).padStart(12, '0')}`, equipment_id: eq, hop_id: hop, hb_kind: hk,
          expected_interval_s: iv, received_ts: iso(ts), ingested_ts: iso(ts + 250), run_id: 'live',
          'record.hop_kind': kind, 'record.collector_id': col_,
        })
      }
    }
  }
  const alerts: Row[] = [
    [6, 'EQP-05', 'VALUE', 'anomaly', 'ok', 'EQP-05 값 정상으로 돌아옴', 3],
    [5, 'EQP-05', 'VALUE', 'ok', 'anomaly', 'EQP-05 값 이상 — HF_LOAD 47.8626(기대 46.9592) · EWMA · 장비 정지 후 점검', 4],
    [4, 'EQP-02', 'COL-01', 'down', 'ok', 'EQP-02의 COL-01(수집기) 구간 정상으로 돌아옴', 14],
    [3, 'EQP-02', 'COL-01', 'ok', 'down', 'EQP-02의 COL-01(수집기) 구간 끊김 의심', 16],
    [2, 'EQP-07', 'LINK-07', 'delayed', 'ok', 'EQP-07의 LINK-07(통신) 구간 정상으로 돌아옴', 31],
    [1, 'EQP-07', 'LINK-07', 'ok', 'delayed', 'EQP-07의 LINK-07(통신) 구간 지연', 33],
  ].map(([id, eq, hop, f, t, m, ago]) => ({
    alert_id: id as number, run_id: 'live', at_ts: iso(now - (ago as number) * 60_000), equipment_id: eq as string,
    hop_id: hop as string, from_state: f as string, to_state: t as string, message: m as string,
  }))

  const traceMeta: SchemaTable = {
    name: 'bronze.trace', schema: 'bronze', table: 'trace', kind: 'table',
    description: '설비 센서 값 원본 1건 = SVID 1개 × 시각 1개. 추가만 한다(멱등 키 run_id+collect_id). 기준 키 Lot·Wafer·Recipe·Step 은 record(jsonb) 안에 있다.',
    primary_key: ['run_id', 'collect_id'], approx_rows: trace.length + 812, run_rows: trace.length, time_column: 'received_ts', has_run_id: true,
    columns: [
      col('collect_id', 'text', false, '수집 건 ID = 설비:수집기:일련번호12자리', 'EQP-07:COL-01:000000000005'),
      col('equipment_id', 'text', false, '설비 ID', 'EQP-07'),
      col('svid', 'integer', false, "센서(상태 변수) ID. 이름은 record->>'sensor_name'", 2002),
      col('value', 'double precision', true, "측정값(원천 단위 그대로, 단위는 record->>'unit'). null = 결측", 49.9934),
      col('event_ts', TS, false, '값이 생긴 시각(설비 시계)', trace[0]!.event_ts),
      col('received_ts', TS, false, '수집기가 받은 시각(수집기 시계) — 지연·끊김 판정용', trace[0]!.received_ts),
      col('ingested_ts', TS, false, 'Bronze 에 적재한 시각', trace[0]!.ingested_ts),
      col('run_id', 'text', false, '재생·적재 실행 이름공간(운영은 한 값)', 'live'),
      col('record', 'jsonb', false, '계약 v0.2 원 레코드 전체'),
    ],
    jsonb_keys: {
      record: [
        jkey('sensor_name', 'string', 'SIH4_FLOW'), jkey('unit', 'string', 'sccm'), jkey('chamber_id', 'string', 'CH-A'),
        jkey('lot_id', 'string', 'LOT-07-0001'), jkey('wafer_id', 'string', 'LOT-07-0001-W01'), jkey('slot_no', 'number', 1),
        jkey('recipe_id', 'string', 'RCP-SIN-A'), jkey('step_id', 'string', 'DEP'),
        jkey('step_no', 'number', 2, true, "(record->>'step_no')::int 로 비교"), jkey('link_id', 'string', 'LINK-07'),
        jkey('collector_id', 'string', 'COL-01'), jkey('is_simulated', 'boolean', true),
        jkey('source', 'object', '{"kind": "simulator"}', false),
      ],
    },
  }
  const hbMeta: SchemaTable = {
    name: 'bronze.heartbeat', schema: 'bronze', table: 'heartbeat', kind: 'table',
    description: '수집 경로 한 구간(설비·통신·수집기)이 살아 있다는 신호 원본. 구간별 마지막 수신 시각을 여기서 계산한다.',
    primary_key: ['run_id', 'collect_id'], approx_rows: hb.length + 90, run_rows: hb.length, time_column: 'received_ts', has_run_id: true,
    columns: [
      col('collect_id', 'text', false, '수집 건 ID'), col('equipment_id', 'text', false, '설비 ID', 'EQP-03'),
      col('hop_id', 'text', false, '구간 ID(설비 자신·LINK-nn·COL-nn)', 'LINK-03'),
      col('hb_kind', 'text', false, 'equipment_alive | linktest | collector_alive | sensor_controller_alive', 'linktest'),
      col('expected_interval_s', 'double precision', false, '기대 주기(초)', 5),
      col('received_ts', TS, false, '수집기가 받은 시각'), col('ingested_ts', TS, false, 'Bronze 적재 시각'),
      col('run_id', 'text', false, '실행 이름공간'), col('record', 'jsonb', false, '원 레코드(hop_kind 등)'),
    ],
    jsonb_keys: { record: [jkey('hop_kind', 'string', 'collector', true, 'equipment | link | collector | sensor_controller'), jkey('collector_id', 'string', 'COL-01', false)] },
  }
  const alertMeta: SchemaTable = {
    name: 'ops.alert', schema: 'ops', table: 'alert', kind: 'table',
    description: '수집 경로 구간 상태 전이 알람 1건(FMC-F001-AC4). 값 이상(FDC) 알람은 아직 없다 — 갭 G-6.',
    primary_key: ['alert_id'], approx_rows: null, run_rows: alerts.length, time_column: 'at_ts', has_run_id: true,
    columns: [
      col('alert_id', 'bigint', false, '일련번호'), col('run_id', 'text', false, '실행 이름공간'),
      col('at_ts', TS, false, '상태가 바뀐 시각(판정 시각)'), col('equipment_id', 'text', false, '설비 ID', 'EQP-03'),
      col('hop_id', 'text', true, '문제 구간 ID. 정상 복귀 알람은 null', 'COL-01'),
      col('from_state', 'text', false, "이전 상태. 'ok' 또는 '<hop_id>:<delayed|down>' 형식", 'COL-01:delayed'),
      col('to_state', 'text', false, '이후 상태: ok | delayed | down', 'down'),
      col('message', 'text', false, '사람이 읽는 한 줄', 'EQP-03의 COL-01(수집기) 구간 끊김 의심'),
    ],
    jsonb_keys: {},
  }
  const flatOf = (m: SchemaTable) => [
    ...m.columns.filter((c) => c.kind !== 'json').map((c) => c.name),
    ...Object.values(m.jsonb_keys).flat().filter((k) => k.kind !== 'json' && !m.columns.some((c) => c.name === k.key)).map((k) => k.path),
  ]
  return {
    'bronze.heartbeat': { meta: hbMeta, rows: hb, flat: flatOf(hbMeta) },
    'bronze.trace': { meta: traceMeta, rows: trace, flat: flatOf(traceMeta) },
    'ops.alert': { meta: alertMeta, rows: alerts, flat: flatOf(alertMeta) },
  }
}

const sel = (path: string) => (path.includes('.') ? `${sqlExprOf(path)} AS "${path}"` : path)
const expr = (path: string, numeric = false) => {
  const e = sqlExprOf(path)
  return path.includes('.') && numeric ? `CAST((${e}) AS DOUBLE PRECISION)` : e
}
function loadLine(t: SchemaTable, runId: string) {
  const lines = [`df = pd.read_sql("SELECT * FROM ${t.name}${t.has_run_id ? ` WHERE run_id = '${runId}'` : ''}", conn)`]
  for (const j of Object.keys(t.jsonb_keys)) lines.push(`df = df.join(pd.json_normalize(df.pop("${j}")).add_prefix("${j}."))  # jsonb 펼치기`)
  return lines.join('\n')
}
const quantile = (sorted: number[], p: number) => {
  if (!sorted.length) return null
  const i = (sorted.length - 1) * p
  const lo = Math.floor(i)
  return sorted[lo]! + (sorted[Math.min(lo + 1, sorted.length - 1)]! - sorted[lo]!) * (i - lo)
}

export function createMockSchemaApi(): SchemaApi {
  const db = buildMock()
  const delay = <T>(v: T) => new Promise<T>((res) => setTimeout(() => res(v), 30))
  const pick = (table: string) => {
    const t = db[table]
    if (!t) throw new SchemaApiError(`표 없음 또는 fmc_ro가 읽을 수 없음: ${table}`, 404, 'NOT_FOUND')
    return t
  }
  const kindOf = (t: MockTable, path: string): ColKind => {
    const c = t.meta.columns.find((x) => x.name === path)
    if (c) return c.kind
    const k = Object.values(t.meta.jsonb_keys).flat().find((x) => x.path === path)
    if (k) return k.kind
    throw new SchemaApiError(`${t.meta.name}에 없는 열: ${path}`, 400, 'BAD_REQUEST')
  }
  const where = (t: SchemaTable, runId: string, extra = '') => {
    const c = [t.has_run_id ? `run_id = '${runId}'` : '', extra].filter(Boolean)
    return c.length ? ` WHERE ${c.join(' AND ')}` : ''
  }
  const view = (t: MockTable, runId: string, columns: string[], rows: Cell[][], sql: string, pandas: string, note: string, extra: Partial<PandasView> = {}): PandasView => ({
    table: t.meta.name, run_id: t.meta.has_run_id ? runId : null, result: { columns, rows }, row_count: rows.length, truncated: false,
    elapsed_ms: Math.round((5 + rows.length * 0.4) * 10) / 10, executed_sql: sql, pandas: `${loadLine(t.meta, runId)}\n${pandas}`,
    mssql_oracle_note: note, simulated: true, ...extra,
  })
  const values = (t: MockTable, path: string) => t.rows.map((r) => r[path] ?? null)

  return {
    mode: 'mock',
    async schema(runId = DEFAULT_RUN_ID) {
      const tables = Object.values(db).map((t) => t.meta)
      return delay({
        run_id: runId, tables, empty_schemas: ['gold', 'silver'], allowed_schemas: ['bronze', 'silver', 'gold', 'ops'],
        limits: { role: 'fmc_ro', max_rows: 1000, timeout_s: 5 },
        executed_sql: `SELECT ${tables.map((m) => `(SELECT COUNT(*) FROM ${m.name} WHERE run_id = '${runId}') AS ${m.schema}_${m.table}`).join(', ')} LIMIT 1000`,
        pandas: `df.dtypes  # 표마다: pd.read_sql("SELECT * FROM bronze.trace WHERE run_id = '${runId}' LIMIT 0", conn).dtypes`,
        mssql_oracle_note: '열 목록: INFORMATION_SCHEMA.COLUMNS(MSSQL) / ALL_TAB_COLUMNS(Oracle). SQL 창은 information_schema를 막아 두었다 — 이 목록으로 대신 본다.',
        simulated: true as const,
      })
    },
    async head(table, n = 10, runId = DEFAULT_RUN_ID) {
      const t = pick(table)
      const ts = t.meta.time_column!
      const rows = [...t.rows].sort((a, b) => String(b[ts]).localeCompare(String(a[ts]))).slice(0, n)
      const sql = `SELECT ${t.flat.map(sel).join(', ')} FROM ${t.meta.name}${where(t.meta, runId)} ORDER BY ${ts} DESC LIMIT ${n}`
      const keys = t.flat.filter((c) => c.includes('.'))
      return delay(view(t, runId, t.flat, rows.map((r) => t.flat.map((c) => r[c] ?? null)), sql,
        `df.sort_values("${ts}", ascending=False).head(${n})`,
        `MSSQL: SELECT TOP (${n}) … ORDER BY ${ts} DESC · Oracle: … ORDER BY ${ts} DESC FETCH FIRST ${n} ROWS ONLY (PG·MySQL은 LIMIT).` +
          (keys.length ? " jsonb 키 꺼내기 record ->> 'lot_id' → MSSQL JSON_VALUE(record, '$.lot_id') · Oracle JSON_VALUE(record, '$.lot_id')." : ''),
        { n, flattened: keys }))
    },
    async info(table, runId = DEFAULT_RUN_ID) {
      const t = pick(table)
      const total = t.rows.length
      const items = [...t.meta.columns.map((c) => ({ column: c.name, source: 'column' as const, pg_type: c.type, dtype: c.dtype })),
        ...t.flat.filter((c) => c.includes('.')).map((p) => {
          const k = Object.values(t.meta.jsonb_keys).flat().find((x) => x.path === p)!
          return { column: p, source: 'jsonb' as const, pg_type: `jsonb ${k.type}`, dtype: k.dtype ?? 'object' }
        })]
      const ci = items.map((it) => {
        const nn = it.column === 'record' ? total : t.rows.filter((r) => (r[it.column] ?? null) !== null).length
        return { ...it, non_null: nn, null: total - nn }
      })
      const sql = `SELECT COUNT(*) AS "(전체 행)", ${items.map((i) => `COUNT(${i.column === 'record' ? 'record' : sqlExprOf(i.column)}) AS "${i.column}"`).join(', ')} FROM ${t.meta.name}${where(t.meta, runId)} LIMIT 1000`
      return delay(view(t, runId, ['#', '열', 'Non-Null Count', 'Null', 'Dtype', 'PG 타입'],
        ci.map((c, i) => [i, c.column, c.non_null, c.null, c.dtype, c.pg_type]), sql, 'df.info()',
        "count(열)은 NULL을 빼고 센다 — MSSQL·Oracle 같음. jsonb 키는 MSSQL·Oracle에서 JSON_VALUE(record, '$.key')로 바꾼다. Null = 전체 행 − Non-Null(키가 없거나 JSON null).",
        { rows_total: total, columns_info: ci, row_count: 1 }))
    },
    async describe(table, column, runId = DEFAULT_RUN_ID) {
      const t = pick(table)
      const targets = column ? [column] : t.meta.columns.filter((c) => c.kind === 'numeric').map((c) => c.name)
      const kind = kindOf(t, targets[0]!)
      const w = where(t.meta, runId)
      let stats: string[]
      let rowsByStat: Record<string, Cell[]> = {}
      let sql: string
      let note: string
      if (kind === 'numeric') {
        stats = ['count', 'mean', 'std', 'min', '25%', '50%', '75%', 'max']
        for (const s of stats) rowsByStat[s] = []
        for (const p of targets) {
          const v = values(t, p).filter((x): x is string | number => x !== null).map(Number).sort((a, b) => a - b)
          const mean = v.reduce((a, b) => a + b, 0) / (v.length || 1)
          const std = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, v.length - 1))
          const vals: Cell[] = [v.length, mean, std, v[0] ?? null, quantile(v, 0.25), quantile(v, 0.5), quantile(v, 0.75), v[v.length - 1] ?? null]
          stats.forEach((s, i) => rowsByStat[s]!.push(vals[i]!))
        }
        sql = `SELECT ${targets.map((p) => {
          const e = expr(p, true)
          return `COUNT(${e}) AS "${p}|count", AVG(${e}) AS "${p}|mean", STDDEV_SAMP(${e}) AS "${p}|std", MIN(${e}) AS "${p}|min", ` +
            ['0.25', '0.5', '0.75'].map((q, i) => `PERCENTILE_CONT(${q}) WITHIN GROUP (ORDER BY ${e}) AS "${p}|${['25%', '50%', '75%'][i]}"`).join(', ') +
            `, MAX(${e}) AS "${p}|max"`
        }).join(', ')} FROM ${t.meta.name}${w} LIMIT 1000`
        note = 'std = 표본 표준편차(pandas 기본 ddof=1과 같음). MSSQL: AVG(정수 열은 정수로 나옴 → CAST(x AS float)) · STDEV · PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY x) OVER ()(MSSQL은 OVER 필수 — 집계형 없음). Oracle: AVG · STDDEV(표본) · PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY x)(집계형 가능).'
      } else if (kind === 'datetime') {
        stats = ['count', 'unique', 'min', 'max']
        const v = values(t, targets[0]!).filter((x) => x !== null).map(String).sort()
        rowsByStat = { count: [v.length], unique: [new Set(v).size], min: [v[0] ?? null], max: [v[v.length - 1] ?? null] }
        const e = expr(targets[0]!)
        sql = `SELECT COUNT(${e}) AS "${targets[0]}|count", COUNT(DISTINCT ${e}) AS "${targets[0]}|unique", MIN(${e}) AS "${targets[0]}|min", MAX(${e}) AS "${targets[0]}|max" FROM ${t.meta.name}${w} LIMIT 1000`
        note = '시각 열: min·max = 처음·마지막. MSSQL datetimeoffset · Oracle TIMESTAMP WITH TIME ZONE, 함수는 같다.'
      } else {
        stats = ['count', 'unique', 'top', 'freq']
        const v = values(t, targets[0]!).filter((x) => x !== null).map(String)
        const cnt = new Map<string, number>()
        for (const x of v) cnt.set(x, (cnt.get(x) ?? 0) + 1)
        const top = [...cnt.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0]
        rowsByStat = { count: [v.length], unique: [cnt.size], top: [top?.[0] ?? null], freq: [top?.[1] ?? null] }
        const p = targets[0]!
        sql = `WITH t AS (SELECT ${expr(p)} AS v FROM ${t.meta.name}${w}), s AS (SELECT COUNT(v) AS "count", COUNT(DISTINCT v) AS "unique" FROM t), m AS (SELECT v AS "top", COUNT(*) AS "freq" FROM t WHERE v IS NOT NULL GROUP BY v ORDER BY COUNT(*) DESC, v LIMIT 1) SELECT s."count" AS "${p}|count", s."unique" AS "${p}|unique", m."top" AS "${p}|top", m."freq" AS "${p}|freq" FROM s LEFT JOIN m ON TRUE LIMIT 1000`
        note = '글자 열: top = 가장 많은 값, freq = 그 횟수. MSSQL: m 부분을 SELECT TOP (1) v, COUNT(*) … ORDER BY COUNT(*) DESC, LEFT JOIN … ON 1 = 1(ON TRUE 없음) · Oracle: FETCH FIRST 1 ROWS ONLY, ON 1 = 1.'
      }
      if (targets.some((p) => p.includes('.'))) note += " jsonb 키 → JSON_VALUE(record, '$.key'), 숫자 키는 CAST(… AS float)(MSSQL) / TO_NUMBER(…)(Oracle)."
      const pandas = column ? `df["${column}"].describe()` : `df[[${targets.map((x) => `"${x}"`).join(', ')}]].describe()  # 숫자 열(jsonb 키 제외)`
      return delay(view(t, runId, ['', ...targets], stats.map((s) => [s, ...rowsByStat[s]!]), sql, pandas, note, {
        column: column ?? null, kind, row_count: 1,
        stats: targets.map((p, i) => ({ column: p, ...Object.fromEntries(stats.map((s) => [s, rowsByStat[s]![i] ?? null])) })),
      }))
    },
    async valueCounts(table, column, top = 20, runId = DEFAULT_RUN_ID) {
      const t = pick(table)
      const kind = kindOf(t, column)
      if (kind === 'json') throw new SchemaApiError('jsonb 객체는 value_counts 불가 — 키를 지정', 400, 'BAD_REQUEST')
      const v = values(t, column).filter((x) => x !== null)
      const cnt = new Map<string, { v: Cell; n: number }>()
      for (const x of v) {
        const k = String(x)
        cnt.set(k, { v: x, n: (cnt.get(k)?.n ?? 0) + 1 })
      }
      const rows = [...cnt.values()].sort((a, b) => b.n - a.n || String(a.v).localeCompare(String(b.v))).slice(0, top)
        .map((x) => [x.v, x.n, Math.round((x.n / v.length) * 1e4) / 1e4] as Cell[])
      const e = expr(column)
      const sql = `SELECT ${e} AS "${column}", COUNT(*) AS "count", ROUND(CAST(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER () AS DECIMAL), 4) AS "proportion" FROM ${t.meta.name}${where(t.meta, runId, `${e} IS NOT NULL`)} GROUP BY ${e} ORDER BY COUNT(*) DESC, ${e} LIMIT ${top}`
      let note = `MSSQL: SELECT TOP (${top}) … ORDER BY COUNT(*) DESC · Oracle: … FETCH FIRST ${top} ROWS ONLY. GROUP BY 에는 열 번호(GROUP BY 1) 대신 식을 그대로 쓴다(MSSQL 문법에 열 번호 없음). SUM(COUNT(*)) OVER () 비율 계산은 MSSQL·Oracle 같음(MSSQL 정수 나눗셈 주의 → * 1.0). NULL은 뺌 = pandas dropna=True.`
      if (column.includes('.')) note += " jsonb 키 → JSON_VALUE(record, '$.key')."
      return delay(view(t, runId, [column, 'count', 'proportion'], rows, sql,
        `df["${column}"].value_counts().head(${top})  # 비율: value_counts(normalize=True)`, note, { column, top }))
    },
  }
}

/** 기본: VITE_MOCK(설정 USE_MOCK)에 따라 목업·실제를 고른다 */
export function createSchemaApi(opts: { mock?: boolean; base?: string; fetchFn?: typeof fetch } = {}): SchemaApi {
  return (opts.mock ?? USE_MOCK) ? createMockSchemaApi() : createRealSchemaApi(opts.base, opts.fetchFn)
}
