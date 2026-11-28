/**
 * 배치(W1-P3-06 S) — 사용자 지적 "오른쪽 상세가 표를 덮어 장비 PC·LINK 칸이 안 보임" 재발 방지.
 *   SCR-02: 표 구역 | 분할선 | 상세 구역(형제 칸, 덮개 아님) · 분할선 키보드 ←/→·두 번 누름 → 상세 폭 바뀌고 브라우저에 기억 · [기본 크기로]
 *   SCR-02: 확인 불가 글자는 원인 상태로(목업 path:delay → '확인 불가(상류 지연)', 0.3.0)
 * 실제 겹침·잘림·한 글자 꺾임은 브라우저에서 잰다: node scripts/check-layout-all.mjs
 */
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { resetMock } from '@/api'
import { useMonitorStore } from '@/stores/monitor'
import PathMapView from './PathMapView.vue'

const T0 = Date.UTC(2026, 10, 27, 1, 0, 0)
let pinia: ReturnType<typeof createPinia>
beforeEach(() => {
  resetMock(() => T0)
  pinia = createPinia()
  setActivePinia(pinia)
  window.localStorage.clear()
})
async function settle() {
  for (let i = 0; i < 8; i++) await flushPromises()
}

describe('SCR-02 표 | 상세 배치', () => {
  it('상세는 표 구역의 형제 칸(표 안·위에 겹쳐 그리지 않음), 사이에 경계 손잡이', async () => {
    const mon = useMonitorStore()
    await mon.load()
    const w = mount(PathMapView, { global: { plugins: [pinia] } })
    await settle()
    const split = w.find('[data-testid=pathmap-split]')
    const kids = split.element.children
    expect([...kids].map((k) => (k as HTMLElement).dataset.testid)).toEqual(['pathmap-table-region', 'pathmap-split-handle', 'pathmap-detail'])
    expect(w.find('[data-testid=pathmap-table-region]').element.contains(w.find('[data-testid=pathmap-detail]').element)).toBe(false)
    expect(w.find('[data-testid=pathmap-detail]').attributes('style') ?? '').not.toMatch(/position|absolute|fixed/)
    // 표는 자기 상자 안에서만 스크롤
    expect(w.find('[data-testid=pathmap-table-scroll] table').exists()).toBe(true)
  })

  it('경계: ← 키 = 상세 넓힘(16px), 두 번 누름 = 기본 380, 값은 localStorage에 기억', async () => {
    const mon = useMonitorStore()
    await mon.load()
    const w = mount(PathMapView, { global: { plugins: [pinia] } })
    await settle()
    const h = w.find('[data-testid=pathmap-split-handle]')
    expect(h.attributes('role')).toBe('separator')
    await h.trigger('keydown', { key: 'ArrowLeft' })
    await settle()
    expect(window.localStorage.getItem('fmc-web.pathmap.detail-w')).toBe('396')
    await h.trigger('keydown', { key: 'ArrowRight', shiftKey: true })
    await settle()
    expect(window.localStorage.getItem('fmc-web.pathmap.detail-w')).toBe('332')
    await h.trigger('dblclick')
    await settle()
    expect(window.localStorage.getItem('fmc-web.pathmap.detail-w')).toBe('380')
  })

  it('[기본 크기로] = 이 화면 분할선 값 모두 기본값(380), 분할선은 role=separator·aria 값', async () => {
    window.localStorage.setItem('fmc-web.pathmap.detail-w', '520')
    const mon = useMonitorStore()
    await mon.load()
    const w = mount(PathMapView, { global: { plugins: [pinia] } })
    await settle()
    const h = w.find('[data-testid=pathmap-split-handle]')
    expect(h.attributes('aria-valuenow')).toBe('520')
    expect(h.attributes('aria-valuemin')).toBe('220')
    await w.find('[data-testid=reset-sizes]').trigger('click')
    await settle()
    expect(h.attributes('aria-valuenow')).toBe('380')
    expect(window.localStorage.getItem('fmc-web.pathmap.detail-w')).toBe('380')
  })

  it('원인 지연이면 장비 PC 칸은 "확인 불가(상류 지연)"(0.3.0), 범례는 상류 끊김·지연', async () => {
    const mon = useMonitorStore()
    await mon.load()
    await mon.inject('EQP-07', 'path:delay')
    const w = mount(PathMapView, { global: { plugins: [pinia] } })
    await settle()
    const row = w.findAll('[data-testid=pathmap-row]').find((r) => r.text().includes('EQP-07'))!
    const hops = row.findAll('[data-testid=pathmap-hop]')
    expect(hops[0]!.attributes('data-state')).toBe('unknown')
    expect(hops[0]!.text()).toBe('확인 불가(상류 지연)')
    expect(hops[1]!.attributes('data-state')).toBe('delayed')
    expect(w.find('[data-testid=pathmap-legend]').text()).toContain('확인 불가(상류 끊김·지연)')
  })
})
