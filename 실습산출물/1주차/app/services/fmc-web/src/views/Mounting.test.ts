/**
 * 화면 장착(W1-P3-06 L) — 장비 그림·스키마 브라우저를 화면에 붙인 배선.
 *   SCR-01: 스냅샷 → EquipmentDiagram props(센서·Step·장비 상태·선택 센서) · 이름표 클릭 → 추세 센서 · 이상 적색 / 끊김 네이비
 *   SCR-02: 구간 상태 unknown → '확인 불가(상류 끊김)' 중립, 원인 구간만 네이비 점멸
 *   SCR-05: SchemaBrowser insert-sql → SQL 창 바꿈, insert-column → 커서 자리에 끼움, 빈 SQL 창은 회색 예시 유지
 *   실제 모드 스냅샷: 200 → 엔드포인트 값, 404 → 예외(W1-P3-06 N에서 추세 대체 삭제)
 */
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, resetMock } from '@/api'
import { realLive } from '@/api/real/fmcReal'
import { useMonitorStore } from '@/stores/monitor'
import EquipmentDiagram from '@/components/EquipmentDiagram.vue'
import SchemaBrowser from '@/components/SchemaBrowser.vue'
import DemoBar from '@/components/DemoBar.vue'
import MonitorView from './MonitorView.vue'
import PathMapView from './PathMapView.vue'
import DataView from './DataView.vue'

const T0 = Date.UTC(2026, 10, 27, 1, 0, 0)
let t = T0
let pinia: ReturnType<typeof createPinia>
beforeEach(() => {
  t = T0
  resetMock(() => t)
  pinia = createPinia()
  setActivePinia(pinia)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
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

describe('SCR-01 장비 그림 장착', () => {
  it('스냅샷 → 그림 props: 센서 11개·Step(목업 S1~S3 → STABILIZE·DEP·PURGE)·장비 상태 = 행 상태·선택 센서 = 추세 센서', async () => {
    const snap = vi.spyOn(api, 'snapshot')
    const { w, mon } = await mountMonitor()
    expect(snap).toHaveBeenCalledWith('EQP-01')
    const d = w.findComponent(EquipmentDiagram)
    expect(d.exists()).toBe(true)
    expect(w.find('[data-testid=slot-equipment-diagram] [data-testid=equipment-diagram]').exists()).toBe(true)
    const p = d.props()
    expect(p.sensors).toHaveLength(11)
    expect(p.sensors.every((x) => x.state === 'normal' && Number.isFinite(x.value))).toBe(true)
    expect(['STABILIZE', 'DEP', 'PURGE']).toContain(p.stepId)
    expect(p.equipmentState).toBe(mon.equipment.find((e) => e.equipment_id === 'EQP-01')!.state)
    expect(p.selectedSvid).toBe(Number((w.find('[data-testid=sensor-select]').element as HTMLSelectElement).value))
    expect(p.equipmentId).toBe('EQP-01')
    expect(w.find('[data-testid=diagram-source]').attributes('data-source')).toBe('snapshot')
    // 정상 = 색 0건(그림 포함)
    expect(w.findAll('[data-state]')).toHaveLength(0)
    expect(w.findAll('.dtag.bad')).toHaveLength(0)
  })

  it('이름표 클릭 → 추세 센서가 그 센서로(select 값·trend 조회 svid·그림 선택 표시)', async () => {
    const trend = vi.spyOn(api, 'trend')
    const { w } = await mountMonitor()
    trend.mockClear()
    await w.find('[data-testid=diagram-tag-1003]').trigger('click')
    await settle()
    expect((w.find('[data-testid=sensor-select]').element as HTMLSelectElement).value).toBe('1003')
    expect(trend).toHaveBeenCalledWith('EQP-01', 1003, 100, 'pre')
    expect(w.findComponent(EquipmentDiagram).props('selectedSvid')).toBe(1003)
    expect(w.find('[data-testid=diagram-tag-1003]').attributes('aria-pressed')).toBe('true')
  })

  it('A06 EQP-05 → 그림 장비 상태 anomaly, OES 이름표 적색(.bad)·기대값, 다른 이름표 무색', async () => {
    const { w, mon } = await mountMonitor()
    await mon.inject('EQP-05', 'A06')
    t += 15_000 * 10 // 값 이상은 웨이퍼가 쌓이며 서서히 커진다(§R)
    await mon.load()
    await settle()
    const d = w.findComponent(EquipmentDiagram)
    expect(d.props('equipmentId')).toBe('EQP-05')
    expect(d.props('equipmentState')).toBe('anomaly')
    expect(d.props('sensors').filter((x) => x.state === 'anomaly').map((x) => x.svid)).toEqual([9701])
    expect(w.findAll('.dtag.bad').map((t) => t.attributes('data-svid'))).toEqual(['9701'])
    expect(w.find('[data-testid=diagram-tag-9701]').text()).toContain('기대')
    expect(d.props('selectedSvid')).toBe(9701) // 알람 센서가 추세 센서
  })

  it('LINK 끊김 EQP-03 → 그림 장비 상태 down, 이름표 11개 모두 네이비(data-state=comm)·미수신 덮개', async () => {
    const { w, mon } = await mountMonitor()
    await mon.inject('EQP-03', 'path:LINK')
    await settle()
    const d = w.findComponent(EquipmentDiagram)
    expect(d.props('equipmentState')).toBe('down')
    expect(w.findAll('.dtag[data-state=comm]')).toHaveLength(11)
    expect(w.find('[data-testid=diagram-missing-cover]').exists()).toBe(true)
    expect(w.find('[data-testid=diagram-link]').attributes('data-state')).toBe('comm')
  })

  it('장비를 바꾸면 그 장비 스냅샷으로(이전 장비 그림 남지 않음)', async () => {
    const { w, mon } = await mountMonitor()
    mon.select('EQP-07')
    await settle()
    expect(w.findComponent(EquipmentDiagram).props('equipmentId')).toBe('EQP-07')
  })
})

describe('SCR-02 확인 불가(상류 끊김)', () => {
  it('LINK-03 끊김 → 원인 구간만 네이비 점멸, 가려진 구간은 data-state=unknown + 서버 note "확인 불가(상류 끊김)"(점멸·네이비 없음)', async () => {
    const mon = useMonitorStore()
    await mon.load()
    await mon.inject('EQP-03', 'path:LINK')
    const w = mount(PathMapView, { global: { plugins: [pinia] } })
    await settle()
    const row = w.findAll('[data-testid=pathmap-row]').find((r) => r.text().includes('EQP-03'))!
    const hops = row.findAll('[data-testid=pathmap-hop]')
    expect(hops.map((h) => h.attributes('data-state') ?? 'ok')).toEqual(['unknown', 'comm', 'ok', 'unknown', 'unknown', 'unknown'])
    expect(hops[1]!.classes()).toContain('blink')
    for (const h of [hops[0]!, ...hops.slice(3)]) {
      expect(h.text()).toBe('확인 불가(상류 끊김)')
      expect(h.classes()).not.toContain('blink')
    }
    expect(w.find('[data-testid=pathmap-legend]').text()).toContain('확인 불가(상류 끊김·지연)') // 범례는 두 가지(0.3.0)
    // 다른 장비 행에는 unknown 없음
    expect(w.findAll('[data-testid=pathmap-hop][data-state=unknown]')).toHaveLength(4)
  })
})

describe('SCR-05 스키마 브라우저 장착', () => {
  async function mountData() {
    const w = mount(DataView, { global: { plugins: [pinia] }, attachTo: document.body })
    await settle()
    await new Promise((r) => setTimeout(r, 120))
    await settle()
    return w
  }
  const editor = (w: Awaited<ReturnType<typeof mountData>>) => w.find('[data-testid=sql-editor]').element as HTMLTextAreaElement

  it('왼쪽 자리에 SchemaBrowser(run-id=live), 안내 한 줄, 빈 SQL 창은 회색 예시 그대로', async () => {
    const w = await mountData()
    const sb = w.findComponent(SchemaBrowser)
    expect(sb.exists()).toBe(true)
    expect(sb.props('runId')).toBe('live')
    expect(w.find('[data-testid=slot-schema-browser] [data-testid=schema-browser]').exists()).toBe(true)
    expect(w.find('[data-testid=data-howto]').text()).toBe('왼쪽에서 표·열을 고르면 SQL 창에 들어감 · 빈칸이면 회색 예시를 Tab으로 채움')
    expect(editor(w).value).toBe('')
    expect(editor(w).placeholder).toMatch(/^SELECT /)
    w.unmount()
  })

  it('insert-sql → SQL 창 내용을 바꾸고(이전 결과 지움) 실행하면 그 SQL로', async () => {
    const run = vi.spyOn(api, 'runSql')
    const w = await mountData()
    await w.find('[data-testid=sql-editor]').setValue('SELECT 1 FROM ops.alert')
    w.findComponent(SchemaBrowser).vm.$emit('insert-sql', "SELECT * FROM bronze.trace WHERE run_id = 'live' LIMIT 10")
    await settle()
    expect(editor(w).value).toBe("SELECT * FROM bronze.trace WHERE run_id = 'live' LIMIT 10")
    expect(editor(w).placeholder).toBe('') // 글자가 있으면 회색 예시 없음
    await w.find('[data-testid=sql-run]').trigger('click')
    await settle()
    expect(run).toHaveBeenCalledWith("SELECT * FROM bronze.trace WHERE run_id = 'live' LIMIT 10")
    w.unmount()
  })

  it('insert-column → 커서 자리에 끼움(앞뒤 빈칸 보충), 커서는 끼운 글자 뒤', async () => {
    const w = await mountData()
    await w.find('[data-testid=sql-editor]').setValue('SELECT  FROM bronze.trace')
    editor(w).setSelectionRange(7, 7)
    w.findComponent(SchemaBrowser).vm.$emit('insert-column', 'value')
    await settle()
    expect(editor(w).value).toBe('SELECT value FROM bronze.trace')
    expect(editor(w).selectionStart).toBe('SELECT value'.length)
    // 쉼표 뒤·글자 앞이면 빈칸 하나씩
    editor(w).setSelectionRange('SELECT value,'.length, 'SELECT value,'.length)
    await w.find('[data-testid=sql-editor]').setValue('SELECT value,FROM bronze.trace')
    editor(w).setSelectionRange('SELECT value,'.length, 'SELECT value,'.length)
    w.findComponent(SchemaBrowser).vm.$emit('insert-column', "record ->> 'sensor_name'")
    await settle()
    expect(editor(w).value).toBe("SELECT value,record ->> 'sensor_name' FROM bronze.trace")
    w.unmount()
  })

  it('빈 SQL 창에 열을 끼우면 그 글자만 들어간다(회색 예시는 글자가 생겨 사라짐)', async () => {
    const w = await mountData()
    w.findComponent(SchemaBrowser).vm.$emit('insert-column', 'equipment_id')
    await settle()
    expect(editor(w).value).toBe('equipment_id')
    w.unmount()
  })
})

describe('실제 모드 스냅샷(W1-P3-06 N: 엔드포인트만, 추세 대체 없음)', () => {
  it('404 → 예외(화면은 \'센서 값 조회 실패\' 한 줄), 추세 대체 조회·60초 재질의 없음', async () => {
    const urls: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      urls.push(url)
      return new Response(JSON.stringify({ code: 'NOT_FOUND', message: 'EQP-99 없음' }), { status: 404 })
    }))
    await expect(realLive.snapshot('EQP-99')).rejects.toThrow()
    await expect(realLive.snapshot('EQP-99')).rejects.toThrow()
    expect(urls).toEqual(['/api/fmc/equipment/EQP-99/snapshot', '/api/fmc/equipment/EQP-99/snapshot'])
  })

  it('200 → 엔드포인트 값 그대로(source=snapshot), 대체 조회 없음', async () => {
    const urls: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      urls.push(url)
      return new Response(JSON.stringify({
        equipment_id: 'EQP-05', state: 'anomaly', step_id: 'DEP', wafer_id: 'W', lot_id: 'L', as_of: '2026-11-27T05:00:00Z',
        sensors: [{ svid: 9701, sensor_name: 'SPOES_N367', unit: 'count', value: 74.6, expected: 80, state: 'anomaly', last_ts: '2026-11-27T05:00:00Z' },
          { svid: 1001, sensor_name: 'HF_VRMS', unit: 'V', value: 'x', expected: null, state: 'weird', last_ts: null }],
      }), { status: 200 })
    }))
    const s = await realLive.snapshot('EQP-05')
    expect(urls).toEqual(['/api/fmc/equipment/EQP-05/snapshot'])
    expect(s).toMatchObject({ source: 'snapshot', state: 'anomaly', step_id: 'DEP' })
    expect(s.sensors[0]).toMatchObject({ svid: 9701, value: 74.6, state: 'anomaly' })
    expect(s.sensors[1]).toMatchObject({ value: null, state: 'normal' }) // 숫자 아님 → null, 모르는 상태 → normal
  })
})

describe('W1-P3-06 N 최종 다듬기', () => {
  it('라인 상태: 첫 응답 전 \'조회 중\' → 장비 행이 오면 경로 8개를 기다리지 않고 바로 \'8대 정상\'', async () => {
    const mon = useMonitorStore()
    expect(mon.lineLabel).toBe('조회 중')
    let release!: () => void
    const gate = new Promise<void>((r) => (release = r))
    const realPath = api.path.bind(api)
    vi.spyOn(api, 'path').mockImplementation(async (id) => {
      await gate
      return realPath(id)
    })
    const p = mon.load()
    await settle()
    expect(mon.lineLabel).toBe('8대 정상')
    expect(mon.lastLoaded).toBeNull() // 경로는 아직
    release()
    await p
    expect(mon.paths).toHaveLength(8)
    expect(mon.lastLoaded).not.toBeNull()
  })

  it('라인 상태: 첫 조회 실패면 \'조회 실패\'(빈 \'—\' 아님)', async () => {
    const mon = useMonitorStore()
    vi.spyOn(api, 'equipment').mockRejectedValue(new Error('HTTP 503'))
    await mon.load()
    expect(mon.lineLabel).toBe('조회 실패')
    expect(mon.loadError).toContain('503')
  })

  it('조회 중에 다시 부르면 겹치지 않고 끝난 뒤 한 번 더(3번 불러도 조회 2번)', async () => {
    const mon = useMonitorStore()
    const eq = vi.spyOn(api, 'equipment')
    await Promise.all([mon.load(), mon.load(), mon.load()])
    expect(eq).toHaveBeenCalledTimes(2)
  })

  it('[그림 접기] → 그림 숨김·제목 옆 상태 글자, 브라우저에 기억(다시 열어도 접힘) · [그림 펼치기]로 복귀', async () => {
    window.localStorage.removeItem('fmc-web.monitor.diagram-folded')
    const { w } = await mountMonitor()
    expect(w.find('[data-testid=equipment-diagram]').exists()).toBe(true)
    expect(w.find('[data-testid=diagram-source]').text()).toMatch(/^센서 값 \d\d:\d\d:\d\d 기준$/)
    await w.find('[data-testid=diagram-fold]').trigger('click')
    expect(w.find('[data-testid=equipment-diagram]').exists()).toBe(false)
    expect(w.find('[data-testid=focus-state]').text()).toBe('정상')
    expect(w.find('[data-testid=diagram-fold]').text()).toBe('그림 펼치기')
    expect(window.localStorage.getItem('fmc-web.monitor.diagram-folded')).toBe('1')
    w.unmount()
    const again = mount(MonitorView, { global: { plugins: [pinia] } })
    await settle()
    expect(again.find('[data-testid=equipment-diagram]').exists()).toBe(false)
    await again.find('[data-testid=diagram-fold]').trigger('click')
    expect(again.find('[data-testid=equipment-diagram]').exists()).toBe(true)
    expect(window.localStorage.getItem('fmc-web.monitor.diagram-folded')).toBe('0')
  })

  it('저장소를 못 쓰면(예외) 기본 펼침, 접기 단추는 그대로 동작', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('SecurityError')
    })
    const { w } = await mountMonitor()
    expect(w.find('[data-testid=equipment-diagram]').exists()).toBe(true)
    await w.find('[data-testid=diagram-fold]').trigger('click')
    expect(w.find('[data-testid=equipment-diagram]').exists()).toBe(false)
  })

  it('시연 줄: 끊김 해제 뒤 재전송(스풀) 1줄 — 주입 중·10분 지난 기록은 숨김', async () => {
    const mon = useMonitorStore()
    const at = new Date(Date.now() - 30_000).toISOString()
    mon.demo = { running: true, wafer_period_s: 15, injected: [], last_flush: { equipment_id: 'EQP-03', count: 196, seconds: 0.2, at, max_delay_s: 30.08 } }
    const w = mount(DemoBar, { global: { plugins: [pinia] } })
    expect(w.find('[data-testid=demo-flush]').text()).toMatch(/^재전송 EQP-03 196건 · \d\d:\d\d:\d\d · 최대 30초 늦게 도착$/)
    mon.demo = { ...mon.demo, injected: [{ equipment_id: 'EQP-03', kind: 'path:LINK', since: at }] }
    await settle()
    expect(w.find('[data-testid=demo-flush]').exists()).toBe(false) // 주입 중이면 숨김
    mon.demo = { ...mon.demo, injected: [], last_flush: { ...mon.demo.last_flush!, at: new Date(Date.now() - 700_000).toISOString() } }
    await settle()
    expect(w.find('[data-testid=demo-flush]').exists()).toBe(false)
  })

  it('작은 그림: 끊김 이름표 보조 줄 없음(aria 는 미수신), 증착 밖 단계 이상 이름표는 \'기대 n(증착 평균)\'', () => {
    const sensors = [{ svid: 9701, sensor_name: 'SPOES_N367', unit: 'count', value: 18.8, expected: 80.1, state: 'anomaly' as const }]
    const a = mount(EquipmentDiagram, { props: { sensors, stepId: 'STABILIZE', equipmentState: 'anomaly', maxStageHeight: 390 } })
    expect(a.find('[data-testid=diagram-tag-9701] .sub').text()).toBe('기대 80.1(증착 평균)')
    const dep = mount(EquipmentDiagram, { props: { sensors, stepId: 'DEP', equipmentState: 'anomaly', maxStageHeight: 390 } })
    expect(dep.find('[data-testid=diagram-tag-9701] .sub').text()).toBe('기대 80.1')
    const down = mount(EquipmentDiagram, { props: { sensors: [{ ...sensors[0]!, state: 'missing' as const }], stepId: 'DEP', equipmentState: 'down', maxStageHeight: 390 } })
    expect(down.find('[data-testid=diagram-tag-9701] .sub').exists()).toBe(false)
    expect(down.find('[data-testid=diagram-tag-9701]').attributes('aria-label')).toContain('미수신')
  })

  it('그림 크기: SCR-01 은 maxStageHeight 390(가로 600 이하)으로 그림과 추세를 한 화면에', async () => {
    const { w } = await mountMonitor()
    const d = w.findComponent(EquipmentDiagram)
    expect(d.props('maxStageHeight')).toBe(390)
    expect((d.element as HTMLElement).style.maxWidth).toBe('600px')
  })
})
