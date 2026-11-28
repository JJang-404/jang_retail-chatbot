/**
 * 동시 다발 이상(W1-P3-06 Q) — 문제는 전부 보인다. 목업 API(브라우저 안 시뮬레이터)로 화면까지.
 *   배너 = 이상 1건마다 1개(제한 없음, 6건 넘으면 '나머지 n건 펼치기') · 끊김 > 지연 > 값 이상 → 시작 순
 *   장비 표 상태 칸 = 함께 있는 상태 전부 · 오른쪽 패널 = 경로 이상 구간 전부 + 값 이상 계통 전부 · 그림 = 이상 계통 센서 전부 적색
 *   수집 경로 화면 = 이상 구간 전부
 */
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { resetMock } from '@/api'
import { useMonitorStore } from '@/stores/monitor'
import EquipmentDiagram from '@/components/EquipmentDiagram.vue'
import MonitorView from './MonitorView.vue'
import PathMapView from './PathMapView.vue'

let t = Date.UTC(2026, 10, 27, 1, 0, 0)
let pinia: ReturnType<typeof createPinia>
beforeEach(() => {
  t = Date.UTC(2026, 10, 27, 1, 0, 0)
  resetMock(() => t)
  pinia = createPinia()
  setActivePinia(pinia)
})
async function settle() {
  for (let i = 0; i < 8; i++) await flushPromises()
}
async function mountMonitor() {
  const mon = useMonitorStore()
  await mon.load()
  const w = mount(MonitorView, { global: { plugins: [pinia] } })
  await settle()
  return { w, mon }
}
const banners = (w: Awaited<ReturnType<typeof mountMonitor>>['w']) =>
  w.findAll('[data-testid=alarm-banner]').map((b) => ({ eq: b.attributes('data-eq'), kind: b.attributes('data-fault-kind'), items: b.findAll('.item').length, what: b.find('.what').text() }))
const row = (w: Awaited<ReturnType<typeof mountMonitor>>['w'], id: string) => w.findAll('[data-testid=equipment-row]').find((r) => r.text().includes(id))!

describe('SCR-01 동시 다발', () => {
  it('한 장비 A07 + A08 → 배너 2개(계통마다 7항목)·표 "장비 이상 2"·패널 계통 2개·그림 NH3 유량·히터 온도 적색', async () => {
    const { w, mon } = await mountMonitor()
    await mon.inject('EQP-03', 'A07')
    t += 1000
    await mon.inject('EQP-03', 'A08')
    await settle()
    expect(banners(w)).toHaveLength(0) // 주입 직후는 알람 없음 — 웨이퍼가 쌓여야 한다(§R)
    t += 15_000 * 10
    await mon.load()
    await settle()
    const bs = banners(w)
    expect(bs).toHaveLength(2)
    expect(bs.every((b) => b.eq === 'EQP-03' && b.kind === 'value' && b.items === 7)).toBe(true)
    // 같은 종류(값 이상)는 먼저 시작한 것부터: A07(가스) → A08(온도)
    expect(bs.map((b) => b.what)).toEqual([expect.stringContaining('장비 이상(가스) · MFC 이상(NH3)'), expect.stringContaining('장비 이상(온도) · 온도 제어 이상')])
    expect(row(w, 'EQP-03').findAll('[data-testid=equipment-state]').map((x) => x.text())).toEqual(['장비 이상 2'])
    // 오른쪽 패널: 계통 2개(분류·센서·값/기대·규칙·시작 + 영향 웨이퍼) + 조치 선택
    expect(w.find('[data-testid=side-panel]').attributes('data-mode')).toBe('value')
    const blocks = w.findAll('[data-testid=side-value-anomaly]')
    // 패널 순서 = 서버 순서(심한 순, |z| 큰 것부터) — 두 계통이 모두 있는지만 본다
    expect(blocks.map((b) => b.attributes('data-group')).sort()).toEqual(['gas', 'thermal'])
    for (const b of blocks) {
      expect(b.findAll('[data-testid=side-classify] dt').map((x) => x.text())).toEqual(['분류', '센서', '값 / 기대', '판정', '시작'])
      expect(b.findAll('[data-testid=affected-wafers] .tag').length).toBeGreaterThan(0)
    }
    expect(w.findAll('[data-testid=action-option]')).toHaveLength(2)
    // 그림: 두 계통 판정 센서 모두 적색(알람 1건만 덮어쓰지 않음)
    const red = w.findComponent(EquipmentDiagram).props('sensors').filter((x) => x.state === 'anomaly').map((x) => x.svid)
    expect(red).toEqual(expect.arrayContaining([2001, 1004]))
    expect(red).not.toContain(2002) // 같은 가스 계통이어도 벗어나지 않은 SiH4 는 무색
    expect(w.findAll('.dtag.bad').map((x) => x.attributes('data-svid'))).toEqual(expect.arrayContaining(['2001', '1004']))

    // 다른 장비 LINK 끊김 + 또 다른 장비 A06 → 배너 합계 4개, 끊김이 맨 위
    await mon.inject('EQP-05', 'path:LINK')
    await mon.inject('EQP-07', 'A06')
    t += 15_000 * 10
    await mon.load()
    await settle()
    const all = banners(w)
    expect(all).toHaveLength(4)
    expect(all[0]).toMatchObject({ eq: 'EQP-05', kind: 'comm', items: 7 })
    expect(all.slice(1).map((b) => b.kind)).toEqual(['value', 'value', 'value'])
    expect(w.findAll('[data-testid=banner-more]')).toHaveLength(0)

    // 해제는 하나씩: A08만 풀면 EQP-03 값 배너 1개(해제 뒤 정상 웨이퍼가 쌓인 다음)
    await mon.clear('EQP-03', 'A08')
    t += 15_000 * 6
    await mon.load()
    await settle()
    expect(banners(w).filter((b) => b.eq === 'EQP-03').map((b) => b.what)).toEqual([expect.stringContaining('(가스)')])
  })

  it('끊긴 장비의 값 이상도 보인다: 표 "통신 끊김"+"장비 이상", 배너 끊김·값 2개, 패널 경로 구간 전부 + 계통, 그림 네이비 덮개 + NH3 적색', async () => {
    const { w, mon } = await mountMonitor()
    await mon.inject('EQP-05', 'A07')
    t += 15_000 * 10 // 값 이상이 쌓인 뒤 끊김이 겹친다
    await mon.load()
    await mon.inject('EQP-05', 'path:LINK')
    mon.select('EQP-05')
    await settle()
    const tags = row(w, 'EQP-05').findAll('[data-testid=equipment-state]')
    expect(tags.map((x) => x.text())).toEqual(['통신 끊김', '장비 이상'])
    expect(tags[0]!.attributes('data-state')).toBe('comm')
    expect(tags[1]!.classes()).toContain('alarm')
    expect(banners(w).map((b) => b.kind)).toEqual(['comm', 'value'])
    // 패널: 경로 이상 구간 전부(원인 LINK-05 + 확인 불가 장비 PC) → 값 이상 계통
    const pf = w.findAll('[data-testid=side-path-fault]')
    expect(pf.map((x) => x.attributes('data-hop-state'))).toEqual(['unknown', 'comm'])
    expect(pf[0]!.text()).toContain('확인 불가(상류 끊김)')
    expect(pf[1]!.text()).toContain('원인 구간')
    expect(w.find('[data-testid=comm-evidence]').attributes('data-state')).toBe('comm')
    expect(w.findAll('[data-testid=side-value-anomaly]').map((b) => b.attributes('data-group'))).toEqual(['gas'])
    // 그림: 끊김 덮개 + 끊기기 전 시작된 이상 센서는 적색, 나머지 미수신(네이비)
    const d = w.findComponent(EquipmentDiagram)
    expect(d.props('equipmentState')).toBe('down')
    expect(w.find('[data-testid=diagram-missing-cover]').exists()).toBe(true)
    expect(w.findAll('.dtag.bad').map((x) => x.attributes('data-svid'))).toEqual(['2001'])
    expect(w.findAll('.dtag[data-state=comm]')).toHaveLength(10)
  })

  it('이상 7건 → 배너 6개 + "나머지 1건 펼치기", 누르면 7개 · 끊김 4건이 값 이상 3건보다 위', async () => {
    const { w, mon } = await mountMonitor()
    for (const id of ['EQP-01', 'EQP-02', 'EQP-03', 'EQP-04']) await mon.inject(id, 'path:LINK')
    for (const id of ['EQP-05', 'EQP-06', 'EQP-07']) await mon.inject(id, 'A06')
    t += 15_000 * 10
    await mon.load()
    await settle()
    expect(mon.faults).toHaveLength(7)
    expect(banners(w)).toHaveLength(6)
    const more = w.find('[data-testid=banner-more]')
    expect(more.text()).toBe('나머지 1건 펼치기')
    await more.trigger('click')
    const all = banners(w)
    expect(all).toHaveLength(7)
    expect(all.map((b) => b.kind)).toEqual(['comm', 'comm', 'comm', 'comm', 'value', 'value', 'value'])
    expect(w.find('[data-testid=banner-more]').attributes('aria-expanded')).toBe('true')
  })
})

describe('SCR-02 이상 구간 전부', () => {
  it('끊김 + 다른 장비 지연 → 마지막 열에 이상 구간 전부(원인·확인 불가 포함), 원인 구간은 pathmap-suspect', async () => {
    const mon = useMonitorStore()
    await mon.load()
    await mon.inject('EQP-03', 'path:LINK')
    await mon.inject('EQP-06', 'path:delay')
    const w = mount(PathMapView, { global: { plugins: [pinia] } })
    await settle()
    const r3 = w.findAll('[data-testid=pathmap-row]').find((r) => r.text().includes('EQP-03'))!
    expect(r3.find('[data-testid=pathmap-suspect]').text()).toBe('LINK-03 끊김 · 원인 · 네트워크 담당')
    expect(r3.findAll('[data-testid=pathmap-fault]').map((x) => [x.text(), x.attributes('data-state')])).toEqual([['EQP-03 확인 불가 · 설비 담당', 'unknown']])
    const r6 = w.findAll('[data-testid=pathmap-row]').find((r) => r.text().includes('EQP-06'))!
    expect(r6.find('[data-testid=pathmap-suspect]').attributes('data-state')).toBe('delayed')
    expect(w.findAll('[data-testid=pathmap-suspect]')).toHaveLength(2)
  })
})
