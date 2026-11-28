/**
 * 공통 어댑터(shape.ts) — fmc-data 0.2.0 실측 모양({items}·점별 띠·null)과 목업이 같은 함수를 지나는지.
 */
import { describe, expect, it } from 'vitest'
import { api } from './index'
import { items, normAlerts, normEquipment, normExamples, normJudgement, normLineSummary, normLogs, normSensors, normTrend, normTttm, shortWafer } from './shape'
import { delayWafers, detectEvents } from './labels'
import { toPathStatus } from './real/adapt'
import type { Trend } from './types'

describe('목록 {items} 풀기', () => {
  it('{items} 와 맨 배열 둘 다, 그 밖은 빈 배열', () => {
    expect(items({ items: [1, 2] })).toEqual([1, 2])
    expect(items([3])).toEqual([3])
    expect(items({ run_id: 'live' })).toEqual([])
    expect(items(null)).toEqual([])
  })
  it('실제 응답 모양: /sensors·/tttm·/sql/examples', () => {
    expect(normSensors({ equipment_id: 'EQP-01', run_id: 'live', items: [{ svid: 1001, sensor_name: 'HF_VRMS', unit: 'V', sampling_hz: 1, fdc_item: true }], simulated: true }).map((s) => s.svid)).toEqual([1001])
    expect(normTttm({ svid: 1010, grand_mean: 45.1, items: [{ equipment_id: 'EQP-05', mean: 47.2, sigma: 0.4, n_wafers: 19, delta_sigma: 7.155 }] })[0]).toMatchObject({ equipment_id: 'EQP-05', delta_sigma: 7.155 })
    // W1-P3-06 O: 서버 매칭 점검 판정(matching_check)이 그대로 지나간다 — 화면은 이 값을 |Δσ| ≥ 3 보다 먼저 쓴다
    expect(normTttm({ svid: 1010, items: [{ equipment_id: 'EQP-07', mean: 45.3, raw_mean: 47.9, delta_sigma: 3.4, matching_check: false, n_wafers: 8 }] })[0]).toMatchObject({ matching_check: false, delta_sigma: 3.4 })
    expect(normExamples({ items: [{ id: 'SQL-01', kind: 'sql', title: 't', text: 'SELECT 1', purpose: '', practice_note: '' }] })).toHaveLength(1)
  })
  it('목업도 같은 봉투를 지나 배열을 돌려준다(장비 8대·센서·TTTM·예시)', async () => {
    expect(await api.equipment()).toHaveLength(8)
    expect((await api.sensors('EQP-01')).length).toBeGreaterThan(5)
    expect(await api.tttm(1010)).toHaveLength(8)
    expect((await api.sqlExamples()).length).toBeGreaterThan(0)
    const tr = await api.trend('EQP-01', 1004, 10, 'pre')
    for (const p of tr.points) expect([p.expected, p.ucl, p.lcl].every(Number.isFinite)).toBe(true)
  })
})

describe('KPI null', () => {
  it('fp_rate·detection_rate null 은 null 로 남긴다(0으로 바꾸지 않음)', () => {
    const s = normLineSummary({ equipment_total: 8, normal: 8, delayed: 0, down: 0, anomaly: 0, freshness_max_s: 3, alarms_today: 0, kpi: { fp_rate: null, detection_rate: null, judged_wafers: 83 } })
    expect(s.kpi).toMatchObject({ fp_rate: null, detection_rate: null, judged_wafers: 83 })
  })
})

describe('KPI 건 단위 필드', () => {
  const base = { equipment_total: 8, normal: 8, delayed: 0, down: 0, anomaly: 0, freshness_max_s: 3, alarms_today: 0 }
  it('건수·지연이 오면 그대로(3.0 도 숫자)', () => {
    const s = normLineSummary({ ...base, kpi: { fp_rate: 0, detection_rate: 1, judged_wafers: 80, injected_events: 3, detected_events: 3, detect_delay_wafers_p50: 3.0 } })
    expect(s.kpi).toMatchObject({ injected_events: 3, detected_events: 3, detect_delay_wafers_p50: 3 })
  })
  it('지연 null 은 null(아직 알람 없음), 필드 없음(이전 서버)은 undefined — 깨지지 않는다', () => {
    const a = normLineSummary({ ...base, kpi: { fp_rate: null, detection_rate: null, judged_wafers: 5, injected_events: 0, detected_events: 0, detect_delay_wafers_p50: null } })
    expect(a.kpi.detect_delay_wafers_p50).toBeNull()
    const b = normLineSummary({ ...base, kpi: { fp_rate: 0, detection_rate: 0.9, judged_wafers: 5 } })
    expect(b.kpi.detect_delay_wafers_p50).toBeUndefined()
    expect(b.kpi.injected_events).toBeUndefined()
  })
  it('표시 글자: 지연 N매·—, 분모 줄(이전 서버면 숨김)', () => {
    expect(delayWafers(3)).toBe('3매')
    expect(delayWafers(2.5)).toBe('2.5매')
    expect(delayWafers(null)).toBe('—')
    expect(delayWafers(undefined)).toBe('—')
    expect(detectEvents({ injected_events: 3, detected_events: 3 })).toBe('주입 3건 중 3건')
    expect(detectEvents({ injected_events: 0, detected_events: 0 })).toBe('주입 건 없음')
    expect(detectEvents({})).toBeNull()
  })
})

describe('추세 점별 띠', () => {
  const base: Trend = { svid: 1004, sensor_name: 'HTR_PV', unit: 'degC', stat: 'mean', baseline: { mean: 350, sigma: 0.18, ucl: 350.54, lcl: 349.46, learned_from_wafers: 9 }, points: [] }
  it('점별 expected·ucl·lcl 이 있으면 그대로, 없으면 baseline 으로 채운다', () => {
    const raw = { ...base, points: [
      { wafer_id: 'W1', lot_id: 'L', ts: 't1', value: 349.9, expected: 349.97, ucl: 350.51, lcl: 349.43, flagged: false, rule: null },
      { wafer_id: 'W2', lot_id: 'L', ts: 't2', value: 350.1, flagged: false, rule: null },
    ] } as unknown as Trend
    const t = normTrend(raw)
    expect(t.points[0]).toMatchObject({ expected: 349.97, ucl: 350.51, lcl: 349.43 })
    expect(t.points[1]).toMatchObject({ expected: 350, ucl: 350.54, lcl: 349.46 })
  })
  it('진행 중 웨이퍼(value null)는 null·flagged false', () => {
    const t = normTrend({ ...base, points: [{ wafer_id: 'W3', lot_id: 'L', ts: 't', value: null, expected: 350, ucl: 350.5, lcl: 349.5, flagged: true, rule: null }] })
    expect(t.points[0]).toMatchObject({ value: null, flagged: false })
  })
})

describe('LOT·웨이퍼 짧게', () => {
  it('LOT-01-261127131356-W10 → …1356 · W10, 목업 LOT-127-W05 는 그대로 LOT · W', () => {
    expect(shortWafer('LOT-01-261127131356-W10', 'LOT-01-261127131356')).toBe('…1356 · W10')
    expect(shortWafer('LOT-01-261127131356-W10')).toBe('…1356 · W10')
    expect(shortWafer('LOT-127-W05', 'LOT-127')).toBe('LOT-127 · W05')
    expect(shortWafer(null)).toBe('—')
  })
})

describe('값 이상 알람 value_anomaly(실제 0.2.0)', () => {
  it('{items:[{kind:value, value_anomaly}]} → ValueAlarm 7항목', () => {
    const [a] = normAlerts({ run_id: 'live', items: [{ alert_id: 30, equipment_id: 'EQP-05', hop_id: 'VALUE', from_state: 'ok', to_state: 'anomaly', at_ts: '2026-11-27T13:30:00Z', kind: 'value', message: 'EQP-05 값 이상',
      value_anomaly: { equipment_id: 'EQP-05', classification: { label: 'OES 창 오염', code: 'oes', similarity: 0.9 }, sensor: 'SPOES_N367', svid: 9701, value: 72.1, expected: 80.2, rule: 'sigma5_single', recommended_action: '장비 정지 · 창 세정', wafer_id: 'LOT-05-1-W03', sensors: [{ svid: 9701, name: 'SPOES_N367', value: 72.1, expected: 80.2, z: -9.8 }] } }] })
    expect(a!.kind).toBe('value')
    expect(a!.value_alarm).toMatchObject({ classification: 'OES 창 오염', svid: 9701, sensor_name: 'SPOES_N367', value: 72.1, expected: 80.2, z: -9.8, rule: 'sigma5_single', recommended_action: '장비 정지 · 창 세정', affected_wafers: ['LOT-05-1-W03'] })
    expect(a!.action).toBe('장비 정지 · 창 세정')
  })
})

describe('동시 다발 필드(fmc-data 0.3.0)와 이전 서버 대체', () => {
  const base = { equipment_id: 'EQP-05', last_rx_age_s: 90.4, worst_state: 'down', diagnosis: { hop_id: 'LINK-05', state: 'down', message: 'm' } }
  it('장비: states·value_anomalies·path_faults 를 옮긴다(구간 상태 down → comm)', () => {
    const [e] = normEquipment({ items: [{
      ...base, state: 'down', states: ['down', 'anomaly'],
      value_anomalies: [{ group: 'gas', label: 'MFC 이상(NH3)', svid: 2001, sensor: 'NH3_FLOW', z: 6.1, since: '2026-11-28T01:00:00Z' }],
      path_faults: [
        { hop_id: 'EQP-05', hop_kind: 'equipment', label: '장비 PC', state: 'unknown', owner: '설비 담당', cause: false, note: '확인 불가(상류 끊김)' },
        { hop_id: 'LINK-05', hop_kind: 'link', label: '통신', state: 'down', since: '2026-11-28T01:01:00Z', gap_s: 90, expected_s: 15, owner: '네트워크 담당', cause: true },
      ],
    }] })
    expect(e!.states).toEqual(['down', 'anomaly'])
    expect(e!.value_anomalies).toEqual([{ group: 'gas', label: 'MFC 이상(NH3)', svid: 2001, sensor: 'NH3_FLOW', z: 6.1, since: '2026-11-28T01:00:00Z' }])
    expect(e!.path_faults!.map((f) => [f.hop_id, f.state, f.cause, f.note])).toEqual([['EQP-05', 'unknown', false, '확인 불가(상류 끊김)'], ['LINK-05', 'comm', true, null]])
  })
  it('장비: states 만 있고 state 가 없으면 가장 심한 것, 이전 서버(필드 없음)면 새 필드 undefined', () => {
    expect(normEquipment([{ equipment_id: 'EQP-01', states: ['delayed', 'anomaly'] }])[0]!.state).toBe('anomaly')
    const [old] = normEquipment({ items: [{ ...base, value_alarm: true }] })
    expect(old!.state).toBe('down')
    expect([old!.states, old!.value_anomalies, old!.path_faults]).toEqual([undefined, undefined, undefined])
  })
  it('판정: 이전 서버(anomalies 없음) alarm=true → 단일 필드로 1건(대표 = |z| 최대 센서), alarm=false → 0건', () => {
    const r = normJudgement({
      equipment_id: 'EQP-07', alarm: true, rule: 'sigma4_double', recommended_action: '장비 정지', wafer_id: 'W9', simulated: true,
      classification: { label: '온도 제어 이상', similarity: 0.7 },
      sensors: [{ svid: 1010, name: 'HTR_OUT', value: 39, expected: 40, z: -4.1 }, { svid: 1004, name: 'HTR_PV', value: 351, expected: 350, z: 6.2 }],
    })
    expect(r).toHaveLength(1)
    expect([r[0]!.svid, r[0]!.sensor_name, r[0]!.value, r[0]!.z, r[0]!.affected_wafers]).toEqual([1004, 'HTR_PV', 351, 6.2, ['W9']])
    expect(r[0]!.group).toBeUndefined()
    expect(normJudgement({ equipment_id: 'EQP-07', alarm: false, simulated: true })).toEqual([])
    expect(normJudgement({ equipment_id: 'EQP-07', alarm: true, anomalies: [], simulated: true })).toEqual([])
  })
  it('경로: faults 가 있으면 그대로(상태 이름만), 없으면(이전 서버) ok 아닌 구간을 hops 에서 — 원인 = diagnosis.hop_id', () => {
    const hops = [
      { hop_id: 'EQP-03', hop_kind: 'equipment', label: '장비 PC', state: 'unknown' as const, last_seen: null, expected_s: 15, owner: '설비 담당', note: '확인 불가(상류 끊김)' },
      { hop_id: 'LINK-03', hop_kind: 'link', label: '통신', state: 'down' as const, last_seen: null, gap_s: 91, expected_s: 15, owner: '네트워크 담당' },
      { hop_id: 'COL-01', hop_kind: 'collector', label: '수집기', state: 'ok' as const, last_seen: null, expected_s: 15 },
    ]
    const diagnosis = { hop_id: 'LINK-03', state: 'down' as const, message: 'LINK-03 끊김 의심' }
    const old = toPathStatus({ equipment_id: 'EQP-03', as_of: 't', hops, diagnosis, simulated: true })
    expect(old.faults!.map((f) => [f.hop_id, f.state, f.cause, f.owner, f.gap_s])).toEqual([['EQP-03', 'unknown', false, '설비 담당', null], ['LINK-03', 'comm', true, '네트워크 담당', 91]])
    const now = toPathStatus({ equipment_id: 'EQP-03', as_of: 't', hops, diagnosis, simulated: true, faults: [{ hop_id: 'LINK-03', hop_kind: 'link', state: 'down', since: 's', cause: true, owner: '네트워크 담당' }] })
    expect(now.faults).toEqual([{ hop_id: 'LINK-03', hop_kind: 'link', label: 'LINK-03', state: 'comm', since: 's', gap_s: null, expected_s: null, owner: '네트워크 담당', cause: true, note: null }])
  })
})

describe('수집 로그 normLogs(계약 0.3.0 listLogs) — W1-P3-06 T 2', () => {
  it('{items, truncated, simulated} 봉투를 그대로, 모르는 종류·심각도는 trace·info, detail 이 객체가 아니면 null', () => {
    const r = normLogs({
      truncated: true,
      simulated: false,
      items: [
        { ts: '2026-11-28T06:00:00Z', source: 'alert', level: 'alarm', equipment_id: 'EQP-03', hop_id: 'LINK-03', text: 'ok → down', detail: { to_state: 'down' } },
        { ts: '2026-11-28T05:59:00Z', source: '없는종류', level: '없는심각도', equipment_id: 'EQP-01', text: 'x', detail: 'nope' },
      ],
    }, 300)
    expect([r.truncated, r.simulated, r.items.length]).toEqual([true, false, 2])
    expect(r.items[0]).toMatchObject({ source: 'alert', level: 'alarm', hop_id: 'LINK-03', wafer_id: null })
    expect(r.items[1]).toMatchObject({ source: 'trace', level: 'info', hop_id: null, detail: null })
  })
  it('맨 배열만 주는 서버: limit 만큼 왔으면 truncated', () => {
    const one = [{ ts: 't', source: 'trace', level: 'info', equipment_id: 'EQP-01', text: 'x' }]
    expect(normLogs(one, 1).truncated).toBe(true)
    expect(normLogs(one, 2).truncated).toBe(false)
  })
  it('목업도 같은 모양 — 최대 300줄, 장비·종류 거르기가 먹는다', async () => {
    const all = await api.logs({ limit: 300 })
    expect(all.items).toHaveLength(300)
    expect(all.truncated).toBe(true)
    const one = await api.logs({ limit: 300, equipment_id: 'EQP-04', source: 'heartbeat' })
    expect(one.items.length).toBeGreaterThan(0)
    expect(one.items.every((l) => l.equipment_id === 'EQP-04' && l.source === 'heartbeat')).toBe(true)
    expect(one.truncated).toBe(false)
  })
})
