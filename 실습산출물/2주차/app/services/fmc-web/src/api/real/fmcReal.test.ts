/**
 * 실제 클라이언트(VITE_MOCK=false) — 경로·본문(§3)과 거절 처리. fetch 를 가짜로 바꿔 부른 주소·메서드·본문을 본다.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { normAlert, normEquipment, realLive } from './fmcReal'

const calls: { url: string; init?: RequestInit }[] = []
function fake(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init })
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }))
}
afterEach(() => {
  vi.unstubAllGlobals()
  calls.length = 0
})

describe('시연 제어', () => {
  it('inject → POST /api/demo/inject {equipment_id, kind}', async () => {
    fake(200, { running: true, wafer_period_s: 15, injected: [{ equipment_id: 'EQP-05', kind: 'A06', since: 'x' }] })
    const r = await realLive.inject('EQP-05', 'A06')
    expect(calls[0]!.url).toBe('/api/demo/inject')
    expect(calls[0]!.init?.method).toBe('POST')
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({ equipment_id: 'EQP-05', kind: 'A06' })
    expect(r.injected[0]!.kind).toBe('A06')
  })
  it('clear → POST /api/demo/clear {equipment_id}', async () => {
    fake(200, { running: true, wafer_period_s: 15, injected: [] })
    await realLive.clear('EQP-03')
    expect([calls[0]!.url, JSON.parse(String(calls[0]!.init?.body))]).toEqual(['/api/demo/clear', { equipment_id: 'EQP-03' }])
  })
  it('clear(장비, 종류) → 그 주입 하나만 {equipment_id, kind}, clear() → 전체 {}', async () => {
    fake(200, { running: true, wafer_period_s: 15, injected: [] })
    await realLive.clear('EQP-03', 'A08')
    await realLive.clear()
    expect(calls.map((c) => JSON.parse(String(c.init?.body)))).toEqual([{ equipment_id: 'EQP-03', kind: 'A08' }, {}])
  })
})

describe('값 판정(동시 다발, 0.3.0)', () => {
  it('GET /api/fmc/equipment/{id}/judgement → anomalies 계통 전부(계통·시작·영향 웨이퍼·판정 센서)', async () => {
    fake(200, {
      equipment_id: 'EQP-03', as_of: 't', alarm: true, rule: 'sigma5_single', simulated: true,
      anomalies: [
        { equipment_id: 'EQP-03', classification: { label: 'MFC 이상(NH3)', similarity: 0.9 }, sensor: 'NH3_FLOW', svid: 2001, value: 81.8, expected: 80, rule: 'sigma5_single', recommended_action: '장비 정지 · MFC 점검', group: 'gas', since: '2026-11-28T01:00:00Z', affected_wafers: ['W1', 'W2'], sensors: [{ svid: 2001, name: 'NH3_FLOW', value: 81.8, expected: 80, z: 6 }] },
        { equipment_id: 'EQP-03', classification: { label: '온도 제어 이상', similarity: 0.8 }, sensor: 'HTR_PV', svid: 1004, value: 351, expected: 350, rule: 'ewma', recommended_action: '장비 정지 · 히터 점검', group: 'thermal', since: '2026-11-28T01:00:10Z', affected_wafers: ['W2'], sensors: [{ svid: 1004, z: 5.9, value: 351, expected: 350 }, { svid: 1010, z: -3.2, value: 39, expected: 40 }] },
      ],
    })
    const r = await realLive.judgement('EQP-03')
    expect(calls[0]!.url).toBe('/api/fmc/equipment/EQP-03/judgement')
    expect(r.map((v) => [v.group, v.classification, v.svid, v.since, v.affected_wafers.length])).toEqual([
      ['gas', 'MFC 이상(NH3)', 2001, '2026-11-28T01:00:00Z', 2],
      ['thermal', '온도 제어 이상', 1004, '2026-11-28T01:00:10Z', 1],
    ])
    expect(r[1]!.sensors!.map((x) => x.svid)).toEqual([1004, 1010])
    expect(r[1]!.z).toBe(5.9)
  })
})

describe('SQL·조회 경로', () => {
  it('POST /api/fmc/sql 400 {code, reason} → 거절 결과(예외 아님)', async () => {
    fake(400, { code: 'SQL_REJECTED', reason: "쓰기 키워드 'DELETE'" })
    const r = await realLive.runSql('DELETE FROM ops.alert')
    expect(calls[0]!.url).toBe('/api/fmc/sql')
    expect(r).toEqual({ ok: false, status: 400, error: { code: 'SQL_REJECTED', reason: "쓰기 키워드 'DELETE'" } })
  })
  it('trend·trace 쿼리 문자열', async () => {
    fake(200, {})
    await realLive.trend('EQP-05', 9701, 100, 'pre')
    await realLive.trace('EQP-05', 'LOT-1-W02', 1001, 'raw')
    expect(calls.map((c) => c.url)).toEqual([
      '/api/fmc/equipment/EQP-05/trend?svid=9701&wafers=100&mode=pre',
      '/api/fmc/equipment/EQP-05/wafers/LOT-1-W02/trace?svid=1001&mode=raw',
    ])
  })
  it('장비 목록: 새 배열 계약과 W1-P4 {items, worst_state} 계약 둘 다 받는다', () => {
    expect(normEquipment([{ equipment_id: 'EQP-01', state: 'normal', last_rx_age_s: 2.4 }])[0]).toMatchObject({ equipment_id: 'EQP-01', state: 'normal', last_rx_age_s: 2 })
    expect(normEquipment({ items: [{ equipment_id: 'EQP-03', worst_state: 'down' }, { equipment_id: 'EQP-05', worst_state: 'ok', value_alarm: true }] }).map((e) => e.state)).toEqual(['down', 'anomaly'])
  })
  it('알람: 평평한 7항목 필드도 value_alarm 으로 묶는다', () => {
    const a = normAlert({ alert_id: 1, at_ts: 't', equipment_id: 'EQP-05', hop_id: null, from_state: 'normal', to_state: 'anomaly', message: 'm', classification: '리크', sensor_name: 'APC_POS', value: 31, expected: 30, rule: 'ewma', recommended_action: '장비 정지' })
    expect(a.kind).toBe('value')
    expect(a.value_alarm).toMatchObject({ classification: '리크', sensor_name: 'APC_POS', rule: 'ewma' })
  })
})
