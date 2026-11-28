/**
 * 실연동 시나리오 검증 — `npm run verify:live` (W1-P3-06 E). 이미 떠 있는 실제 모드 dev 서버(기본 http://localhost:5183,
 * VITE_MOCK=false, /api → api-gateway 18080)와 라이브 스택(app/scripts/dev-up.sh)에 붙는다. 서버를 띄우거나 끄지 않는다.
 *   (a) SCR-01 정상: 8행 정상 · 이탈 점 0 · 띠가 점별 ucl·lcl 로 휨(꼭짓점 y 값이 여러 개)
 *   (b) 시연 줄로 EQP-05 A06 주입 → 행 적색·이탈 점이 보일 때까지 초(브라우저 기준) → [정상으로] → 복귀 시간
 *   (c) EQP-03 path:LINK 주입 → 네이비(지연·끊김) 표시까지 초 → SCR-01·SCR-02 캡처 → 해제·복귀
 *   (d) SCR-05: 예시 SQL 2개 실행 · 쓰기 SQL 거절 · trace 원본/전처리 전환 · 전처리 설정 바꿔 적용(끝에 원래 값으로)
 *   (e) SCR-03: 빈 입력칸에 회색 예시 → Tab 으로 채움
 *   (f) 동시 다발(W1-P3-06 Q): EQP-03 체크 박스 A07 + A08 → EQP-03 값 배너 2개·패널 계통 2개·그림 적색 이름표 → A08만 해제 → 값 배너 1개
 * 시연 줄은 체크 박스(W1-P3-06 Q): 체크 = 주입, 해제 = 그 종류만 해제 — [data-testid="demo-kind-<종류>"].
 * 결과: <OUT>/W1-P3-06_live_*.png · W1-P3-06_live.json. 끝에 주입은 모두 해제하고 전처리 설정은 처음 값으로 되돌린다.
 * 브라우저: Playwright Chromium 이 없으면 설치된 Chrome(channel=chrome) — capture.mjs 와 같음.
 */
import { writeFileSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = process.env.CAPTURE_OUT_DIR ? resolve(process.env.CAPTURE_OUT_DIR) : resolve(here, '../../../../P4_개발/screens')
const BASE = process.env.LIVE_BASE ?? 'http://localhost:5183'
const API = process.env.FMC_API_TARGET ?? 'http://localhost:18080'
const only = (process.env.ONLY ?? 'abcdef').split('')
mkdirSync(outDir, { recursive: true })

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const api = async (path, init) => (await fetch(`${API}${path}`, init)).json()
const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const R = { base: BASE, api: API, started: new Date().toISOString(), steps: {}, console: [], expected_network_errors: [] }
let browser
try {
  browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : { channel: 'chrome' })
} catch {
  browser = await chromium.launch()
}
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.on('console', (m) => {
  if (m.type() !== 'error' && m.type() !== 'warning') return
  const t = m.text()
  // 쓰기 SQL 거절(400)은 의도한 응답 — 브라우저가 네트워크 오류로 찍는 줄은 따로 센다
  if (/status of 400/.test(t) && R.sqlRejectPending) R.expected_network_errors.push(t)
  else R.console.push(`${m.type()}: ${t}`)
})
page.on('pageerror', (e) => R.console.push(`pageerror: ${e.message}`))
// 화면이 부른 API 수·실패(5xx) — 반응형 되풀이 호출이 없는지 본다
R.requests = { total: 0, failed: [] }
page.on('requestfinished', async (rq) => {
  if (!rq.url().includes('/api/')) return
  R.requests.total++
  const st = (await rq.response())?.status() ?? 0
  if (st >= 500) R.requests.failed.push(`${st} ${rq.method()} ${rq.url().replace(BASE, '')}`)
})
const shot = (name, full = false) => page.screenshot({ path: resolve(outDir, `W1-P3-06_live_${name}.png`), fullPage: full, animations: 'disabled' })
const nav = async (id, sel) => {
  await page.click(`[data-testid=nav-${id}]`)
  if (sel) await page.waitForSelector(sel, { timeout: 20_000 })
}
const rows = () => page.$$eval('[data-testid=equipment-row]', (els) => els.map((e) => ({
  id: e.querySelector('strong')?.textContent?.trim(), state: e.getAttribute('data-eq-state'), comm: e.getAttribute('data-state'),
  wafer: e.querySelector('[data-testid=equipment-wafer]')?.textContent?.trim(), title: e.querySelector('[data-testid=equipment-wafer]')?.getAttribute('title'),
  overflow: (() => { const c = e.querySelector('[data-testid=equipment-wafer]'); return c ? c.scrollWidth > c.clientWidth + 1 : null })(),
})))
const chart = () => page.evaluate(() => {
  const svg = document.querySelector('[data-testid=trend-chart]')
  const band = document.querySelector('[data-testid=trend-band]')?.getAttribute('d') ?? ''
  const ys = [...band.matchAll(/[ML](-?[\d.]+),(-?[\d.]+)/g)].map((m) => Number(m[2]).toFixed(0))
  return {
    flagged: Number(svg?.getAttribute('data-flagged') ?? -1),
    red_dom: document.querySelectorAll('[data-testid=trend-flag]').length,
    band_vertices: ys.length, band_distinct_y: new Set(ys).size, band_segments: (band.match(/Z/g) ?? []).length,
    sensor: document.querySelector('[data-testid=sensor-select]')?.selectedOptions[0]?.textContent?.trim() ?? null,
    sensor_options: document.querySelectorAll('[data-testid=sensor-select] option').length,
    focus: document.querySelector('[data-testid=focus-head]')?.textContent?.replace(/\s+/g, ' ').trim(),
  }
})
const kpis = () => page.$$eval('.line .kpi', (els) => els.map((e) => e.textContent.replace(/\s+/g, ' ').trim()))
/** cond 가 참이 될 때까지 0.5초마다(최대 limitMs). 걸린 ms(브라우저 기준) 또는 null */
async function until(cond, limitMs, t0 = Date.now()) {
  while (Date.now() - t0 < limitMs) {
    if (await cond().catch(() => false)) return Date.now() - t0
    await sleep(500)
  }
  return null
}
async function clearAll() {
  await post('/api/demo/clear', {})
}
/** 시연 줄 체크 박스(장비 고르고 → 종류 체크/해제) */
async function demoKind(eq, kind, on) {
  await page.selectOption('[data-testid=demo-equipment]', eq)
  const box = `[data-testid="demo-kind-${kind}"]`
  await page.waitForSelector(`${box}:not([disabled])`, { timeout: 15_000 })
  if (on) await page.check(box)
  else await page.uncheck(box)
}
/** 화면 배너 요약(장비·종류·제목) */
const bannerList = () => page.$$eval('[data-testid=alarm-banner]', (els) => els.map((e) => ({
  eq: e.getAttribute('data-eq'), kind: e.getAttribute('data-fault-kind'), what: e.querySelector('.what')?.textContent?.trim(), items: e.querySelectorAll('.item').length,
})))
const valueBanners = async (eq) => (await bannerList()).filter((b) => b.eq === eq && b.kind === 'value').length

try {
  await clearAll()
  // 앞 단계(지난 실행)의 이상이 남아 있으면 시간이 0초로 잡힌다 — 8대 모두 정상이 될 때까지 기다린 뒤 시작(최대 3분)
  R.precondition_wait_s = (await until(async () => (await api('/api/fmc/equipment')).items.every((e) => e.state === 'normal'), 180_000)) / 1000
  await page.goto(`${BASE}/monitor`)
  await page.waitForSelector('[data-testid=equipment-row]', { timeout: 30_000 })
  await page.waitForSelector('[data-testid=trend-chart]', { timeout: 30_000 })
  await sleep(2500)

  /* (a) 정상 */
  if (only.includes('a')) {
    const perEq = []
    for (const id of ['EQP-01', 'EQP-02', 'EQP-03', 'EQP-04', 'EQP-05', 'EQP-06', 'EQP-07', 'EQP-08']) {
      await page.click(`[data-testid=equipment-row]:has-text("${id}")`)
      await page.waitForFunction((x) => document.querySelector('[data-testid=focus-head]')?.textContent?.includes(x), id)
      await sleep(1800)
      perEq.push({ id, ...(await chart()) })
    }
    await page.click('[data-testid=equipment-row]:has-text("EQP-01")')
    await sleep(2000)
    R.steps.a = { rows: await rows(), kpi: await kpis(), per_equipment_chart: perEq, chart: await chart() }
    await shot('SCR-01_normal')
  }

  /* (b) A06 on EQP-05 */
  if (only.includes('b')) {
    const t0 = Date.now()
    await demoKind('EQP-05', 'A06', true)
    const injectedAt = new Date(t0).toISOString()
    const tApi = until(async () => (await api('/api/fmc/equipment').catch(() => ({})))?.items?.find((e) => e.equipment_id === 'EQP-05')?.state === 'anomaly', 120_000, t0)
    const tRow = await until(async () => (await rows()).find((r) => r.id === 'EQP-05')?.state === 'anomaly', 120_000, t0)
    const tRed = await until(async () => { const c = await chart(); return c.focus?.includes('EQP-05') && c.flagged > 0 }, 120_000, t0)
    await sleep(1500)
    R.steps.b = {
      injected_at: injectedAt, api_anomaly_s: (await tApi) / 1000, row_red_s: tRow && tRow / 1000, red_points_s: tRed && tRed / 1000,
      chart: await chart(), rows: await rows(),
      banner: await page.$$eval('[data-testid=alarm-banner] .item', (els) => els.map((e) => e.textContent.replace(/\s+/g, ' ').trim())),
    }
    await shot('SCR-01_A06_EQP05', true)
    const c0 = Date.now()
    await page.click('[data-testid=demo-clear]')
    const tBack = await until(async () => (await rows()).find((r) => r.id === 'EQP-05')?.state === 'normal', 180_000, c0)
    await sleep(1500)
    R.steps.b.recover_s = tBack && tBack / 1000
    R.steps.b.after_clear = { rows: await rows(), banners: await page.$$eval('[data-testid=alarm-banner]', (e) => e.length), chart: await chart() }
    await shot('SCR-01_A06_recovered')
  }

  /* (c) path:LINK on EQP-03 */
  if (only.includes('c')) {
    const t0 = Date.now()
    await demoKind('EQP-03', 'path:LINK', true)
    const injectedAt = new Date(t0).toISOString()
    const navy = async () => { const r = (await rows()).find((x) => x.id === 'EQP-03'); return r?.state === 'delayed' || r?.state === 'down' }
    const tNavy = await until(navy, 150_000, t0)
    const tDown = await until(async () => (await rows()).find((x) => x.id === 'EQP-03')?.state === 'down', 150_000, t0)
    await sleep(1500)
    R.steps.c = { injected_at: injectedAt, navy_first_s: tNavy && tNavy / 1000, down_s: tDown && tDown / 1000, rows: await rows(),
      comm_regions: await page.$$eval('[data-state="comm"],[data-state="delayed"]', (e) => e.length) }
    await shot('SCR-01_LINK_EQP03', true)
    await nav('pathmap', '[data-testid=pathmap-row]')
    await sleep(1500)
    R.steps.c.pathmap_suspect = await page.$$eval('[data-testid=pathmap-suspect]', (els) => els.map((e) => e.textContent.replace(/\s+/g, ' ').trim()))
    await shot('SCR-02_LINK_EQP03')
    const c0 = Date.now()
    await page.click('[data-testid=demo-clear]')
    await nav('monitor', '[data-testid=equipment-row]')
    const tBack = await until(async () => (await rows()).find((x) => x.id === 'EQP-03')?.state === 'normal', 180_000, c0)
    R.steps.c.recover_s = tBack && tBack / 1000
    R.steps.c.after_clear = await rows()
  }

  /* (d) SCR-05 */
  if (only.includes('d')) {
    await nav('data', '[data-testid=sql-editor]')
    await page.waitForFunction(() => document.querySelectorAll('[data-testid=sql-example]').length > 0, null, { timeout: 15_000 })
    const ed = await page.$eval('[data-testid=sql-editor]', (e) => ({ value: e.value, ghost: e.getAttribute('placeholder')?.slice(0, 60), ghost_id: e.getAttribute('data-ghost-id') }))
    const d = { editor_on_open: ed, slot_schema: await page.$$eval('[data-testid=slot-schema-browser]', (e) => e.length), sql: [] }
    await shot('SCR-05_open')
    const ids = await page.$$eval('[data-testid=sql-example]', (els) => els.map((e) => e.getAttribute('data-example-id')))
    for (const id of ids.slice(0, 2)) {
      await page.click(`[data-testid=sql-example][data-example-id="${id}"]`)
      await page.click('[data-testid=sql-run]')
      await page.waitForSelector('[data-testid=sql-status],[data-testid=sql-rejected],[data-testid=sql-error]', { timeout: 15_000 })
      d.sql.push({ id, status: await page.textContent('[data-testid=sql-status]').catch(() => null), rejected: await page.$('[data-testid=sql-rejected]').then((x) => !!x),
        chart: await page.$('[data-testid=sql-no-chart]').then((x) => !x) })
    }
    await shot('SCR-05_sql', true)
    await page.fill('[data-testid=sql-editor]', 'DELETE FROM ops.alert WHERE alert_id < 0')
    R.sqlRejectPending = true
    await page.click('[data-testid=sql-run]')
    await page.waitForSelector('[data-testid=sql-rejected]', { timeout: 10_000 })
    await sleep(500)
    R.sqlRejectPending = false
    d.write_reject = await page.textContent('[data-testid=sql-rejected]').then((t) => t.replace(/\s+/g, ' ').trim())
    await shot('SCR-05_reject')
    // trace 원본 ↔ 전처리 — 1 Hz 센서(HF_VRMS)로 보아야 Step 안정화 제외 점이 여럿 보인다
    await page.selectOption('[data-testid=trace-sensor]', '1001')
    await sleep(2500)
    await page.click('[data-testid=trace-mode-raw]')
    await page.waitForSelector('[data-testid=trace-reasons]', { timeout: 10_000 }).catch(() => null)
    const tc = () => page.$eval('[data-testid=trace-chart]', (e) => ({ kept: e.getAttribute('data-kept'), excluded: e.getAttribute('data-excluded'), filled: e.getAttribute('data-filled'),
      excl_marks: document.querySelectorAll('[data-testid=trace-excluded]').length, fill_marks: document.querySelectorAll('[data-testid=trace-filled]').length }))
    d.trace_raw = await tc()
    await shot('SCR-05_raw', true)
    await page.click('[data-testid=trace-mode-pre]')
    await sleep(1200)
    d.trace_pre = await tc()
    // 전처리 바꿔 적용 → 원래 값으로
    const before = await api('/api/fmc/preprocess/config')
    await page.fill('[data-testid=pp-settle]', '1')
    const tp = Date.now()
    await page.click('[data-testid=pp-apply]')
    await page.waitForSelector('[data-testid=pp-msg],[data-testid=pp-error]', { timeout: 10_000 })
    d.pp_apply_ms = Date.now() - tp
    d.pp_msg = await page.textContent('[data-testid=pp-msg]').catch(() => null)
    d.pp_error = await page.textContent('[data-testid=pp-error]').catch(() => null)
    d.pp_after = await api('/api/fmc/preprocess/config')
    await page.click('[data-testid=trace-mode-raw]')
    await sleep(1500)
    d.trace_raw_settle1 = await tc()
    await shot('SCR-05_preprocess', true)
    await page.click('[data-testid=trace-mode-pre]')
    await page.fill('[data-testid=pp-settle]', String(before.settle_s))
    await page.click('[data-testid=pp-apply]')
    await sleep(1500)
    d.pp_restored = await api('/api/fmc/preprocess/config')
    R.steps.d = d
  }

  /* (e) SCR-03 회색 예시 Tab */
  if (only.includes('e')) {
    await nav('chat', '[data-testid=chat-input]')
    await page.waitForFunction(() => !!document.querySelector('[data-testid=chat-input]')?.getAttribute('placeholder'), null, { timeout: 15_000 })
    const ghost = await page.getAttribute('[data-testid=chat-input]', 'placeholder')
    await shot('SCR-03_ghost')
    await page.focus('[data-testid=chat-input]')
    await page.keyboard.press('Tab')
    const val = await page.inputValue('[data-testid=chat-input]')
    await page.click('[data-testid=chat-input-next]').catch(() => null)
    R.steps.e = { ghost, value_after_tab: val, filled: val === ghost && !!val }
    await shot('SCR-03_tab')
    await page.fill('[data-testid=chat-input]', '')
  }

  /* (f) 동시 다발: 한 장비 A07 + A08 → 값 배너 2개, A08만 해제 → 1개 */
  if (only.includes('f')) {
    await nav('monitor', '[data-testid=equipment-row]')
    // 앞 단계 이상이 남아 있으면 배너 수가 섞인다 — 8대 정상이 될 때까지(최대 3분)
    await until(async () => (await api('/api/fmc/equipment')).items.every((e) => e.state === 'normal'), 180_000)
    const t0 = Date.now()
    await demoKind('EQP-03', 'A07', true)
    await demoKind('EQP-03', 'A08', true)
    const checked = await page.$$eval('[data-testid^=demo-kind-]', (els) => els.filter((e) => e.checked).map((e) => e.getAttribute('data-testid')))
    const tTwo = await until(async () => (await valueBanners('EQP-03')) === 2, 240_000, t0)
    await page.click('[data-testid=equipment-row]:has-text("EQP-03")')
    await sleep(2500)
    const f = {
      injected_at: new Date(t0).toISOString(), checked_after_inject: checked, two_value_banners_s: tTwo && tTwo / 1000,
      demo_state: await api('/api/demo/state').then((x) => x.injected), banners: await bannerList(),
      table_tags: await page.$$eval('[data-testid=equipment-row]', (els) => els.map((e) => ({ id: e.querySelector('strong')?.textContent?.trim(), tags: [...e.querySelectorAll('[data-testid=equipment-state]')].map((x) => x.textContent.trim()) })).filter((x) => x.id === 'EQP-03')),
      side_groups: await page.$$eval('[data-testid=side-value-anomaly]', (els) => els.map((e) => e.getAttribute('data-group'))),
      diagram_red: await page.$$eval('.dtag.bad', (els) => els.map((e) => e.getAttribute('data-svid'))),
      api_equipment: await api('/api/fmc/equipment').then((x) => x.items.find((e) => e.equipment_id === 'EQP-03')),
      api_judgement_groups: await api('/api/fmc/equipment/EQP-03/judgement').then((x) => (x.anomalies ?? []).map((a) => a.group)),
    }
    await shot('SCR-01_multi_A07_A08_EQP03', true)
    const c0 = Date.now()
    await demoKind('EQP-03', 'A08', false)
    f.checked_after_uncheck = await page.$$eval('[data-testid^=demo-kind-]', (els) => els.filter((e) => e.checked).map((e) => e.getAttribute('data-testid')))
    const tOne = await until(async () => (await valueBanners('EQP-03')) === 1, 300_000, c0)
    await sleep(1500)
    f.one_value_banner_s = tOne && tOne / 1000
    f.after_uncheck = { banners: await bannerList(), side_groups: await page.$$eval('[data-testid=side-value-anomaly]', (els) => els.map((e) => e.getAttribute('data-group'))) }
    await shot('SCR-01_multi_A07_only_EQP03', true)
    f.pass = f.two_value_banners_s !== null && f.one_value_banner_s !== null
    R.steps.f = f
    await clearAll()
  }
} finally {
  await clearAll().catch(() => null)
  R.final_demo_state = await api('/api/demo/state').then((s) => s.injected).catch((e) => String(e))
  R.finished = new Date().toISOString()
  writeFileSync(resolve(outDir, 'W1-P3-06_live.json'), JSON.stringify(R, null, 2) + '\n')
  console.log(JSON.stringify(R, null, 2))
  await browser.close()
}
