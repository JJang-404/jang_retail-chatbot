/**
 * 화면 렌더링(목업 API, 브라우저 안 시뮬레이터) — W1-P3-06.
 *   SCR-01: 정상 = 색 0건(FMC-F008-AC3) · 끊김 주입 → 행·상태 글자 data-state="comm" + .blink(네이비, comm.css) · 값 이상 주입 → 배너 7항목·이탈 점
 *   SCR-05: SQL 결과 표·그래프·실행 정보 / 쓰기 SQL 거절 사유(DB 호출 0) / 전처리·원본 전환(제외·보정 점과 사유)
 *   시연 줄: [주입] → api.inject(장비, 종류)
 */
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, resetMock } from '@/api'
import { useMonitorStore } from '@/stores/monitor'
import MonitorView from './MonitorView.vue'
import DataView from './DataView.vue'
import DemoBar from '@/components/DemoBar.vue'

const T0 = Date.UTC(2026, 10, 27, 1, 0, 0)
let t = T0
let pinia: ReturnType<typeof createPinia>
beforeEach(() => {
  t = T0
  resetMock(() => t)
  pinia = createPinia()
  setActivePinia(pinia)
})
async function settle() {
  for (let i = 0; i < 6; i++) await flushPromises()
}

describe('SCR-01 모니터링', () => {
  async function mountMonitor() {
    const mon = useMonitorStore()
    await mon.load()
    const w = mount(MonitorView, { global: { plugins: [pinia] } })
    await settle()
    return { w, mon }
  }

  it('정상: 장비 8행, 상태 글자 "정상"만, 색(alarm·comm·delayed) 0건, 배너 없음, 그래프·TTTM 있음', async () => {
    const { w } = await mountMonitor()
    const rows = w.findAll('[data-testid=equipment-row]')
    expect(rows).toHaveLength(8)
    expect(rows.map((r) => r.find('[data-testid=equipment-state]').text())).toEqual(Array(8).fill('정상'))
    expect(w.findAll('[data-state]')).toHaveLength(0)
    expect(w.findAll('.tag.alarm, .tag.comm, .tag.delayed, .blink')).toHaveLength(0)
    expect(w.find('[data-testid=alarm-banner]').exists()).toBe(false)
    expect(w.find('[data-testid=line-normal]').text()).toContain('8/8')
    expect(w.find('[data-testid=trend-chart]').attributes('data-flagged')).toBe('0')
    expect(w.findAll('[data-testid=trend-flag]')).toHaveLength(0)
    expect(w.find('[data-testid=trend-band]').exists()).toBe(true)
    expect(w.findAll('[data-testid=tttm-row]')).toHaveLength(8)
    expect(w.find('[data-testid=side-panel]').attributes('data-mode')).toBe('normal')
  })

  it('path:LINK on EQP-03 → 그 행만 data-state="comm", 상태 글자 .blink + 네이비 표시, 배너 comm, 경로 LINK-03 comm', async () => {
    const { w, mon } = await mountMonitor()
    await mon.inject('EQP-03', 'path:LINK')
    await settle()
    const commRows = w.findAll('[data-testid=equipment-row][data-state=comm]')
    expect(commRows).toHaveLength(1)
    expect(commRows[0]!.text()).toContain('EQP-03')
    const tag = commRows[0]!.find('[data-testid=equipment-state]')
    expect(tag.classes()).toEqual(expect.arrayContaining(['tag', 'comm', 'blink']))
    expect(tag.attributes('data-state')).toBe('comm')
    expect(w.findAll('[data-testid=equipment-row]:not([data-state])')).toHaveLength(7)
    const banner = w.find('[data-testid=alarm-banner]')
    expect(banner.attributes('data-state')).toBe('comm')
    expect(banner.findAll('.item')).toHaveLength(7)
    expect(w.findAll('[data-testid=path-hop][data-state=comm]').map((h) => h.text())).toEqual([expect.stringContaining('LINK-03')])
    expect(w.find('[data-testid=comm-evidence]').attributes('data-state')).toBe('comm')
  })

  it('A06 on EQP-05 → 배너 7항목(장비·원인 분류·센서·값·기대값·판정 규칙·권장 조치), 알람 센서 그래프에 이탈 점, 영향 웨이퍼·조치 2개', async () => {
    const { w, mon } = await mountMonitor()
    await mon.inject('EQP-05', 'A06')
    await settle()
    // 값 이상은 서서히 — 주입 직후에는 알람 배너 없음(§R)
    expect(w.find('[data-testid=alarm-banner]').exists()).toBe(false)
    t += 15_000 * 10
    await mon.load()
    await settle()
    const b = w.find('[data-testid=alarm-banner]')
    expect(b.classes()).toContain('alarm')
    expect(b.findAll('.item').map((i) => i.find('.lab').text())).toEqual(['장비', '원인 분류', '센서', '값', '기대값', '판정 규칙', '권장 조치'])
    expect(b.find('[data-testid=banner-class]').text()).toContain('OES 창 오염')
    expect((w.find('[data-testid=sensor-select]').element as HTMLSelectElement).value).toBe('9701')
    expect(Number(w.find('[data-testid=trend-chart]').attributes('data-flagged'))).toBeGreaterThanOrEqual(3)
    expect(w.findAll('[data-testid=affected-wafers] .tag').length).toBeGreaterThanOrEqual(3)
    expect(w.findAll('[data-testid=action-option]').map((a) => a.text())).toEqual([expect.stringContaining('장비 정지 · 권장'), expect.stringContaining('자동 재인증')])
    expect(w.findAll('[data-testid=equipment-row] .tag.alarm')).toHaveLength(1)
  })
})

describe('시연 줄', () => {
  it('체크 박스 8개(값 이상 4·경로 4, 글자 있는 label) — 체크 = api.inject(장비, 종류), 해제 = api.clear(장비, 그 종류만), 체크 상태 = 주입 목록', async () => {
    const inj = vi.spyOn(api, 'inject')
    const clr = vi.spyOn(api, 'clear')
    const w = mount(DemoBar, { global: { plugins: [pinia] } })
    const boxes = w.findAll('input[type=checkbox]')
    expect(boxes.map((b) => b.attributes('data-testid'))).toEqual(
      ['A05', 'A06', 'A07', 'A08', 'path:LINK', 'path:PC', 'path:COL', 'path:delay'].map((k) => `demo-kind-${k}`),
    )
    // 키보드로 닿는 기본 체크 박스 + 글자 label(눌러도 바뀜)
    for (const b of boxes) expect(b.element.closest('label')?.textContent?.trim().length).toBeGreaterThan(2)
    expect(w.find('[data-testid=demo-group-value] legend').text()).toBe('값 이상')
    expect(w.find('[data-testid=demo-group-path] legend').text()).toBe('수집 경로')
    const box = (k: string) => w.find(`[data-testid="demo-kind-${k}"]`)
    const checked = (k: string) => (box(k).element as HTMLInputElement).checked

    await w.find('[data-testid=demo-equipment]').setValue('EQP-02')
    await box('path:delay').setValue(true)
    await settle()
    expect(inj).toHaveBeenLastCalledWith('EQP-02', 'path:delay')
    await box('A07').setValue(true)
    await settle()
    expect(inj).toHaveBeenLastCalledWith('EQP-02', 'A07')
    expect([checked('path:delay'), checked('A07'), checked('A08')]).toEqual([true, true, false])
    expect(w.findAll('[data-testid=demo-injected-item]')).toHaveLength(2)

    // 해제 = 그 종류만
    await box('path:delay').setValue(false)
    await settle()
    expect(clr).toHaveBeenLastCalledWith('EQP-02', 'path:delay')
    expect([checked('path:delay'), checked('A07')]).toEqual([false, true])
    expect(w.find('[data-testid=demo-injected]').text()).toContain('EQP-02')

    // 다른 장비를 고르면 그 장비 주입 상태로(EQP-04 = 없음)
    await w.find('[data-testid=demo-equipment]').setValue('EQP-04')
    expect(checked('A07')).toBe(false)
    await box('A06').setValue(true)
    await settle()
    expect(w.findAll('[data-testid=demo-injected-item]').map((x) => x.text())).toEqual([
      expect.stringContaining('EQP-02 A07'), expect.stringContaining('EQP-04 A06'),
    ])

    // [정상으로] = 고른 장비 전부, [전체 정상으로] = 라인 전체
    await w.find('[data-testid=demo-clear]').trigger('click')
    await settle()
    expect(clr).toHaveBeenLastCalledWith('EQP-04')
    expect(checked('A06')).toBe(false)
    await w.find('[data-testid=demo-clear-all]').trigger('click')
    await settle()
    expect(clr).toHaveBeenLastCalledWith(undefined)
    expect(w.find('[data-testid=demo-injected]').text()).toContain('주입 없음')
  })

  it('주입 요청이 실패하면 체크 표시를 서버 상태로 되돌리고 실패 사유를 보인다', async () => {
    vi.spyOn(api, 'inject').mockRejectedValueOnce(new Error('fmc-live 응답 없음'))
    const w = mount(DemoBar, { global: { plugins: [pinia] } })
    const box = w.find('[data-testid="demo-kind-A08"]')
    await box.setValue(true)
    await settle()
    expect((box.element as HTMLInputElement).checked).toBe(false)
    expect(w.find('[data-testid=demo-error]').text()).toContain('fmc-live 응답 없음')
    vi.restoreAllMocks()
  })
})

describe('SCR-05 데이터 확인', () => {
  async function mountData() {
    const w = mount(DataView, { global: { plugins: [pinia] } })
    await settle()
    return w
  }

  it('예시 SQL을 넣고 실행 → 결과 표(열·행), 행 수·ms, 실행한 SQL, 시간 축 그래프', async () => {
    const w = await mountData()
    expect(w.find('[data-testid=sql-editor]').attributes('placeholder')).toContain('SELECT')
    await w.find('[data-testid=sql-example][data-example-id=ex-trend]').trigger('click')
    await w.find('[data-testid=sql-run]').trigger('click')
    await settle()
    const tbl = w.find('[data-testid=sql-result-table]')
    expect(tbl.findAll('th').map((t) => t.text())).toEqual(['wafer_ts', 'wafer_id', 'stat_mean'])
    expect(tbl.findAll('tbody tr')).toHaveLength(50)
    expect(w.find('[data-testid=sql-status]').text()).toMatch(/50행 · \d+ ms/)
    expect(w.find('[data-testid=sql-executed] pre').text()).toContain('FROM silver.wafer_summary')
    expect(w.find('[data-testid=sql-chart]').attributes('data-x-kind')).toBe('time')
    expect(w.findAll('[data-testid=sql-chart-cell]')).toHaveLength(1)
    expect(w.find('[data-testid=sql-rejected]').exists()).toBe(false)
  })

  it('쓰기 SQL → 거절 사유 표시, 결과 표·그래프 없음, 실행 함수(runMockSql 결과) 0행', async () => {
    const run = vi.spyOn(api, 'runSql')
    const w = await mountData()
    await w.find('[data-testid=sql-editor]').setValue('DELETE FROM ops.alert')
    await w.find('[data-testid=sql-run]').trigger('click')
    await settle()
    expect(run).toHaveBeenCalledTimes(1)
    expect(w.find('[data-testid=sql-rejected]').text()).toContain('거절 — SQL 검사기')
    expect(w.find('[data-testid=sql-reject-reason]').text()).toContain('SELECT만 허용')
    expect(w.find('[data-testid=sql-rejected]').text()).toContain('DB 호출 0회')
    expect(w.find('[data-testid=sql-result-table]').exists()).toBe(false)
    expect(w.find('[data-testid=sql-chart]').exists()).toBe(false)
    run.mockRestore()
  })

  it('전처리 ↔ 원본: 원본이면 제외 점·사유 표가 나오고, 전처리면 제외 점 0', async () => {
    const w = await mountData()
    const chart = () => w.find('[data-testid=trace-chart]')
    expect(chart().attributes('data-excluded')).toBe('0')
    await w.find('[data-testid=trace-mode-raw]').trigger('click')
    await settle()
    expect(Number(chart().attributes('data-excluded'))).toBeGreaterThanOrEqual(9)
    expect(w.findAll('[data-testid=trace-excluded]').length).toBe(Number(chart().attributes('data-excluded')))
    expect(w.find('[data-testid=trace-reasons]').text()).toContain('안정화 구간')
    expect(w.find('[data-testid=trace-excluded] title').text()).toContain('제외:')
    await w.find('[data-testid=trace-mode-pre]').trigger('click')
    await settle()
    expect(chart().attributes('data-excluded')).toBe('0')
    expect(w.find('[data-testid=trace-reasons]').exists()).toBe(false)
  })

  it('전처리 설정 적용(S2만·안정화 0초) → 원본 제외 사유가 "Step … 미선택"으로 바뀌고 적용 시간 표시', async () => {
    const w = await mountData()
    await w.find('[data-testid=trace-mode-raw]').trigger('click')
    await settle()
    await w.find('[data-testid=pp-step-S1]').trigger('change')
    await w.find('[data-testid=pp-step-S3]').trigger('change')
    await w.find('[data-testid=pp-settle]').setValue(0)
    await w.find('[data-testid=pp-apply]').trigger('click')
    await settle()
    expect(w.find('[data-testid=pp-msg]').text()).toMatch(/적용 .* ms/)
    expect(w.find('[data-testid=trace-reasons]').text()).toContain('미선택')
    expect(w.find('[data-testid=trace-reasons]').text()).not.toContain('안정화 구간')
    expect((await api.getPreprocess()).steps).toEqual(['S2'])
  })
})

describe('SCR-03 질문 창 회색 예시', () => {
  it('질문·SQL 예시를 번갈아 보이고, ↓ → SQL 예시, Tab → 입력칸에 채움(보내기 활성)', async () => {
    const ChatView = (await import('./ChatView.vue')).default
    const w = mount(ChatView, { global: { plugins: [pinia] } })
    await settle()
    const input = w.find('[data-testid=chat-input]')
    expect(input.attributes('placeholder')).toBe('3번 설비 데이터가 안 와요')
    expect(w.find('[data-testid=chat-send]').attributes('disabled')).toBeDefined()
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(input.attributes('placeholder')).toMatch(/^SELECT /)
    await w.find('[data-testid=chat-input-next]').trigger('click')
    expect(input.attributes('placeholder')).toBe('어제 Step5 알람이 몇 건이에요?')
    await input.trigger('keydown', { key: 'Tab' })
    expect((input.element as HTMLInputElement).value).toBe('어제 Step5 알람이 몇 건이에요?')
    expect(w.find('[data-testid=chat-send]').attributes('disabled')).toBeUndefined()
  })
})
