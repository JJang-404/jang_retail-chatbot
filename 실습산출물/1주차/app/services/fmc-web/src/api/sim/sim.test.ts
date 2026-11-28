/**
 * 목업 시뮬레이터(§3 모양) + 목업 SQL 검사기.
 *   정상 8대로 시작(FMC-F008-AC3) · 이력 ≥ 60매 · 주입 → 이탈 점·상태(AC5) · 해제 → 정상 · 전처리/원본(F010-AC3·AC4) · SQL 거절(F010-AC1)
 */
import { describe, expect, it } from 'vitest'
import { MockFmc, SENSORS } from './sim'
import { checkSql, MOCK_EXAMPLES, runMockSql } from './sql'

const T0 = Date.UTC(2026, 10, 27, 1, 0, 0)
const clock = () => {
  let t = T0
  return { now: () => t, add: (ms: number) => (t += ms) }
}

describe('MockFmc — 정상 시작·이력', () => {
  const sim = new MockFmc(() => T0)
  it('장비 8대 모두 정상, 라인 요약 8/8', () => {
    const eqs = sim.equipment()
    expect(eqs).toHaveLength(8)
    expect(eqs.every((e) => e.state === 'normal')).toBe(true)
    const s = sim.lineSummary()
    expect([s.equipment_total, s.normal, s.anomaly, s.down, s.delayed]).toEqual([8, 8, 0, 0, 0])
    expect(s.freshness_max_s).toBeLessThan(30)
  })
  it('장비마다 이력 ≥ 60매, 추세 요청 50매·100매', () => {
    for (const e of sim.equipment()) expect(sim.trend(e.equipment_id, 1001, 200).points.length).toBeGreaterThanOrEqual(60)
    expect(sim.trend('EQP-01', 1001, 50).points).toHaveLength(50)
    expect(sim.trend('EQP-01', 1001, 100).points).toHaveLength(100)
  })
  it('정상일 때 이탈 점 0(센서 11종 × 8대 × 최근 50매), 1시간 뒤(240매 더)에도 0 — 정상 화면 = 색 0건', () => {
    const c = clock()
    const s2 = new MockFmc(c.now)
    const flagged = () => s2.equipment().reduce((n, e) => n + SENSORS.reduce((m, s) => m + s2.trend(e.equipment_id, s.svid, 50).points.filter((p) => p.flagged).length, 0), 0)
    expect(flagged()).toBe(0)
    c.add(3_600_000)
    expect(flagged()).toBe(0)
    expect(s2.equipment().every((e) => e.state === 'normal')).toBe(true)
  }, 30_000) // 8대 × 290매 계산 — 다른 작업과 겹쳐 느린 기기에서도 기본 5초 시간 제한에 걸리지 않게(2026-11-28 1회 시간 초과)
  it('경로 8개 모두 정상 구간(의심 구간 없음)', () => {
    for (const e of sim.equipment()) {
      const p = sim.path(e.equipment_id)
      expect(p.suspect_hop).toBeNull()
      expect(p.hops.every((h) => h.state === 'ok')).toBe(true)
    }
  })
})

describe('MockFmc — 주입·해제', () => {
  it('A06(OES 창 오염) on EQP-05 → 이탈 점, 장비 이상, 값 이상 알람 7항목', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    // 씨앗 이력(W1-P3-06 T 1)에도 지난 값 이상 전이가 있으므로 '주입으로 늘어난 건'만 센다
    const seeded = sim.alertsList().filter((a) => a.kind === 'value').length
    sim.inject('EQP-05', 'A06')
    // 값 이상은 서서히 커진다(§R) — 주입 직후에는 알람 없음, 웨이퍼가 몇 매 쌓인 뒤 이탈
    expect(sim.equipment().find((e) => e.equipment_id === 'EQP-05')!.state).toBe('normal')
    expect(sim.alertsList().filter((a) => a.kind === 'value')).toHaveLength(seeded)
    c.add(15_000 * 10)
    const tr = sim.trend('EQP-05', 9701, 50)
    expect(tr.points.slice(-3).every((p) => p.flagged)).toBe(true)
    expect(tr.points.slice(-3).every((p) => p.value < tr.baseline.lcl)).toBe(true)
    expect(sim.equipment().find((e) => e.equipment_id === 'EQP-05')!.state).toBe('anomaly')
    expect(sim.equipment().filter((e) => e.state !== 'normal')).toHaveLength(1)
    const al = sim.alertsList().find((a) => a.kind === 'value' && a.to_state === 'anomaly')!
    const va = al.value_alarm!
    expect([va.classification, va.sensor_name, va.recommended_action]).toEqual(['OES 창 오염', 'SPOES_N367', '장비 정지 · 창 세정'])
    expect(Number.isFinite(va.value) && Number.isFinite(va.expected) && va.rule.length > 0).toBe(true)
    expect(va.affected_wafers.length).toBeGreaterThanOrEqual(3)
    expect(sim.demoState().injected).toEqual([{ equipment_id: 'EQP-05', kind: 'A06', since: new Date(T0).toISOString() }])
  })
  it('path:LINK on EQP-03 → 끊김(down), LINK-03 구간 comm·담당 네트워크, 웨이퍼 멈춤 → 해제 뒤 정상', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    const before = sim.trend('EQP-03', 1001, 200).points.length
    sim.inject('EQP-03', 'path:LINK')
    const eq = sim.equipment().find((e) => e.equipment_id === 'EQP-03')!
    expect(eq.state).toBe('down')
    expect(eq.last_rx_age_s).toBeGreaterThan(75)
    const p = sim.path('EQP-03')
    expect(p.suspect_hop).toBe('LINK-03')
    expect(p.owner).toBe('네트워크 담당')
    expect(p.hops.find((h) => h.id === 'LINK-03')!.state).toBe('comm')
    expect(p.hops.filter((h) => h.state === 'comm')).toHaveLength(1)
    // fmc-data 규칙(W1-P3-06 N): 원인보다 장비 쪽(장비 PC)과 적재 단계(Bronze·Silver·Gold)는 확인 불가(상류 끊김), 공용 수집기는 그대로
    expect(p.hops.map((h) => h.state)).toEqual(['unknown', 'comm', 'ok', 'unknown', 'unknown', 'unknown'])
    expect(p.hops.filter((h) => h.state === 'unknown').every((h) => h.note === '확인 불가(상류 끊김)')).toBe(true)
    c.add(60_000)
    expect(sim.trend('EQP-03', 1001, 200).points.length).toBeLessThan(before) // 90초치 빠지고 새 웨이퍼 없음
    sim.clear('EQP-03')
    expect(sim.equipment().every((e) => e.state === 'normal')).toBe(true)
    expect(sim.alertsList()[0]!.to_state).toBe('ok')
  })
  it('path:delay → 지연(30초 초과 75초 이하)', () => {
    const sim = new MockFmc(() => T0)
    sim.inject('EQP-06', 'path:delay')
    const e = sim.equipment().find((x) => x.equipment_id === 'EQP-06')!
    expect(e.state).toBe('delayed')
    expect(e.last_rx_age_s).toBeGreaterThan(30)
    expect(e.last_rx_age_s).toBeLessThanOrEqual(75)
    expect(sim.path('EQP-06').hops.find((h) => h.id === 'LINK-06')!.state).toBe('delayed')
  })
  it('path:delay → 원인 LINK 지연, 장비 PC는 확인 불가(상류 지연) — fmc-data 0.3.0 upstream_note, 적재 단계는 그대로', () => {
    const sim = new MockFmc(() => T0)
    sim.inject('EQP-06', 'path:delay')
    const p = sim.path('EQP-06')
    expect(p.hops.map((h) => h.state)).toEqual(['unknown', 'delayed', 'ok', 'ok', 'ok', 'ok'])
    expect(p.hops[0]!.note).toBe('확인 불가(상류 지연)')
    expect(p.suspect_hop).toBe('LINK-06')
    expect(p.faults!.map((f) => [f.hop_id, f.state, f.cause, f.note])).toEqual([
      ['EQP-06', 'unknown', false, '확인 불가(상류 지연)'],
      ['LINK-06', 'delayed', true, null],
    ])
  })
  it('끊김과 지연이 함께면 원인은 끊김 — 확인 불가 글자는 상류 끊김', () => {
    const sim = new MockFmc(() => T0)
    sim.inject('EQP-06', 'path:delay')
    sim.inject('EQP-06', 'path:COL')
    const p = sim.path('EQP-06')
    expect(p.suspect_hop).toBe('COL-01')
    expect(p.hops.filter((h) => h.state === 'unknown').every((h) => h.note === '확인 불가(상류 끊김)')).toBe(true)
  })
  it('15초마다 웨이퍼 1매가 쌓인다', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    const n0 = sim.lineSummary().kpi.judged_wafers
    c.add(15_000)
    expect(sim.lineSummary().kpi.judged_wafers).toBe(n0 + 8)
  })
})

describe('MockFmc — 동시 다발(W1-P3-06 Q)', () => {
  it('한 장비 A07 + A08 → 계통 2개(gas·thermal) 함께, states=[anomaly], judgement anomalies 2건(계통·시작·영향 웨이퍼)', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    sim.inject('EQP-03', 'A07')
    c.add(1000)
    sim.inject('EQP-03', 'A08')
    expect(sim.demoState().injected.map((x) => x.kind)).toEqual(['A07', 'A08'])
    expect(sim.equipment().find((x) => x.equipment_id === 'EQP-03')!.state).toBe('normal') // 주입 직후는 아직 정상
    c.add(15_000 * 10)
    const e = sim.equipment().find((x) => x.equipment_id === 'EQP-03')!
    expect(e.state).toBe('anomaly')
    expect(e.states).toEqual(['anomaly'])
    expect(e.value_anomalies.map((v) => v.group).sort()).toEqual(['gas', 'thermal'])
    const j = sim.judgement('EQP-03')
    expect(j.alarm).toBe(true)
    const by = Object.fromEntries(j.anomalies.map((a) => [a.group, a]))
    expect([by.gas!.sensor, by.gas!.classification.label]).toEqual(['NH3_FLOW', 'MFC 이상(NH3)'])
    expect([by.thermal!.sensor, by.thermal!.classification.label]).toEqual(['HTR_PV', '온도 제어 이상'])
    expect(by.gas!.since).toBe(new Date(T0).toISOString())
    expect(by.thermal!.since).toBe(new Date(T0 + 1000).toISOString())
    for (const a of j.anomalies) expect(a.affected_wafers.length).toBeGreaterThan(0)
    // 같은 종류 다시 주입 = 시작 시각만 새로(2건 그대로)
    c.add(1000)
    sim.inject('EQP-03', 'A07')
    expect(sim.demoState().injected).toHaveLength(2)
  })
  it('해제는 그 종류만: A08 해제 → gas 계통만 남음, 장비 해제 → 정상', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    sim.inject('EQP-03', 'A07')
    sim.inject('EQP-03', 'A08')
    c.add(15_000 * 10) // 이상이 쌓인 뒤 해제
    sim.clear('EQP-03', 'A08')
    c.add(15_000 * 6) // 해제 뒤 정상 웨이퍼가 쌓여 thermal 이탈 점이 최근 5매 밖으로
    expect(sim.demoState().injected.map((x) => x.kind)).toEqual(['A07'])
    expect(sim.equipment().find((x) => x.equipment_id === 'EQP-03')!.value_anomalies.map((v) => v.group)).toEqual(['gas'])
    sim.clear('EQP-03')
    expect(sim.demoState().injected).toEqual([])
  })
  it('끊김 + 값 이상 한 장비: states=[down, anomaly], 경로 faults = 원인 LINK + 확인 불가 장비 PC, 스냅샷 NH3 이상(나머지 미수신)', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    sim.inject('EQP-05', 'A07')
    c.add(15_000 * 10) // 값 이상이 쌓인 뒤 끊김이 겹친다
    sim.inject('EQP-05', 'path:LINK')
    const e = sim.equipment().find((x) => x.equipment_id === 'EQP-05')!
    expect(e.state).toBe('down')
    expect(e.states).toEqual(['down', 'anomaly'])
    expect(e.path_faults.map((f) => [f.hop_id, f.state, f.cause])).toEqual([['EQP-05', 'unknown', false], ['LINK-05', 'down', true]])
    const p = sim.path('EQP-05')
    expect(p.faults!.map((f) => [f.hop_id, f.state, f.note])).toEqual([['EQP-05', 'unknown', '확인 불가(상류 끊김)'], ['LINK-05', 'comm', null]])
    const snap = sim.snapshot('EQP-05')
    expect(snap.sensors.filter((x) => x.state === 'anomaly').map((x) => x.svid)).toEqual([2001])
    expect(snap.sensors.filter((x) => x.state === 'missing')).toHaveLength(10)
  })
  it('주입 전에 계산해 둔 요약값(설비 비교가 다른 장비 센서로 계산)이 남아도 주입이 반영된다', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    sim.tttm(2001) // EQP-05 NH3 최근 20매 요약값이 캐시에 들어감
    sim.inject('EQP-05', 'A07')
    c.add(15_000 * 10)
    expect(sim.equipment().find((x) => x.equipment_id === 'EQP-05')!.value_anomalies.map((v) => v.group)).toEqual(['gas'])
  })
  it('경로 여러 종류 함께: 장비 PC 끊김 + 수집기 끊김 → 원인 = 수집기(수집기에 가까운 끊김), 장비 PC·LINK 확인 불가', () => {
    const sim = new MockFmc(() => T0)
    sim.inject('EQP-02', 'path:PC')
    sim.inject('EQP-02', 'path:COL')
    const p = sim.path('EQP-02')
    expect(p.suspect_hop).toBe('COL-01')
    expect(p.faults!.map((f) => [f.hop_id, f.state, f.cause])).toEqual([['EQP-02', 'unknown', false], ['LINK-02', 'unknown', false], ['COL-01', 'comm', true]])
    sim.clear('EQP-02', 'path:COL')
    expect(sim.path('EQP-02').faults!.map((f) => [f.hop_id, f.state])).toEqual([['EQP-02', 'comm']])
    sim.clear('EQP-02', 'path:PC')
    expect(sim.equipment().every((x) => x.state === 'normal')).toBe(true)
  })
})

describe('MockFmc — 전처리/원본', () => {
  const sim = new MockFmc(() => T0)
  const w = sim.trend('EQP-05', 1010, 1).points[0]!.wafer_id
  it('원본: 모든 샘플 + 안정화 구간 제외 사유, 전처리: 제외 점 없음(리샘플 점만)', () => {
    const raw = sim.trace('EQP-05', w, 1010, 'raw')
    const pre = sim.trace('EQP-05', w, 1010, 'pre')
    expect(raw.points).toHaveLength(60) // 1 Hz × 60초
    expect(raw.points.filter((p) => p.reason?.startsWith('안정화'))).toHaveLength(9) // Step 3개 × 3초
    expect(pre.points.every((p) => p.status !== 'excluded')).toBe(true)
    expect(raw.steps.map((s) => s.step_id)).toEqual(['S1', 'S2', 'S3'])
  })
  it('설정 바꾸면 같은 원본으로 다시 계산(S2만, 안정화 0초 → 제외 사유가 Step 미선택으로)', () => {
    const before = sim.trend('EQP-05', 1010, 5).points.map((p) => p.value)
    sim.putPreprocess({ ...sim.getPreprocess(), steps: ['S2'], settle_s: 0 })
    const raw = sim.trace('EQP-05', w, 1010, 'raw')
    expect(raw.points.filter((p) => p.reason?.includes('미선택')).length).toBe(24)
    expect(raw.points.some((p) => p.reason?.startsWith('안정화'))).toBe(false)
    expect(sim.trend('EQP-05', 1010, 5).points.map((p) => p.value)).not.toEqual(before)
    expect(() => sim.putPreprocess({ ...sim.getPreprocess(), steps: [] })).toThrow()
  })
  it('결측 제외로 바꾸면 보간 점(filled)이 없어진다', () => {
    const s2 = new MockFmc(() => T0)
    let filledInterp = 0, filledDrop = 0
    for (const p of s2.trend('EQP-02', 1001, 10).points) filledInterp += s2.trace('EQP-02', p.wafer_id, 1001, 'raw').points.filter((x) => x.status === 'filled').length
    s2.putPreprocess({ ...s2.getPreprocess(), missing: 'drop' })
    for (const p of s2.trend('EQP-02', 1001, 10).points) filledDrop += s2.trace('EQP-02', p.wafer_id, 1001, 'raw').points.filter((x) => x.status === 'filled').length
    expect(filledInterp).toBeGreaterThan(0)
    expect(filledDrop).toBe(0)
  })
})

describe('SQL 검사(목업, fmc-agent 검사기와 같은 규칙)', () => {
  it.each([
    ['DELETE FROM ops.alert', 'SELECT만 허용'],
    ["SELECT 1; DROP TABLE ops.alert", '문장 1개만'],
    ['SELECT * FROM chat.message LIMIT 10', '허용 스키마 밖: chat'],
    ['SELECT * FROM pg_catalog.pg_user', '허용 스키마 밖: pg_catalog'],
    ['SELECT * FROM ops.alert LIMIT 5000', '상한 1,000행 초과'],
    ['WITH x AS (SELECT 1) INSERT INTO ops.alert SELECT * FROM x', "쓰기·변경 키워드 'INSERT'"],
    ['SELECT * FROM alert', '스키마를 붙이세요'],
  ])('거절: %s', (sql, why) => {
    const r = checkSql(sql)
    expect(r.ok).toBe(false)
    if (!r.ok) expect(r.reason).toContain(why)
  })
  it('통과: LIMIT 없으면 1000을 붙인다, 문자열 안 키워드·extract(… FROM …)는 무시', () => {
    expect(checkSql('SELECT * FROM ops.alert')).toEqual({ ok: true, sql: 'SELECT * FROM ops.alert\nLIMIT 1000' })
    expect(checkSql("SELECT count(*) FROM ops.alert WHERE message LIKE '%DELETE%' LIMIT 10").ok).toBe(true)
  })
  it('예시 SQL 10개 모두 검사 통과 + 목업 실행 결과 행 있음, SQL 비율 ≥ 30%', () => {
    const sim = new MockFmc(() => T0)
    const sqls = MOCK_EXAMPLES.filter((x) => x.kind === 'sql')
    expect(sqls.length / MOCK_EXAMPLES.length).toBeGreaterThanOrEqual(0.3)
    for (const x of sqls) {
      const r = runMockSql(sim, x.text)
      expect(r.ok, x.id).toBe(true)
      if (r.ok && x.id !== 'ex-dev' && x.id !== 'ex-fp') expect(r.result.rows.length, x.id).toBeGreaterThan(0)
    }
  })
  it('거절이면 400 SQL_REJECTED, 결과 없음(실행 함수 안 부름)', () => {
    const r = runMockSql(new MockFmc(() => T0), 'UPDATE ops.alert SET message = 1')
    expect(r).toEqual({ ok: false, status: 400, error: { code: 'SQL_REJECTED', reason: 'SELECT만 허용(첫 단어 UPDATE)' } })
  })
})

describe('MockFmc — 탐지율(건)·탐지 지연(W1-P3-06 §R)', () => {
  it('주입 전: 건수 0 · 탐지율 null · 지연 null', () => {
    const k = new MockFmc(() => T0).lineSummary().kpi
    expect([k.injected_events, k.detected_events, k.detection_rate, k.detect_delay_wafers_p50]).toEqual([0, 0, null, null])
  })
  it('값 이상은 서서히 커진다 — 첫 웨이퍼는 한계 안·알람 없음, 10매 안에 알람, 편차는 매수와 함께 커진다', () => {
    for (const [eq, kind, svid] of [['EQP-03', 'A07', 2001], ['EQP-05', 'A06', 9701], ['EQP-01', 'A08', 1004], ['EQP-08', 'A05', 1010]] as const) {
      const c = clock()
      const sim = new MockFmc(c.now)
      // 씨앗 이력(W1-P3-06 T 1)의 지난 값 이상 전이는 빼고, 이번 주입으로 새로 난 알람만 센다
      const seeded = new Set(sim.alertsList().map((a) => a.alert_id))
      sim.inject(eq, kind)
      let firstAlarm = -1
      const zs: number[] = []
      for (let n = 1; n <= 10; n++) {
        c.add(15_000)
        const tr = sim.trend(eq, svid, 60)
        zs.push(Math.abs((tr.points.at(-1)!.value - tr.baseline.mean) / tr.baseline.sigma))
        if (firstAlarm < 0 && sim.alertsList().some((a) => a.kind === 'value' && a.equipment_id === eq && !seeded.has(a.alert_id))) firstAlarm = n
        if (n === 1) expect(zs[0]).toBeLessThan(3) // 첫 웨이퍼는 ±3σ 안
      }
      expect(firstAlarm, `${kind} ${eq}`).toBeGreaterThan(1)
      expect(firstAlarm, `${kind} ${eq}`).toBeLessThanOrEqual(10)
      expect(zs[9]!).toBeGreaterThan(zs[1]! + 1) // 편차 증가
    }
  })
  it('회귀: 값 이상은 주입 이후 웨이퍼에만 걸린다 — 주입 전에 만들어진 웨이퍼 값은 그대로', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    const before = sim.trend('EQP-03', 2001, 60).points.map((p) => [p.wafer_id, p.value])
    sim.inject('EQP-03', 'A07')
    const after = sim.trend('EQP-03', 2001, 60).points
    expect(after.map((p) => [p.wafer_id, p.value])).toEqual(before)
    c.add(15_000 * 8)
    const later = new Map(sim.trend('EQP-03', 2001, 80).points.map((p) => [p.wafer_id, p.value]))
    for (const [id, v] of before) expect(later.get(id as string)).toBe(v)
  })
  it('방금 주입한 건은 알람이 나기 전까지 분모에 넣지 않는다 — 알람이 나면 1건 중 1건', () => {
    const c = clock()
    const sim = new MockFmc(c.now)
    sim.inject('EQP-03', 'A07')
    const k0 = sim.lineSummary().kpi
    expect([k0.injected_events, k0.detected_events, k0.detection_rate]).toEqual([0, 0, null])
    c.add(15_000 * 10)
    const k = sim.lineSummary().kpi
    expect(k.detected_events).toBe(1)
    expect(k.injected_events).toBe(1)
    expect(k.detection_rate).toBe(1)
    expect(k.detect_delay_wafers_p50).toBeGreaterThan(0)
    expect(k.detect_delay_wafers_p50).toBeLessThanOrEqual(10)
    expect(k.fp_rate).toBe(0.004)
  })
})
