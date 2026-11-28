/**
 * 스키마 브라우저 API(W1-P3-06 G) — 목업이 실제(fmc-data)와 같은 모양을 내는지, 실제 클라이언트가 계약 경로·쿼리를 부르는지.
 */
import { describe, expect, it, vi } from 'vitest'
import { createMockSchemaApi, createRealSchemaApi, SchemaApiError, sqlExprOf } from './schemaApi'

const VIEW_KEYS = ['table', 'run_id', 'result', 'row_count', 'truncated', 'elapsed_ms', 'executed_sql', 'pandas', 'mssql_oracle_note', 'simulated']

describe('목업 schemaApi', () => {
  const api = createMockSchemaApi()
  it('schema — 표 3개·열·jsonb 키·빈 스키마', async () => {
    const s = await api.schema()
    expect(s.tables.map((t) => t.name)).toEqual(['bronze.heartbeat', 'bronze.trace', 'ops.alert'])
    expect(s.empty_schemas).toEqual(['gold', 'silver'])
    const trace = s.tables.find((t) => t.name === 'bronze.trace')!
    expect(trace.columns.map((c) => c.name)).toContain('record')
    expect(trace.jsonb_keys.record!.map((k) => k.key)).toContain('sensor_name')
    expect(trace.jsonb_keys.record![0]!.sql).toBe("record ->> 'sensor_name'")
    expect(trace.run_rows).toBeGreaterThan(1000)
  })
  it('head — 최신순, jsonb 키를 열로, SQL·pandas·MSSQL 메모', async () => {
    const v = await api.head('bronze.trace', 10)
    for (const k of VIEW_KEYS) expect(v).toHaveProperty(k)
    expect(v.row_count).toBe(10)
    expect(v.result.columns).toContain('record.sensor_name')
    expect(v.result.columns).not.toContain('record.source') // 객체 키는 펼치지 않음(서버와 같음)
    expect(v.executed_sql).toMatch(/WHERE run_id = 'live' ORDER BY received_ts DESC LIMIT 10$/)
    expect(v.pandas).toContain('df.sort_values("received_ts", ascending=False).head(10)')
    expect(v.mssql_oracle_note).toContain('TOP (10)')
    const ts = v.result.rows.map((r) => String(r[v.result.columns.indexOf('received_ts')]))
    expect([...ts].sort().reverse()).toEqual(ts)
  })
  it('info — Non-Null + Null = 전체', async () => {
    const v = await api.info('bronze.trace')
    expect(v.result.columns).toEqual(['#', '열', 'Non-Null Count', 'Null', 'Dtype', 'PG 타입'])
    for (const c of v.columns_info!) expect(c.non_null + c.null).toBe(v.rows_total)
    expect(v.columns_info!.find((c) => c.column === 'value')!.null).toBeGreaterThanOrEqual(0)
  })
  it('describe — 숫자 8통계, 글자 4통계, 열 없으면 숫자 열 전부', async () => {
    const n = await api.describe('bronze.trace', 'value')
    expect(n.result.rows.map((r) => r[0])).toEqual(['count', 'mean', 'std', 'min', '25%', '50%', '75%', 'max'])
    const s = n.stats![0]!
    expect(Number(s.min)).toBeLessThanOrEqual(Number(s['50%'])); expect(Number(s['50%'])).toBeLessThanOrEqual(Number(s.max))
    const t = await api.describe('bronze.trace', 'record.sensor_name')
    expect(t.result.rows.map((r) => r[0])).toEqual(['count', 'unique', 'top', 'freq'])
    expect(t.stats![0]!.unique).toBe(11)
    const all = await api.describe('bronze.trace', null)
    expect(all.result.columns).toEqual(['', 'svid', 'value'])
  })
  it('value_counts — 내림차순·비율 합 ≤ 1, 없는 열은 400', async () => {
    const v = await api.valueCounts('bronze.trace', 'record.sensor_name', 5)
    expect(v.result.columns).toEqual(['record.sensor_name', 'count', 'proportion'])
    expect(v.row_count).toBe(5)
    const counts = v.result.rows.map((r) => Number(r[1]))
    expect([...counts].sort((a, b) => b - a)).toEqual(counts)
    expect(v.executed_sql).toContain("GROUP BY record ->> 'sensor_name'")
    await expect(api.valueCounts('bronze.trace', 'nope')).rejects.toMatchObject({ status: 400 })
    await expect(api.head('bronze.nope')).rejects.toBeInstanceOf(SchemaApiError)
  })
  it('sqlExprOf — jsonb 경로는 ->> 식, 일반 열은 이름', () => {
    expect(sqlExprOf('record.lot_id')).toBe("record ->> 'lot_id'")
    expect(sqlExprOf('value')).toBe('value')
  })
})

describe('실제 schemaApi', () => {
  it('계약 경로·쿼리로 부르고, 오류 본문의 code·message를 올린다', async () => {
    const calls: string[] = []
    const fetchFn = vi.fn(async (url: RequestInfo | URL) => {
      calls.push(String(url))
      if (String(url).includes('nope')) {
        return new Response(JSON.stringify({ code: 'NOT_FOUND', message: '표 없음', request_id: 'r' }), { status: 404 })
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 })
    }) as unknown as typeof fetch
    const api = createRealSchemaApi('/api/fmc', fetchFn)
    await api.schema()
    await api.head('bronze.trace', 10)
    await api.info('ops.alert', 'e2e-sample')
    await api.describe('bronze.trace', null)
    await api.describe('bronze.trace', 'value')
    await api.valueCounts('bronze.trace', 'record.sensor_name', 20)
    expect(calls).toEqual([
      '/api/fmc/schema?run_id=live',
      '/api/fmc/schema/bronze.trace/head?n=10&run_id=live',
      '/api/fmc/schema/ops.alert/info?run_id=e2e-sample',
      '/api/fmc/schema/bronze.trace/describe?run_id=live',
      '/api/fmc/schema/bronze.trace/describe?column=value&run_id=live',
      '/api/fmc/schema/bronze.trace/value_counts?column=record.sensor_name&top=20&run_id=live',
    ])
    await expect(api.head('bronze.nope')).rejects.toMatchObject({ status: 404, code: 'NOT_FOUND', message: '표 없음' })
  })
})
