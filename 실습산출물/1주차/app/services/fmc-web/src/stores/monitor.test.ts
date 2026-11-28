/**
 * 라인 상태 스토어 — 동시 다발 이상 목록(W1-P3-06 Q). 서버 응답(정규화 뒤 모양)을 직접 넣고 이상 목록·순서·이전 서버 대체를 본다.
 */
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { LiveAlert, LiveEquipment, PathStatus, ValueAlarm } from '@/api/types'
import { sortFaults, statesOf, useMonitorStore, type Fault } from './monitor'

beforeEach(() => setActivePinia(createPinia()))

const eq = (id: string, x: Partial<LiveEquipment> = {}): LiveEquipment => ({
  equipment_id: id, state: 'normal', last_rx_age_s: 2, lot_id: 'L', wafer_id: 'W', recipe_id: 'R', step_id: 'DEP', chamber_id: 'CH-A', ...x,
})
const va = (x: Partial<ValueAlarm> = {}): ValueAlarm => ({
  classification: 'OES 창 오염', svid: 9701, sensor_name: 'SPOES_N367', unit: 'count', value: 75, expected: 80, z: -6, rule: 'sigma5_single',
  recommended_action: '장비 정지 · 창 세정', affected_wafers: ['W1'], ...x,
})
const path = (id: string, faults: PathStatus['faults']): PathStatus => ({ equipment_id: id, protocol: 'HSMS', hops: [], suspect_hop: null, owner: null, reason: null, faults })

describe('statesOf · sortFaults', () => {
  it('states 가 있으면 전부(정상 뺌, 심한 순), 없으면 state 하나', () => {
    expect(statesOf(eq('A', { state: 'down', states: ['anomaly', 'down'] }))).toEqual(['down', 'anomaly'])
    expect(statesOf(eq('A', { state: 'delayed' }))).toEqual(['delayed'])
    expect(statesOf(eq('A'))).toEqual([])
  })
  it('끊김 > 지연 > 값 이상, 같은 종류는 시작 시각 순(모르면 뒤)', () => {
    const f = (key: string, kind: Fault['kind'], since: string | null): Fault => ({ key, eq: key, kind, since })
    const out = sortFaults([f('v1', 'value', '2026-11-28T01:00:00Z'), f('d1', 'delayed', '2026-11-28T01:05:00Z'), f('c2', 'comm', null), f('c1', 'comm', '2026-11-28T01:09:00Z'), f('v0', 'value', '2026-11-28T00:59:00Z')])
    expect(out.map((x) => x.key)).toEqual(['c1', 'c2', 'd1', 'v0', 'v1'])
  })
})

describe('이상 목록(faults) — 이상 1건 = 배너 1개', () => {
  it('0.3.0: 값 이상 계통마다 1건(판정 상세와 계통으로 짝), 끊김 구간 1건, 확인 불가 구간은 배너 없음', () => {
    const mon = useMonitorStore()
    mon.equipment = [
      eq('EQP-03', { state: 'anomaly', states: ['anomaly'], value_anomalies: [
        { group: 'gas', label: 'MFC 이상(NH3)', svid: 2001, sensor: 'NH3_FLOW', z: 6, since: '2026-11-28T01:00:00Z' },
        { group: 'thermal', label: '온도 제어 이상', svid: 1004, sensor: 'HTR_PV', z: 5, since: '2026-11-28T01:00:10Z' },
      ] }),
      eq('EQP-05', { state: 'down', states: ['down'], value_anomalies: [] }),
      eq('EQP-01'),
    ]
    mon.judgements = { 'EQP-03': [va({ group: 'thermal', svid: 1004, classification: '온도 제어 이상', value: 351, expected: 350 }), va({ group: 'gas', svid: 2001, classification: 'MFC 이상(NH3)', since: null })] }
    mon.paths = [path('EQP-05', [
      { hop_id: 'EQP-05', hop_kind: 'equipment', label: '장비 PC', state: 'unknown', since: null, gap_s: null, expected_s: 15, owner: '설비 담당', cause: false, note: '확인 불가(상류 끊김)' },
      { hop_id: 'LINK-05', hop_kind: 'link', label: '통신', state: 'comm', since: '2026-11-28T01:02:00Z', gap_s: 90, expected_s: 15, owner: '네트워크 담당', cause: true, note: null },
    ])]
    expect(mon.faults.map((f) => [f.eq, f.kind, f.path?.hop_id ?? f.value?.group])).toEqual([
      ['EQP-05', 'comm', 'LINK-05'], ['EQP-03', 'value', 'gas'], ['EQP-03', 'value', 'thermal'],
    ])
    // 상세가 시작 시각을 안 주면 요약 시각
    expect(mon.faults[1]!.since).toBe('2026-11-28T01:00:00Z')
    expect(mon.faults[2]!.value!.value).toBe(351)
    // 경로 패널용 목록은 확인 불가 구간도 남긴다
    expect(mon.pathFaults('EQP-05').map((f) => f.state)).toEqual(['unknown', 'comm'])
  })

  it('판정 상세를 못 받은 계통은 요약만으로(값·기대값 모름 NaN) — 이상이 빠지지 않는다', () => {
    const mon = useMonitorStore()
    mon.equipment = [eq('EQP-02', { state: 'anomaly', states: ['anomaly'], value_anomalies: [{ group: 'oes', label: 'OES 창 오염', svid: 9701, sensor: 'SPOES_N367', z: -6, since: null }] })]
    const [v] = mon.valueFaults('EQP-02')
    expect([v!.classification, v!.sensor_name, v!.group, Number.isNaN(v!.value)]).toEqual(['OES 창 오염', 'SPOES_N367', 'oes', true])
  })

  it('이전 서버(states·value_anomalies 없음): state=anomaly → 진행 중 알람 7항목 1건, state=down + 구간 미수신 → "구간 확인 중" 1건', () => {
    const mon = useMonitorStore()
    const alert = (x: Partial<LiveAlert>): LiveAlert => ({ alert_id: 1, at_ts: '2026-11-28T01:00:00Z', equipment_id: 'EQP-07', hop_id: null, kind: 'value', from_state: 'normal', to_state: 'anomaly', message: '', ...x })
    mon.equipment = [eq('EQP-07', { state: 'anomaly' }), eq('EQP-04', { state: 'down' })]
    mon.alerts = [alert({ value_alarm: va() }), alert({ alert_id: 2, equipment_id: 'EQP-04', kind: 'path', hop_id: 'LINK-04', to_state: 'down', at_ts: '2026-11-28T01:03:00Z' })]
    expect(mon.faults.map((f) => [f.eq, f.kind, f.since])).toEqual([
      ['EQP-04', 'comm', '2026-11-28T01:03:00Z'], ['EQP-07', 'value', '2026-11-28T01:00:00Z'],
    ])
    expect(mon.faults[1]!.value!.classification).toBe('OES 창 오염')
  })
})
