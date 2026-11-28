/// <reference types="node" />
/**
 * 장비 그림(EquipmentDiagram) 테스트 — W1-P3-06 F
 *   1) 센서 11개 → 이름표 11개, 각 이름표가 자기 부품(data-part) 옆 좌표에 놓인다
 *   2) 장비 이상 센서 → 이름표 .bad(적색 테두리·값), 그 부품 선 .part-bad
 *   3) 수신 끊김(down)·미수신(missing) → data-state="comm"(네이비, comm.css) + "미수신 · 마지막 값", 이름표에 회색·흰색 칠 0건
 *   4) 이름표 클릭 → select(svid)
 *   5) 흐름 점선은 가스 공급 단계(STABILIZE·DEP·PURGE)의 가스 라인에만, 배기는 PUMP까지, 플라즈마 빗금은 DEP에만
 * 실제 화면 계산 색·글자 크기·겹침은 scripts/capture-diagram.mjs 가 따로 잰다.
 */
import { readFileSync } from 'node:fs'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import EquipmentDiagram from './EquipmentDiagram.vue'
import { PLACEMENT, apcAngle, fmtValue, processView, tagStyle, type DiagramSensor } from './diagram/layout'

// fmc-simulator config/live.yaml 센서 11개(DEP 기준값)
const LIVE: [number, string, string, number][] = [
  [1004, 'HTR_PV', 'degC', 350.0],
  [1010, 'HTR_OUT', 'pct', 40.0],
  [1001, 'HF_VRMS', 'V', 252.0],
  [1012, 'HF_LOAD', 'pct', 45.0],
  [1013, 'HF_TUNE', 'pct', 55.0],
  [1006, 'RF_REF_POWER', 'W', 5.0],
  [1003, 'CHAMBER_PRESSURE', 'Torr', 2.7],
  [1011, 'APC_POS', 'pct', 30.0],
  [9701, 'SPOES_N367', 'count', 80.0],
  [2001, 'NH3_FLOW', 'sccm', 80.0],
  [2002, 'SIH4_FLOW', 'sccm', 50.0],
]
const sensors = (patch: Partial<Record<number, Partial<DiagramSensor>>> = {}): DiagramSensor[] =>
  LIVE.map(([svid, sensor_name, unit, value]) => ({ svid, sensor_name, unit, value, expected: value, state: 'normal' as const, ...patch[svid] }))

const EXPECTED_PART: Record<number, string> = {
  2002: 'mfc-sih4',
  2001: 'mfc-nh3',
  1006: 'rf-gen',
  1012: 'matcher',
  1013: 'matcher',
  1001: 'vi-probe',
  1003: 'gauge',
  1004: 'heater',
  1010: 'htr-ctrl',
  1011: 'apc',
  9701: 'sp-oes',
}

describe('이름표 배치', () => {
  it('센서 11개 → 이름표 11개, 각각 자기 부품에 붙는다(부품이 그림에 있고, 지시선 끝 = 이름표 위치)', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors(), stepId: 'DEP' } })
    const tags = w.findAll('button.dtag')
    expect(tags).toHaveLength(11)
    for (const t of tags) {
      const svid = Number(t.attributes('data-svid'))
      expect(t.attributes('data-part')).toBe(EXPECTED_PART[svid])
      expect(w.find(`svg [data-part="${EXPECTED_PART[svid]}"]`).exists()).toBe(true)
      const st = tagStyle(PLACEMENT[svid]!)
      const el = t.element as HTMLElement
      expect(parseFloat(el.style.left)).toBeCloseTo(parseFloat(st.left!), 2)
      expect(parseFloat(el.style.top)).toBeCloseTo(parseFloat(st.top!), 2)
    }
    // 지시선 11개: 부품 쪽 끝이 그 부품 근처(이름표 쪽 끝 = 핀)
    const leaders = w.findAll('line.leader').filter((l) => l.attributes('x2') !== undefined && !l.element.closest('[data-part="showerhead"]'))
    expect(leaders).toHaveLength(11)
  })
  it('이름표에 값·단위(16px 값 칸)와 한국어 이름, aria-label', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors(), stepId: 'DEP' } })
    const t = w.get('[data-testid=diagram-tag-1004]')
    expect(t.find('.nm').text()).toBe('히터 온도 TC')
    expect(t.find('.vl').text()).toBe('350.0℃')
    expect(t.attributes('aria-label')).toContain('HTR_PV 350.0 ℃, 정상')
    expect(w.get('[data-testid=diagram-tag-1003] .vl').text()).toBe('2.70Torr')
  })
  it('그림 접근성: role=img + title·desc 연결', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors(), stepId: 'DEP', equipmentId: 'EQP-05' } })
    const svg = w.get('svg')
    expect(svg.attributes('role')).toBe('img')
    const [t, d] = svg.attributes('aria-labelledby')!.split(' ')
    expect(w.get(`[id="${t}"]`).text()).toContain('EQP-05')
    expect(w.get(`[id="${d}"]`).text()).toContain('현재 단계 DEP')
  })
  it('설정에 없는 센서는 그림 아래 줄에 따로', () => {
    const extra = [...sensors(), { svid: 4242, sensor_name: 'NEW_SENSOR', unit: 'V', value: 1, state: 'normal' as const }]
    const w = mount(EquipmentDiagram, { props: { sensors: extra, stepId: 'DEP' } })
    expect(w.findAll('.stage > button.dtag')).toHaveLength(11)
    expect(w.find('.extra [data-svid="4242"]').exists()).toBe(true)
  })
})

describe('상태 색', () => {
  it('이상 센서 → 이름표 .bad(적색), 부품 선 .part-bad, 기대값 표시. 다른 이름표는 무색', () => {
    const w = mount(EquipmentDiagram, {
      props: { sensors: sensors({ 9701: { value: 74.6, expected: 80.0, state: 'anomaly' } }), stepId: 'DEP', equipmentState: 'anomaly' },
    })
    const t = w.get('[data-testid=diagram-tag-9701]')
    expect(t.classes()).toContain('bad')
    expect(t.text()).toContain('기대 80.0')
    expect(t.attributes('aria-label')).toContain('이상, 기대값 80.0 count')
    expect(w.get('svg [data-part="sp-oes"]').classes()).toContain('part-bad')
    expect(w.findAll('button.dtag.bad')).toHaveLength(1)
    expect(w.findAll('.part-bad')).toHaveLength(1)
    expect(w.get('[data-testid=diagram-state]').classes()).toContain('alarm')
  })
  it('수신 끊김(down) → 모든 이름표 data-state="comm" + "미수신 · 마지막 값", 덮개·LINK 네이비, 회색·흰색 칠 없음', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors(), stepId: 'DEP', equipmentState: 'down' } })
    const tags = w.findAll('button.dtag')
    expect(tags).toHaveLength(11)
    for (const t of tags) {
      expect(t.attributes('data-state')).toBe('comm')
      expect(t.text()).toContain('미수신 · 마지막 값')
      expect(t.classes()).not.toContain('bad')
      // 인라인 색 없음 → 색은 comm.css [data-state="comm"](네이비 변수, HopChip 테스트가 네이비 값 확인)만 정한다
      expect(t.attributes('style') ?? '').not.toMatch(/color|background|fill/)
    }
    const cover = w.get('[data-testid=diagram-missing-cover]')
    expect(cover.attributes('data-state')).toBe('comm')
    expect(cover.classes()).toContain('comm-fill')
    expect(cover.attributes('fill')).toBeUndefined()
    const link = w.get('[data-testid=diagram-link]')
    expect(link.attributes('data-state')).toBe('comm')
    expect(link.classes()).toContain('comm-line')
    expect(w.get('[data-testid=diagram-state]').attributes('data-state')).toBe('comm')
  })
  it('끊김 + 끊기기 전 시작된 값 이상(W1-P3-06 Q) → 이상 센서 이름표는 적색 그대로, 나머지는 네이비(미수신)', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors({ 2001: { state: 'anomaly' }, 1004: { state: 'anomaly' } }), stepId: 'DEP', equipmentState: 'down' } })
    expect(w.findAll('button.dtag.bad').map((t) => t.attributes('data-svid')).sort()).toEqual(['1004', '2001'])
    for (const id of ['1004', '2001']) expect(w.get(`[data-testid=diagram-tag-${id}]`).attributes('data-state')).toBeUndefined()
    expect(w.findAll('button.dtag[data-state=comm]')).toHaveLength(9)
    expect(w.find('[data-testid=diagram-missing-cover]').exists()).toBe(true)
  })
  it('센서 하나만 미수신(missing) → 그 이름표만 네이비', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors({ 1003: { state: 'missing' } }), stepId: 'DEP' } })
    expect(w.findAll('button.dtag[data-state="comm"]').map((t) => t.attributes('data-svid'))).toEqual(['1003'])
  })
  it('컴포넌트 소스에 색 글자(hex·rgb·흰색·회색 이름) 0건 — 색은 모두 base.css·comm.css 변수', () => {
    const src = readFileSync(`${process.cwd()}/src/components/EquipmentDiagram.vue`, 'utf8') // vitest 는 fmc-web 폴더에서 돈다.replace(/<!--[\s\S]*?-->/, '')
    expect(src.match(/#[0-9a-fA-F]{3,6}\b|rgba?\(|\b(white|gray|grey|silver)\b(?!-)/g)).toBeNull()
    // 미수신 이름표 규칙에 회색 변수(--line·--muted·--panel·--bg·--sel·--ink) 없음
    const commRules = [...src.matchAll(/([^{}\n]*data-state="comm"[^{}]*)\{([^}]*)\}/g)].map((m) => m[2])
    expect(commRules.length).toBeGreaterThan(0)
    for (const body of commRules) expect(body).not.toMatch(/var\(--(line|line-soft|muted|panel|bg|sel|ink|ghost|on-solid)\)/)
  })
})

describe('선택', () => {
  it('이름표 클릭 → select(svid), 선택된 이름표 .sel·aria-pressed', async () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors(), stepId: 'DEP', selectedSvid: 1011 } })
    await w.get('[data-testid=diagram-tag-2002]').trigger('click')
    await w.get('[data-testid=diagram-tag-1001]').trigger('click')
    expect(w.emitted('select')).toEqual([[2002], [1001]])
    expect(w.get('[data-testid=diagram-tag-1011]').classes()).toContain('sel')
    expect(w.get('[data-testid=diagram-tag-1011]').attributes('aria-pressed')).toBe('true')
    expect(w.get('[data-testid=diagram-tag-1001]').element.tagName).toBe('BUTTON')
  })
})

describe('흐름·플라즈마(단계별)', () => {
  const flowsAt = (stepId: string, equipmentState: 'normal' | 'down' = 'normal', s = sensors()) => {
    const w = mount(EquipmentDiagram, { props: { sensors: s, stepId, equipmentState } })
    return {
      gas: w.findAll('.flow-gas').map((e) => e.attributes('data-flow')),
      exh: w.findAll('.flow-exh').map((e) => e.attributes('data-flow')),
      plasma: w.find('[data-testid=plasma-hatch]').exists(),
      step: w.get('[data-testid=diagram-step]').text(),
    }
  }
  it('DEP: 가스 3라인 + 배기 흐름, 플라즈마 빗금, 단계 이름 표시', () => {
    const f = flowsAt('DEP')
    expect(f.gas).toEqual(['sih4', 'nh3', 'n2', 'man-top', 'man-bot', 'inlet', 'plenum'])
    expect(f.exh).toEqual(['exhaust', 'out'])
    expect(f.plasma).toBe(true)
    expect(f.step).toContain('DEP · 증착')
  })
  it('STABILIZE: 가스 흐름, 플라즈마 없음(RF 꺼짐)', () => {
    const f = flowsAt('STABILIZE')
    expect(f.gas).toContain('sih4')
    expect(f.plasma).toBe(false)
  })
  it('PURGE: N2만, PUMP: 가스 흐름 0·배기만, 반송·단계 없음: 아무 흐름 없음', () => {
    expect(flowsAt('PURGE').gas).toEqual(['n2', 'man-bot', 'inlet', 'plenum'])
    const pump = flowsAt('PUMP')
    expect(pump.gas).toEqual([])
    expect(pump.exh).toEqual(['exhaust', 'out'])
    expect(pump.plasma).toBe(false)
    for (const s of ['TRANSFER', '']) {
      const f = flowsAt(s)
      expect([...f.gas, ...f.exh]).toEqual([])
      expect(f.plasma).toBe(false)
    }
  })
  it('수신 끊김이면 DEP라도 흐름·빗금 멈춤', () => {
    const f = flowsAt('DEP', 'down')
    expect([...f.gas, ...f.exh]).toEqual([])
    expect(f.plasma).toBe(false)
    expect(f.step).toContain('마지막 수신')
  })
  it('값도 본다: SiH4 유량 0이면 그 라인 멈춤, Vrms 0이면 플라즈마 없음', () => {
    const f = flowsAt('DEP', 'normal', sensors({ 2002: { value: 0 }, 1001: { value: 0 } }))
    expect(f.gas).not.toContain('sih4')
    expect(f.gas).toContain('nh3')
    expect(f.plasma).toBe(false)
  })
})

describe('layout 도움 함수', () => {
  it('processView 단계표 · fmtValue · apcAngle', () => {
    expect(processView('dep', 'normal').note).toBe('가스 SiH4·NH3·N2 공급 · RF 켜짐 · 플라즈마 · 배기 중')
    expect(processView('PUMP', 'normal').note).toBe('가스 닫힘 · RF 꺼짐 · 배기 중')
    expect(fmtValue(0.05, 'Torr')).toBe('0.05')
    expect(fmtValue(null, 'V')).toBe('—')
    expect([apcAngle(0), apcAngle(30), apcAngle(100), apcAngle(150)]).toEqual([0, 27, 90, 90])
  })
  it('APC 판 각도가 APC_POS 값을 따른다', () => {
    const w = mount(EquipmentDiagram, { props: { sensors: sensors({ 1011: { value: 100 } }), stepId: 'PUMP' } })
    expect(w.get('[data-testid=apc-plate]').attributes('transform')).toBe('rotate(90 483 428)')
  })
})
