/**
 * 목업 SQL 창(VITE_MOCK=true) — 검사 규칙은 fmc-agent SQL 검사기·fmc-data `POST /fmc/sql`과 같게 흉내 낸다(W1-P3-06 §3-1):
 *   SELECT(WITH) 1문장 · 쓰기·변경 키워드 없음 · 허용 스키마 bronze·silver·gold·ops · LIMIT ≤ 1,000(없으면 1,000을 붙임).
 *   거절이면 DB 호출 0회(FMC-F010-AC1) — 목업은 실행 함수를 부르지 않는다.
 * 실행은 SQL 엔진이 없으므로: '실무에서 쓰는 SQL' 예시와 글자가 같으면 시뮬레이터 값으로 계산한 결과,
 *   그 밖은 FROM 첫 표의 앞 N행(WHERE·GROUP BY 미적용)을 돌려주고 x_note 로 알린다. 실제 결과는 VITE_MOCK=false(fmc_ro 실행).
 * 표 silver.wafer_summary 는 목업 가정 이름이다(실제 표 이름은 fmc-data·sql_examples.json 기준).
 */
import type { SqlExample, SqlOutcome, SqlResult } from '../types'
import { MockFmc, SENSORS, STEPS } from './sim'

export const ALLOWED_SCHEMAS = ['bronze', 'silver', 'gold', 'ops']
export const MAX_LIMIT = 1000
const WRITE_WORDS = /\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|COPY|MERGE|CALL|VACUUM|REINDEX|LOCK|INTO|SET|COMMENT|EXECUTE|DO)\b/i

export type SqlCheck = { ok: true; sql: string } | { ok: false; reason: string }

/** SQL 검사 — 통과하면 실행할 SQL(LIMIT 붙임), 아니면 거절 사유 */
export function checkSql(input: string): SqlCheck {
  const noComments = input.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/--[^\n]*/g, ' ')
  const body = noComments.trim().replace(/;\s*$/, '').trim()
  if (!body) return { ok: false, reason: '빈 SQL' }
  const noStrings = body.replace(/'(?:[^']|'')*'/g, "''")
  if (noStrings.includes(';')) return { ok: false, reason: '문장 1개만 실행(세미콜론 뒤 두 번째 문장)' }
  const first = noStrings.match(/^\s*([A-Za-z]+)/)?.[1]?.toUpperCase() ?? ''
  if (first !== 'SELECT' && first !== 'WITH') return { ok: false, reason: `SELECT만 허용(첫 단어 ${first || '없음'})` }
  const w = noStrings.match(WRITE_WORDS)
  if (w) return { ok: false, reason: `쓰기·변경 키워드 '${w[1]!.toUpperCase()}' 포함` }
  // FROM 뒤가 표가 아닌 함수 인자(extract(epoch FROM ts) 등)는 뺀다
  const scan = noStrings.replace(/\b(extract|substring|trim|overlay|position)\s*\([^)]*\)/gi, ' x ')
  const ctes = [...scan.matchAll(/\b([a-z_][a-z0-9_]*)\s+AS\s*\(/gi)].map((m) => m[1]!.toLowerCase())
  for (const m of scan.matchAll(/\b(?:FROM|JOIN)\s+([a-z_][a-z0-9_]*)(\s*\.\s*([a-z_][a-z0-9_]*))?(\s*\()?/gi)) {
    const [, a, dotted, , call] = m
    if (call) continue // 함수(generate_series 등)
    if (dotted) {
      const schema = a!.toLowerCase()
      if (!ALLOWED_SCHEMAS.includes(schema)) return { ok: false, reason: `허용 스키마 밖: ${schema}(허용: ${ALLOWED_SCHEMAS.join('·')})` }
    } else if (!ctes.includes(a!.toLowerCase())) {
      return { ok: false, reason: `표 이름에 스키마를 붙이세요: ${a}(허용: ${ALLOWED_SCHEMAS.join('·')})` }
    }
  }
  const lim = [...noStrings.matchAll(/\bLIMIT\s+(\d+)/gi)].at(-1)
  if (lim && Number(lim[1]) > MAX_LIMIT) return { ok: false, reason: `LIMIT ${lim[1]} — 상한 ${MAX_LIMIT.toLocaleString()}행 초과` }
  return { ok: true, sql: lim ? body : `${body}\nLIMIT ${MAX_LIMIT}` }
}

const norm = (s: string) => s.replace(/\s+/g, ' ').trim().replace(/;$/, '').toLowerCase()
const r2 = (v: number, d = 3) => Number(v.toFixed(d))

/* ── 예시(목업) — 실제는 GET /api/fmc/sql/examples(app/data/seed/sql_examples.json) ── */
type Gen = (sim: MockFmc) => { columns: string[]; rows: SqlResult['rows'] }
interface MockExample extends SqlExample { gen?: Gen }

const trendRows = (sim: MockFmc, eq: string, svid: number, n: number) => sim.trend(eq, svid, n).points

export const MOCK_EXAMPLES: MockExample[] = [
  {
    id: 'ex-fresh', kind: 'sql', title: '장비별 마지막 수신·경과(초)',
    text: "SELECT equipment_id, max(received_ts) AS last_rx,\n       extract(epoch FROM now() - max(received_ts))::int AS age_s\nFROM bronze.heartbeat\nWHERE run_id = 'live'\nGROUP BY equipment_id\nORDER BY age_s DESC\nLIMIT 100",
    purpose: '데이터 신선도 — 어느 장비가 오래 조용한지', practice_note: '교대 시작 때·알람 직후 첫 확인. 15초 × 2 = 30초 넘으면 지연, × 5 = 75초 넘으면 끊김',
    gen: (sim) => ({ columns: ['equipment_id', 'last_rx', 'age_s'], rows: sim.equipment().sort((a, b) => b.last_rx_age_s - a.last_rx_age_s).map((e) => [e.equipment_id, new Date(Date.now() - e.last_rx_age_s * 1000).toISOString(), e.last_rx_age_s]) }),
  },
  {
    id: 'ex-trend', kind: 'sql', title: 'EQP-05 히터 출력 웨이퍼 평균 추세(최근 50매)',
    text: "SELECT wafer_ts, wafer_id, stat_mean\nFROM silver.wafer_summary\nWHERE equipment_id = 'EQP-05' AND svid = 1010\nORDER BY wafer_ts DESC\nLIMIT 50",
    purpose: '웨이퍼 요약값 추세 — 드리프트·계단 변화', practice_note: 'FDC Item 1개를 Lot 넘어 볼 때. 기준선 ±3σ와 같이 본다',
    gen: (sim) => ({ columns: ['wafer_ts', 'wafer_id', 'stat_mean'], rows: trendRows(sim, 'EQP-05', 1010, 50).reverse().map((p) => [p.ts, p.wafer_id, r2(p.value)]) }),
  },
  {
    id: 'ex-lot', kind: 'sql', title: 'Lot별 평균·표준편차(EQP-05 히터 출력)',
    text: "SELECT lot_id, count(*) AS wafers, avg(stat_mean) AS mean, stddev(stat_mean) AS sd\nFROM silver.wafer_summary\nWHERE equipment_id = 'EQP-05' AND svid = 1010\nGROUP BY lot_id\nORDER BY lot_id\nLIMIT 100",
    purpose: 'Lot 간 차이 — 원자재·레시피 변경 영향', practice_note: 'Lot 바뀐 뒤 값이 달라졌다는 문의가 오면',
    gen: (sim) => {
      const by = new Map<string, number[]>()
      for (const p of trendRows(sim, 'EQP-05', 1010, 120)) by.set(p.lot_id, [...(by.get(p.lot_id) ?? []), p.value])
      return { columns: ['lot_id', 'wafers', 'mean', 'sd'], rows: [...by].map(([lot, v]) => { const m = v.reduce((a, b) => a + b, 0) / v.length; return [lot, v.length, r2(m), r2(Math.sqrt(v.reduce((a, b) => a + (b - m) ** 2, 0) / Math.max(1, v.length - 1)), 4)] }) }
    },
  },
  {
    id: 'ex-dev', kind: 'sql', title: '기준선 대비 ±3σ 밖 웨이퍼(전 장비·전 센서)',
    text: "SELECT s.equipment_id, s.wafer_id, s.svid, round(((s.stat_mean - b.mean) / b.sigma)::numeric, 2) AS z\nFROM silver.wafer_summary s\nJOIN silver.baseline b USING (equipment_id, svid)\nWHERE abs((s.stat_mean - b.mean) / b.sigma) > 3\nORDER BY s.wafer_ts DESC\nLIMIT 200",
    purpose: '기준선 이탈 점 목록', practice_note: '알람 규칙(연속·EWMA)에 걸리기 전 개별 이탈 확인',
    gen: (sim) => ({ columns: ['equipment_id', 'wafer_id', 'svid', 'z'], rows: sim.equipment().flatMap((e) => SENSORS.flatMap((s) => { const t = sim.trend(e.equipment_id, s.svid, 50); return t.points.filter((p) => p.flagged).map((p) => [e.equipment_id, p.wafer_id, s.svid, r2((p.value - t.baseline.mean) / t.baseline.sigma, 2)]) })) }),
  },
  {
    id: 'ex-alarm', kind: 'sql', title: '오늘 장비별 알람 건수',
    text: "SELECT equipment_id, count(*) AS alarms\nFROM ops.alert\nWHERE at_ts >= date_trunc('day', now())\n  AND to_state NOT IN ('ok', 'normal')\nGROUP BY equipment_id\nORDER BY alarms DESC\nLIMIT 100",
    purpose: '알람 집계', practice_note: '일일 보고·Alarm Tuning 대상 장비 고를 때',
    gen: (sim) => { const by = new Map<string, number>(); for (const a of sim.alertsList()) if (!['ok', 'normal'].includes(a.to_state)) by.set(a.equipment_id, (by.get(a.equipment_id) ?? 0) + 1); return { columns: ['equipment_id', 'alarms'], rows: [...by].sort((a, b) => b[1] - a[1]) } },
  },
  {
    id: 'ex-tttm', kind: 'sql', title: '장비 간 비교(TTTM) — 히터 출력 최근 20매',
    text: "SELECT equipment_id, avg(stat_mean) AS mean\nFROM (\n  SELECT equipment_id, stat_mean,\n         row_number() OVER (PARTITION BY equipment_id ORDER BY wafer_ts DESC) AS rn\n  FROM silver.wafer_summary WHERE svid = 1010\n) t\nWHERE rn <= 20\nGROUP BY equipment_id\nORDER BY equipment_id\nLIMIT 100",
    purpose: '같은 레시피 장비끼리 매칭(Tool-To-Tool Matching)', practice_note: 'PM 뒤·장비 추가 뒤 매칭 점검. 라인 평균에서 2σ 넘게 떨어진 장비부터',
    gen: (sim) => ({ columns: ['equipment_id', 'mean', 'delta_sigma'], rows: sim.tttm(1010).map((r) => [r.equipment_id, r2(r.mean), r2(r.delta_sigma, 2)]) }),
  },
  {
    id: 'ex-delay', kind: 'sql', title: '수집 지연(받은 시각 − 발생 시각) 장비별 p95',
    text: "SELECT equipment_id,\n       percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM received_ts - event_ts)) AS p50_s,\n       percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM received_ts - event_ts)) AS p95_s\nFROM bronze.trace\nWHERE received_ts >= now() - interval '1 hour'\nGROUP BY equipment_id\nORDER BY p95_s DESC\nLIMIT 100",
    purpose: '수집 지연 분포', practice_note: '"데이터가 늦게 온다" 문의 때. 끊김 전 지연이 먼저 늘어나는지',
    gen: (sim) => ({ columns: ['equipment_id', 'p50_s', 'p95_s'], rows: sim.equipment().map((e) => [e.equipment_id, r2(0.3 + (e.state === 'delayed' ? 38 : 0), 1), r2(0.9 + (e.state === 'delayed' ? 41 : 0), 1)]) }),
  },
  {
    id: 'ex-missing', kind: 'sql', title: '웨이퍼별 결측 샘플 수(EQP-03 최근 10매)',
    text: "SELECT record->>'wafer_id' AS wafer_id, count(*) FILTER (WHERE value IS NULL) AS missing, count(*) AS samples\nFROM bronze.trace\nWHERE equipment_id = 'EQP-03'\nGROUP BY 1\nORDER BY max(event_ts) DESC\nLIMIT 10",
    purpose: 'Data Validation — 결측', practice_note: '전처리 결측 보간 전에 결측이 몇 개인지 먼저 본다',
    gen: (sim) => {
      const pts = sim.trend('EQP-03', 1001, 10).points
      return { columns: ['wafer_id', 'missing', 'samples'], rows: pts.reverse().map((p) => { const idx = sim.waferIndex('EQP-03', p.wafer_id); const raw = SENSORS.flatMap((s) => sim.rawSamples('EQP-03', s.svid, idx)); return [p.wafer_id, raw.filter((x) => x.v === null).length, raw.length] }) }
    },
  },
  {
    id: 'ex-fp', kind: 'sql', title: '알람 뒤 정상 복귀까지 걸린 시간(FP 확인)',
    text: "SELECT a.equipment_id, a.at_ts AS alarm_at, min(b.at_ts) AS clear_at,\n       extract(epoch FROM min(b.at_ts) - a.at_ts)::int AS dur_s\nFROM ops.alert a\nJOIN ops.alert b ON b.equipment_id = a.equipment_id AND b.at_ts > a.at_ts AND b.to_state IN ('ok', 'normal')\nWHERE a.to_state NOT IN ('ok', 'normal')\nGROUP BY a.equipment_id, a.at_ts\nORDER BY a.at_ts DESC\nLIMIT 100",
    purpose: '오경보(FP) 후보 — 짧게 울리고 바로 풀린 알람', practice_note: 'FP%가 오를 때 규칙·한계(Limit) 조정 근거',
    gen: (sim) => {
      const al = [...sim.alertsList()].reverse()
      const rows: SqlResult['rows'] = []
      al.forEach((a, i) => { if (['ok', 'normal'].includes(a.to_state)) return; const b = al.slice(i + 1).find((x) => x.equipment_id === a.equipment_id && ['ok', 'normal'].includes(x.to_state)); if (b) rows.push([a.equipment_id, a.at_ts, b.at_ts, Math.round((Date.parse(b.at_ts) - Date.parse(a.at_ts)) / 1000)]) })
      return { columns: ['equipment_id', 'alarm_at', 'clear_at', 'dur_s'], rows: rows.reverse() }
    },
  },
  {
    id: 'ex-step', kind: 'sql', title: 'Step별 요약(EQP-05 최근 웨이퍼 히터 출력)',
    text: "SELECT record->>'step_id' AS step_id, count(*) AS n, avg(value) AS mean, max(value) AS max, min(value) AS min\nFROM bronze.trace\nWHERE equipment_id = 'EQP-05' AND svid = 1010\n  AND record->>'wafer_id' = (SELECT max(record->>'wafer_id') FROM bronze.trace WHERE equipment_id = 'EQP-05')\nGROUP BY 1\nORDER BY 1\nLIMIT 10",
    purpose: 'Step 요약 통계 — FDC Item 만들기 전 확인', practice_note: '어느 Step 값을 판정에 쓸지 정할 때',
    gen: (sim) => {
      const last = sim.trend('EQP-05', 1010, 1).points[0]!
      const raw = sim.rawSamples('EQP-05', 1010, sim.waferIndex('EQP-05', last.wafer_id)).filter((x) => x.v !== null)
      return { columns: ['step_id', 'n', 'mean', 'max', 'min'], rows: STEPS.map((st) => { const v = raw.filter((x) => x.step === st.step_id).map((x) => x.v as number); return [st.step_id, v.length, r2(v.reduce((a, b) => a + b, 0) / v.length), r2(Math.max(...v)), r2(Math.min(...v))] }) }
    },
  },
  { id: 'q-diag', kind: 'question', title: '끊긴 구간 진단', text: '3번 설비 데이터가 안 와요', purpose: '수집 경로 진단', practice_note: '설비 담당 전화 받았을 때' },
  { id: 'q-count', kind: 'question', title: '알람 건수 조회', text: '어제 Step5 알람이 몇 건이에요?', purpose: 'NL2SQL 조회', practice_note: '보고 숫자 확인' },
  { id: 'q-proto', kind: 'question', title: '프로토콜 설명', text: '이벤트 보고 메시지가 뭐예요?', purpose: '문서 근거 답', practice_note: '신입 지원 인력 교육' },
  { id: 'q-tttm', kind: 'question', title: '장비 간 차이', text: 'EQP-05 히터 출력이 다른 장비보다 높은 이유는?', purpose: 'TTTM 근거 찾기', practice_note: 'PM 뒤 매칭 점검' },
]

export function exampleList(): SqlExample[] {
  return MOCK_EXAMPLES.map(({ gen: _g, ...x }) => x)
}

/* ── 그 밖 SQL: FROM 첫 표 앞 N행 ───────────────────────────── */
const TABLES: Record<string, Gen> = {
  'bronze.heartbeat': (sim) => ({ columns: ['equipment_id', 'hop_id', 'hb_kind', 'received_ts'], rows: sim.equipment().flatMap((e) => sim.path(e.equipment_id).hops.filter((h) => h.kind !== 'stage').map((h) => [e.equipment_id, h.id, h.kind, new Date(Date.now() - h.age_s * 1000).toISOString()])) }),
  'bronze.trace': (sim) => { const t = sim.trace('EQP-01', sim.trend('EQP-01', 1001, 1).points[0]!.wafer_id, 1001, 'raw'); return { columns: ['equipment_id', 'svid', 'value', 'event_ts', 'step_id'], rows: t.points.map((p) => ['EQP-01', 1001, p.value === null ? null : r2(p.value), p.ts, p.step_id]) } },
  'ops.alert': (sim) => ({ columns: ['alert_id', 'at_ts', 'equipment_id', 'hop_id', 'from_state', 'to_state', 'message'], rows: sim.alertsList().map((a) => [a.alert_id, a.at_ts, a.equipment_id, a.hop_id, a.from_state, a.to_state, a.message]) }),
  'silver.wafer_summary': (sim) => ({ columns: ['equipment_id', 'wafer_id', 'svid', 'stat_mean', 'wafer_ts'], rows: sim.equipment().flatMap((e) => sim.trend(e.equipment_id, 1001, 20).points.map((p) => [e.equipment_id, p.wafer_id, 1001, r2(p.value), p.ts])) }),
}

export function runMockSql(sim: MockFmc, sql: string): SqlOutcome {
  const t0 = performance.now()
  const chk = checkSql(sql)
  if (!chk.ok) return { ok: false, status: 400, error: { code: 'SQL_REJECTED', reason: chk.reason } }
  const ex = MOCK_EXAMPLES.find((x) => x.gen && norm(x.text) === norm(sql))
  let out: ReturnType<Gen>
  let note: string | undefined
  if (ex?.gen) out = ex.gen(sim)
  else {
    const table = chk.sql.match(/\b(?:FROM|JOIN)\s+([a-z_]+\.[a-z_]+)/i)?.[1]?.toLowerCase() ?? ''
    const gen = TABLES[table]
    if (!gen) return { ok: false, status: 400, error: { code: 'SQL_ERROR', reason: `relation "${table || '?'}" does not exist(목업 표: ${Object.keys(TABLES).join(', ')})` } }
    out = gen(sim)
    note = `목업 실행: ${table} 앞 행만(WHERE·GROUP BY 미적용). 실제 결과는 실연동(fmc_ro)`
  }
  const limit = Number([...chk.sql.matchAll(/\bLIMIT\s+(\d+)/gi)].at(-1)?.[1] ?? MAX_LIMIT)
  const rows = out.rows.slice(0, limit)
  return {
    ok: true,
    result: { columns: out.columns, rows, row_count: rows.length, truncated: out.rows.length > limit, elapsed_ms: Math.max(1, Math.round(performance.now() - t0)), executed_sql: chk.sql, ...(note ? { x_note: note } : {}) },
  }
}

