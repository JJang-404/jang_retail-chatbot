/**
 * 이력은 장비마다 다르게 · 로그 내역 · 전체 ↔ 장비별(W1-P3-06 T) — 사용자 지적 3건의 재발 방지.
 *   T 1 목업 이력이 8대 모두 다르다(시각·건수·종류) — "그냥 똑같은 거 8개로 한 거잖아요"
 *   T 2 SCR-06 로그 내역: 300줄 상한·안내 글자, 종류·심각도·글자 거르기, 멈춤 단추 — "이건 로그도 없나요?"
 *   T 3 전체 ↔ 장비별: 선택 상자에 8대 전부·기록 없으면 '기록 없음', 고른 장비는 화면을 옮겨도 유지, 전체 알람 패널 건수
 */
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, resetMock } from '@/api'
import { FALLBACK_IDS, useMonitorStore } from '@/stores/monitor'
import HistoryView from './HistoryView.vue'
import LogsView from './LogsView.vue'
import MonitorView from './MonitorView.vue'

const T0 = Date.UTC(2026, 10, 27, 1, 0, 0)
let t = T0
let pinia: ReturnType<typeof createPinia>
beforeEach(() => {
  t = T0
  resetMock(() => t)
  pinia = createPinia()
  setActivePinia(pinia)
  window.localStorage.clear()
  vi.restoreAllMocks()
})
async function settle() {
  for (let i = 0; i < 8; i++) await flushPromises()
}
async function withStore() {
  const mon = useMonitorStore()
  await mon.load()
  return mon
}
const mountView = (c: Parameters<typeof mount>[0]) => mount(c, { global: { plugins: [pinia] } })

describe('T 1 — 이력은 장비마다 다르다', () => {
  it('8대가 서로 다른 시각·건수·종류의 상태 전이를 갖는다(한 장비는 기록 없음)', async () => {
    const mon = await withStore()
    const sigOf = (eq: string) =>
      mon.alerts.filter((a) => a.equipment_id === eq).map((a) => `${a.at_ts}|${a.kind}|${a.to_state}|${a.message}`).join('\n')
    const sigs = FALLBACK_IDS.map(sigOf)
    // 어느 두 장비도 이력이 같지 않다(같은 것을 8개로 복사한 것이 아님)
    expect(new Set(sigs).size).toBe(8)
    const counts = FALLBACK_IDS.map((e) => mon.alerts.filter((a) => a.equipment_id === e).length)
    expect(new Set(counts).size).toBeGreaterThan(2)
    expect(counts.filter((n) => n === 0)).toHaveLength(1) // '기록 없음' 확인용 장비 1대
    // 종류도 섞여 있다(경로 끊김·지연 · 값 이상 · 재인증)
    expect(new Set(mon.alerts.map((a) => a.kind))).toEqual(new Set(['path', 'value', 'requal']))
    expect(new Set(mon.alerts.map((a) => a.to_state))).toEqual(new Set(['down', 'delayed', 'anomaly', 'requal', 'ok', 'normal']))
  })

  it('씨앗은 고정 — 같은 시각으로 다시 만들면 같은 이력', async () => {
    const a = (await withStore()).alerts.map((x) => `${x.at_ts}|${x.equipment_id}|${x.message}`)
    resetMock(() => t)
    setActivePinia(createPinia())
    const b = (await withStore()).alerts.map((x) => `${x.at_ts}|${x.equipment_id}|${x.message}`)
    expect(b).toEqual(a)
  })
})

describe('T 3 — 이력 화면 전체 ↔ 장비별', () => {
  it('장비 선택 상자는 항상 8대, 기록 없는 장비는 "기록 없음" · 고르면 표도 "기록 없음"', async () => {
    const mon = await withStore()
    const w = mountView(HistoryView)
    await settle()
    const opts = w.find('[data-testid=history-equipment]').findAll('option')
    expect(opts).toHaveLength(9) // 전체 + 8대
    expect(opts[0]!.text()).toContain('전체')
    const empty = FALLBACK_IDS.find((e) => !mon.alerts.some((a) => a.equipment_id === e))!
    expect(opts.find((o) => o.attributes('value') === empty)!.text()).toContain('기록 없음')
    await w.find('[data-testid=history-equipment]').setValue(empty)
    await settle()
    expect(w.find('[data-testid=history-none]').exists()).toBe(true)
    expect(w.findAll('[data-testid=history-row]')).toHaveLength(0)
  })

  it('전체에서 행을 누르면 그 장비로 좁혀지고, 상위 경로 [전체로]로 되돌아온다', async () => {
    const mon = await withStore()
    const w = mountView(HistoryView)
    await settle()
    expect(mon.scope).toBe('all')
    const all = w.findAll('[data-testid=history-row]').length
    const row = w.findAll('[data-testid=history-row]')[0]!
    const eq = row.text().match(/EQP-0\d/)![0]
    await row.trigger('click')
    await settle()
    expect(mon.scope).toBe('one')
    expect(mon.selected).toBe(eq)
    const rows = w.findAll('[data-testid=history-row]')
    expect(rows.length).toBeLessThan(all)
    expect(rows.every((r) => r.text().includes(eq))).toBe(true)
    expect(w.find('[data-testid=history-crumb]').text()).toContain(eq)
    await w.find('[data-testid=history-back]').trigger('click')
    await settle()
    expect(mon.scope).toBe('all')
    expect(w.findAll('[data-testid=history-row]')).toHaveLength(all)
  })

  it('고른 장비는 화면을 옮겨도 유지 — 이력에서 고른 장비로 로그가 열린다', async () => {
    const mon = await withStore()
    const h = mountView(HistoryView)
    await settle()
    await h.find('[data-testid=history-equipment]').setValue('EQP-03')
    await settle()
    expect([mon.scope, mon.selected]).toEqual(['one', 'EQP-03'])
    const spy = vi.spyOn(api, 'logs')
    const l = mountView(LogsView)
    await settle()
    expect(spy.mock.calls[0]![0]).toMatchObject({ equipment_id: 'EQP-03' })
    expect(l.find('[data-testid=logs-crumb]').text()).toContain('EQP-03')
    expect(l.findAll('[data-testid=logs-row]').every((r) => r.attributes('data-eq') === 'EQP-03')).toBe(true)
  })
})

describe('T 3 — 장비 선택 상자 값 ↔ 표', () => {
  it.each([['history', HistoryView, 'history-row'], ['logs', LogsView, 'logs-row']] as const)('%s: 상자의 값이 표와 항상 같다(전체 ↔ EQP-03)', async (id, View, row) => {
    const mon = await withStore()
    const w = mountView(View)
    await settle()
    const sel = w.find(`[data-testid=${id}-equipment]`)
    const el = sel.element as HTMLSelectElement
    expect(el.value).toBe('all')
    expect(el.selectedOptions[0]!.text).toContain('전체')
    const all = w.findAll(`[data-testid=${row}]`).length
    await sel.setValue('EQP-03') // 한 번의 선택으로 바로 좁혀진다
    await settle()
    expect([el.value, mon.scope, mon.selected]).toEqual(['EQP-03', 'one', 'EQP-03'])
    const rows = w.findAll(`[data-testid=${row}]`)
    expect(rows.length).toBeGreaterThan(0)
    expect(rows.length).toBeLessThan(all)
    expect(rows.every((r) => r.text().includes('EQP-03'))).toBe(true)
    await sel.setValue('all')
    await settle()
    expect([el.value, mon.scope]).toEqual(['all', 'all'])
    expect(w.findAll(`[data-testid=${row}]`)).toHaveLength(all)
  })
})

describe('T 3 — 로그 선택지에는 줄 수를 쓰지 않는다', () => {
  it('로그 선택지는 장비 ID만(숫자 없음), 이력 선택지는 건수가 실제 행 수와 같다', async () => {
    await withStore()
    const l = mountView(LogsView)
    await settle()
    const texts = l.find('[data-testid=logs-equipment]').findAll('option').map((o) => o.text())
    expect(texts[0]).toContain('전체')
    for (const t of texts.slice(1)) expect(t).not.toMatch(/\d+\s*줄/)
    const h = mountView(HistoryView)
    await settle()
    const sel = h.find('[data-testid=history-equipment]')
    const opt = sel.findAll('option').find((o) => /EQP-03 · \d+건/.test(o.text()))!
    const n = Number(opt.text().match(/(\d+)건/)![1])
    await sel.setValue('EQP-03')
    await settle()
    expect(h.findAll('[data-testid=history-row]')).toHaveLength(n)
  })
})

describe('T 2 — SCR-06 로그 내역', () => {
  it('trace·heartbeat·alert를 시간 역순으로 합쳐 보이고, 300줄을 넘으면 안내를 띄운다', async () => {
    await withStore()
    const w = mountView(LogsView)
    await settle()
    const rows = w.findAll('[data-testid=logs-row]')
    expect(rows.length).toBe(300)
    expect(w.find('[data-testid=logs-truncated]').text()).toContain('최근 300줄만')
    // 시간 역순
    const ts = rows.map((r) => r.find('.t').text())
    expect([...ts].sort().reverse()).toEqual(ts)
    // 수집·생존이 섞여 있다(가장 최근 300줄은 평소 수집 기록이 대부분 — 전이는 종류 거르기로 본다)
    expect(new Set(rows.map((r) => r.attributes('data-source')))).toEqual(new Set(['trace', 'heartbeat']))
  })

  it('새 상태 전이는 맨 위에 alert 줄로 들어온다(끊김 = 알람)', async () => {
    const mon = await withStore()
    const w = mountView(LogsView)
    await settle()
    await mon.inject('EQP-03', 'path:LINK')
    await settle()
    const top = w.findAll('[data-testid=logs-row]')[0]!
    expect(top.attributes('data-source')).toBe('alert')
    expect(top.attributes('data-level')).toBe('alarm')
    expect(top.attributes('data-state')).toBe('comm')
    expect(top.text()).toContain('LINK-03')
  })

  it('거르기: 종류·심각도·글자 검색', async () => {
    await withStore()
    const w = mountView(LogsView)
    await settle()
    await w.find('[data-testid=logs-source]').setValue('alert')
    await settle()
    let rows = w.findAll('[data-testid=logs-row]')
    expect(rows.length).toBeGreaterThan(0)
    expect(rows.every((r) => r.attributes('data-source') === 'alert')).toBe(true)
    expect(w.find('[data-testid=logs-truncated]').exists()).toBe(false)

    await w.find('[data-testid=logs-level]').setValue('alarm')
    await settle()
    rows = w.findAll('[data-testid=logs-row]')
    expect(rows.every((r) => r.attributes('data-level') === 'alarm')).toBe(true)

    await w.find('[data-testid=logs-level]').setValue('all')
    await w.find('[data-testid=logs-search]').setValue('LINK-03')
    await settle()
    rows = w.findAll('[data-testid=logs-row]')
    expect(rows.length).toBeGreaterThan(0)
    expect(rows.every((r) => r.text().includes('LINK-03'))).toBe(true)

    await w.find('[data-testid=logs-search]').setValue('그런 글자는 없다')
    await settle()
    expect(w.find('[data-testid=logs-none]').text()).toContain('기록 없음')
  })

  it('줄을 누르면 원본 값(detail)이 펼쳐진다', async () => {
    await withStore()
    const w = mountView(LogsView)
    await settle()
    expect(w.find('[data-testid=logs-detail]').exists()).toBe(false)
    await w.findAll('[data-testid=logs-row]')[0]!.trigger('click')
    await settle()
    expect(w.find('[data-testid=logs-detail]').exists()).toBe(true)
    await w.findAll('[data-testid=logs-row]')[0]!.trigger('click')
    await settle()
    expect(w.find('[data-testid=logs-detail]').exists()).toBe(false)
  })

  it('[멈춤]이면 주기 조회를 건너뛰고, [이어보기]로 다시 받는다', async () => {
    const mon = await withStore()
    const w = mountView(LogsView)
    await settle()
    const spy = vi.spyOn(api, 'logs')
    mon.lastLoaded = new Date(t + 5_000)
    await settle()
    expect(spy).toHaveBeenCalledTimes(1)

    await w.find('[data-testid=logs-pause]').trigger('click')
    await settle()
    expect(w.find('[data-testid=logs-pause]').text()).toBe('이어보기')
    mon.lastLoaded = new Date(t + 10_000)
    await settle()
    expect(spy).toHaveBeenCalledTimes(1) // 멈춤 — 늘지 않는다

    await w.find('[data-testid=logs-pause]').trigger('click')
    mon.lastLoaded = new Date(t + 15_000)
    await settle()
    expect(spy).toHaveBeenCalledTimes(2)
  })

  it('장비 선택 상자는 로그에서도 8대 전부 · 요약 패널에 장비별 줄 수', async () => {
    await withStore()
    const w = mountView(LogsView)
    await settle()
    expect(w.find('[data-testid=logs-equipment]').findAll('option')).toHaveLength(9)
    expect(w.findAll('[data-testid=logs-eq-row]')).toHaveLength(8)
  })
})

describe('T 3 — 모니터링에서 고른 장비가 이력·로그로 이어진다', () => {
  it('장비 8대 표에서 한 대를 누르면 장비별 보기가 되고, 이력도 그 장비로 열린다', async () => {
    const mon = await withStore()
    const w = mountView(MonitorView)
    await settle()
    expect(mon.scope).toBe('all')
    await w.findAll('[data-testid=equipment-row]')[1]!.trigger('click')
    await settle()
    expect([mon.scope, mon.selected]).toEqual(['one', 'EQP-02'])
    const h = mountView(HistoryView)
    await settle()
    expect(h.find('[data-testid=history-crumb]').text()).toContain('EQP-02')
    expect(h.findAll('[data-testid=history-row]').every((r) => r.text().includes('EQP-02'))).toBe(true)
  })
})

describe('T 3 — SCR-01 전체 알람 패널', () => {
  it('정상이면 "현재 알람 없음"(색 0건)', async () => {
    await withStore()
    const w = mountView(MonitorView)
    await settle()
    expect(w.find('[data-testid=alarm-board-none]').text()).toContain('알람 없음')
    expect(w.findAll('[data-state]')).toHaveLength(0)
  })

  it('이상 2대 주입 → 살아 있는 알람 전부를 한 목록으로, 장비별 건수, 줄을 누르면 그 장비로', async () => {
    const mon = await withStore()
    const w = mountView(MonitorView)
    await settle()
    await mon.inject('EQP-03', 'path:LINK')
    await mon.inject('EQP-05', 'path:PC')
    await settle()
    const rows = w.findAll('[data-testid=alarm-board-row]')
    expect(rows).toHaveLength(mon.faults.length)
    expect(new Set(rows.map((r) => r.attributes('data-eq')))).toEqual(new Set(['EQP-03', 'EQP-05']))
    // 배너와 같은 원천 — 건수가 같다
    expect(rows.length).toBe(w.findAll('[data-testid=alarm-banner]').length)
    const counts = w.findAll('[data-testid=alarm-board-count]').map((c) => c.text())
    expect(counts).toEqual(['EQP-03 1건', 'EQP-05 1건'])
    expect(rows[0]!.attributes('data-state')).toBe('comm')

    await rows.find((r) => r.attributes('data-eq') === 'EQP-05')!.trigger('click')
    await settle()
    expect([mon.scope, mon.selected]).toEqual(['one', 'EQP-05'])
    expect(w.findAll('[data-testid=alarm-board-row]').every((r) => r.attributes('data-eq') === 'EQP-05')).toBe(true)
    await w.find('[data-testid=alarm-back]').trigger('click')
    await settle()
    expect(w.findAll('[data-testid=alarm-board-row]')).toHaveLength(2)
  })
})
