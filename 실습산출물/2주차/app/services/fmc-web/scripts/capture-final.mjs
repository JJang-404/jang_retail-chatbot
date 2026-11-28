/**
 * 최종 시연 캡처·실측 — `node scripts/capture-final.mjs` (W1-P3-06 N)
 * 이미 떠 있는 실제 모드 dev 서버(LIVE_BASE, 기본 http://127.0.0.1:5183, VITE_MOCK=false)와 라이브 스택(dev-up.sh, 게이트웨이 :18080)에 붙는다.
 * 한 탭에서 화면 이동(탭 클릭)만 하며 시연 줄로 주입·해제한다 — 주입 → 화면 변화까지 초를 브라우저 안에서 잰다(100 ms 간격 확인).
 *   01_normal              SCR-01 정상(그림 + 추세 한 화면)
 *   02_A06_EQP05           EQP-05 A06 주입 → 행 적색·배너
 *   03_A06_diagram         같은 상태, 그림 OES 이름표 적색 + 추세 이탈 점
 *   (A06 해제 → 행 정상까지 측정만)
 *   04_LINK_EQP03          EQP-03 LINK 끊김 → 행·그림 네이비
 *   05_SCR02_LINK_unknown  수집 경로 지도 — 원인 구간 네이비, 가려진 구간 서버 note '확인 불가(상류 끊김)'
 *   06_after_clear_spool   LINK 해제 → 행 정상 + 재전송(스풀) 1줄 + 추세 빈 구간 채움
 *   07_SCR05_schema_ghost  데이터 확인 — 스키마 브라우저 + 빈 SQL 창 회색 예시, 상단 라인 상태 값 있음
 *   08_SCR05_sql_result    회색 예시 Tab → [실행] → 결과 표
 *   09_SCR03_chat_S1       질문 "3번 설비 데이터가 안 와요" → 실제 에이전트 답
 * 화면마다: 가로 스크롤, 13px 미만·대비 4.5:1 미만 글자(capture-mount.mjs 와 같은 계산), 그림 이름표 겹침. 콘솔 오류는 탭 전체.
 * 끝에 주입 전부 해제(/api/demo/clear) 후 injected [] 확인.
 * 결과: P4_개발/screens/W1-P3-06_final_*.png · W1-P3-06_final.json. 브라우저: 설치된 Chrome(channel=chrome), 1440×900.
 * W1-P3-06 O: CAPTURE_STEPS=02,03,04 처럼 일부 화면만 다시 찍는다(주입·해제·측정은 그대로, 찍지 않는 화면은 건너뜀).
 *   CAPTURE_JSON = 결과 json 이름(기본 W1-P3-06_final.json). A06은 추세 적색 점(trend_red)까지, LINK는 진단 문장
 *   '끊김 의심'·'(KST)'(diag_down·diag_kst)까지 기다려 잰다.
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = process.env.CAPTURE_OUT_DIR ? resolve(process.env.CAPTURE_OUT_DIR) : resolve(here, '../../../../P4_개발/screens')
const LIVE = process.env.LIVE_BASE ?? 'http://127.0.0.1:5183'
const API = process.env.FMC_API_TARGET ?? 'http://127.0.0.1:18080'
const QUESTION = '3번 설비 데이터가 안 와요'
const STEPS = (process.env.CAPTURE_STEPS ?? 'all').split(',').map((x) => x.trim())
const want = (id) => STEPS.includes('all') || STEPS.includes(id)
const JSON_NAME = process.env.CAPTURE_JSON ?? 'W1-P3-06_final.json'
mkdirSync(outDir, { recursive: true })

/** capture-mount.mjs 와 같은 글자 검사. 검사 뒤 애니메이션을 다시 돌린다(한 탭을 계속 쓰므로) */
const checkText = (page) => page.evaluate(() => {
  const anims = document.getAnimations()
  for (const a of anims) { a.pause(); a.currentTime = 750 }
  const parse = (c) => { const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r, g, b, a } }
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b) }
  const over = (t, b) => ({ r: t.r * t.a + b.r * (1 - t.a), g: t.g * t.a + b.g * (1 - t.a), b: t.b * t.a + b.b * (1 - t.a), a: 1 })
  const bgOf = (el) => { const L = []; for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0) { L.push(c); if (c.a >= 1) break } } let base = { r: 255, g: 255, b: 255, a: 1 }; for (const l of L.reverse()) base = over(l, base); return base }
  const opOf = (el) => { let o = 1; for (let e = el; e; e = e.parentElement) o *= Number(getComputedStyle(e).opacity); return o }
  const ratioOf = (fg, bg) => { const L1 = lum(fg), L2 = lum(bg); return (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05) }
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  let n = 0, minSize = Infinity, minC = Infinity
  const small = [], low = []
  for (let t = w.nextNode(); t; t = w.nextNode()) {
    if (!t.textContent.trim()) continue
    const el = t.parentElement
    if (!el || el.closest('title, desc, style, script, option')) continue
    const r = el.getBoundingClientRect()
    if (!r.width || !r.height) continue
    const cs = getComputedStyle(el)
    if (cs.visibility === 'hidden' || cs.display === 'none') continue
    n++
    const size = parseFloat(cs.fontSize)
    minSize = Math.min(minSize, size)
    if (size < 13) small.push({ text: t.textContent.trim().slice(0, 30), size })
    const fg0 = parse(el instanceof SVGElement ? cs.fill : cs.color)
    if (!fg0) continue
    const bg = bgOf(el)
    const ratio = ratioOf(over({ ...fg0, a: opOf(el) * (fg0.a ?? 1) }, bg), bg)
    if (el.closest('button:disabled, input:disabled, select:disabled, textarea:disabled')) continue
    minC = Math.min(minC, ratio)
    if (ratio < 4.5) low.push({ text: t.textContent.trim().slice(0, 30), ratio: +ratio.toFixed(2) })
  }
  for (const el of document.querySelectorAll('input[placeholder], textarea[placeholder]')) {
    if (el.value || !el.placeholder || el.disabled) continue
    const fg = parse(getComputedStyle(el, '::placeholder').color), bg = bgOf(el)
    const ratio = ratioOf(over({ ...fg, a: fg.a ?? 1 }, bg), bg)
    minC = Math.min(minC, ratio)
    if (ratio < 4.5) low.push({ text: `placeholder ${el.dataset.testid}`, ratio: +ratio.toFixed(2) })
  }
  for (const a of anims) a.play()
  return { text_nodes: n, min_font_px: minSize, min_contrast: +minC.toFixed(2), under_13px: small, under_4_5: low }
})

/** 장비 그림·추세 위치와 이름표 겹침(보이는 화면 기준) */
const layout = (page) => page.evaluate(() => {
  const rect = (s) => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); return { top: Math.round(b.top), bottom: Math.round(b.bottom), left: Math.round(b.left), width: Math.round(b.width) } }
  const d = document.querySelector('[data-testid=equipment-diagram]')
  let tags = null
  if (d) {
    const st = d.querySelector('.stage').getBoundingClientRect()
    const T = [...d.querySelectorAll('.stage .dtag')].map((e) => ({ svid: e.dataset.svid, r: e.getBoundingClientRect(), bad: e.classList.contains('bad'), comm: e.dataset.state === 'comm' }))
    let overlaps = 0
    for (let i = 0; i < T.length; i++) for (let j = i + 1; j < T.length; j++) {
      const a = T[i].r, b = T[j].r
      if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) overlaps++
    }
    const outside = T.filter((t) => t.r.left < st.left - 1 || t.r.right > st.right + 1 || t.r.top < st.top - 1 || t.r.bottom > st.bottom + 1).length
    tags = { count: T.length, overlaps, outside, bad: T.filter((t) => t.bad).map((t) => t.svid), comm: T.filter((t) => t.comm).length, eq_state: d.dataset.eqState }
  }
  return {
    doc: { scroll_w: document.documentElement.scrollWidth, client_w: document.documentElement.clientWidth, scroll_h: document.documentElement.scrollHeight, scroll_y: Math.round(window.scrollY) },
    header_line_state: document.querySelector('[data-testid=status-pill]')?.textContent?.trim() ?? null,
    diagram: rect('[data-testid=equipment-diagram] .stage'), trend: rect('[data-testid=trend-chart]'), tags,
    diagram_source: document.querySelector('[data-testid=diagram-source]')?.dataset.source ?? null,
    diagram_source_text: document.querySelector('[data-testid=diagram-source]')?.textContent?.trim() ?? null,
  }
})

const R = { started: new Date().toISOString(), live: LIVE, api: API, question: QUESTION, steps: STEPS, screens: {}, timings: {}, server_timings: {}, console_errors: [], failures: [] }
const getJson = (p) => fetch(`${API}${p}`).then((r) => r.json())
R.demo_state_before = (await getJson('/api/demo/state')).injected
R.snapshot_endpoint_status = await fetch(`${API}/api/fmc/equipment/EQP-01/snapshot`).then((r) => r.status).catch(() => 0)
if (R.demo_state_before.length) throw new Error(`시작 전 주입이 남아 있음: ${JSON.stringify(R.demo_state_before)}`)

const browser = await chromium.launch({ channel: process.env.PW_CHANNEL ?? 'chrome' })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: 'ko-KR', timezoneId: 'Asia/Seoul' })
const page = await ctx.newPage()
page.on('console', (m) => { if (m.type() === 'error') R.console_errors.push(`${m.text()} (${(m.location()?.url ?? '').replace(/^https?:\/\/[^/]+/, '')})`) })
page.on('pageerror', (e) => R.console_errors.push(`pageerror: ${e.message}`))

async function shot(id, extra = {}) {
  await page.mouse.move(0, 0)
  await page.waitForTimeout(300)
  const png = `W1-P3-06_final_${id}.png`
  await page.screenshot({ path: resolve(outDir, png), animations: 'disabled' })
  const lay = await layout(page)
  const text = await checkText(page)
  const fails = []
  if (lay.doc.scroll_w > lay.doc.client_w) fails.push('가로 스크롤')
  if (text.under_13px.length) fails.push(`13px 미만 ${text.under_13px.length}`)
  if (text.under_4_5.length) fails.push(`대비 미달 ${text.under_4_5.length}`)
  if (lay.tags && (lay.tags.overlaps || lay.tags.outside)) fails.push(`이름표 겹침 ${lay.tags.overlaps}·밖 ${lay.tags.outside}`)
  if (fails.length) R.failures.push(`${id}: ${fails.join(', ')}`)
  R.screens[id] = { png, at: new Date().toISOString(), ...lay, text, ...extra }
  console.log(`${id} ${fails.length ? 'FAIL ' + fails.join(', ') : 'PASS'} · 라인 상태 '${lay.header_line_state}' · 문서 ${lay.doc.scroll_w}/${lay.doc.client_w}×${lay.doc.scroll_h} · 최소 ${text.min_font_px}px 대비 ${text.min_contrast}${lay.trend ? ` · 추세 ${lay.trend.top}~${lay.trend.bottom}` : ''}${lay.tags ? ` · 그림 ${lay.tags.eq_state} bad[${lay.tags.bad}] comm ${lay.tags.comm}` : ''}`)
}

/**
 * 브라우저 안 기록기: 조건마다 처음 참이 된 시각(주입 클릭부터 초). 화면 이동(SPA) 중에도 계속 돈다.
 * conds = { 이름: '자바스크립트 식' }
 */
async function startMarks(label, conds) {
  await page.evaluate(([label, conds]) => {
    const w = window
    clearInterval(w.__marksTimer)
    w.__marks = { label, t0: performance.now(), hit: {} }
    const fns = Object.fromEntries(Object.entries(conds).map(([k, src]) => [k, new Function(`try { return !!(${src}) } catch { return false }`)]))
    w.__marksTimer = setInterval(() => {
      for (const [k, f] of Object.entries(fns)) if (!(k in w.__marks.hit) && f()) w.__marks.hit[k] = +((performance.now() - w.__marks.t0) / 1000).toFixed(1)
    }, 100)
  }, [label, conds])
}
const marks = () => page.evaluate(() => window.__marks.hit)
async function waitMarks(keys, timeoutS) {
  const end = Date.now() + timeoutS * 1000
  for (;;) {
    const h = await marks()
    if (keys.every((k) => k in h)) return h
    if (Date.now() > end) return h
    await page.waitForTimeout(250)
  }
}
/** 서버 기록기(게이트웨이 /equipment 0.5초 간격) — 화면이 더하는 시간을 따로 보려고 */
function serverWatch(eqId, wantStates) {
  const t0 = Date.now()
  const hit = {}
  let stop = false
  const loop = (async () => {
    while (!stop) {
      try {
        const b = await getJson('/api/fmc/equipment')
        const items = Array.isArray(b) ? b : b.items ?? []
        const e = items.find((x) => x.equipment_id === eqId)
        const st = e?.state ?? (e?.value_alarm ? 'anomaly' : e?.worst_state)
        for (const s of wantStates) if (!(s in hit) && st === s) hit[s] = +((Date.now() - t0) / 1000).toFixed(1)
      } catch { /* 다음 회차 */ }
      await new Promise((r) => setTimeout(r, 500))
    }
  })()
  return { hit, stop: async () => { stop = true; await loop } }
}
const row = (eq) => `[...document.querySelectorAll('[data-testid=equipment-row]')].find((r) => r.textContent.includes('${eq}'))`
/** 시연 줄(W1-P3-06 Q 체크 박스): 장비 고르고 종류 기억 → injectPending() 이 그 체크 박스를 켠다 */
let pendingKind = null
async function demo(eq, kind) {
  await page.getByTestId('demo-equipment').selectOption(eq)
  if (kind) pendingKind = kind
}
const injectPending = () => page.getByTestId(`demo-kind-${pendingKind}`).check()

try {
  // ── 01 정상 ──
  await page.goto(`${LIVE}/monitor`, { waitUntil: 'domcontentloaded' })
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=equipment-row]').length === 8 && document.querySelector('[data-testid=trend-chart]') && document.querySelector('[data-testid=diagram-source][data-source=snapshot]'), null, { timeout: 40_000 })
  await page.waitForTimeout(800)
  if (want('01')) await shot('01_normal')

  // ── 02·03 A06 EQP-05 ──
  // 추세 이탈 점 기준: 주입 전 EQP-05 OES(9701) 최근 50매 중 이탈 수(지난 시연 흔적) — 이보다 늘면 '새 이탈 점'
  const pts0 = (await getJson('/api/fmc/equipment/EQP-05/trend?svid=9701&wafers=100&mode=pre')).points ?? []
  R.A06_trend_flagged_before = pts0.slice(-50).filter((p) => p.flagged).length
  await demo('EQP-05', 'A06')
  const sA = serverWatch('EQP-05', ['anomaly'])
  await startMarks('A06 EQP-05 주입', {
    row_red: `${row('EQP-05')}?.dataset.eqState === 'anomaly'`,
    banner: `document.querySelector('[data-testid=alarm-banner].alarm')`,
    header_red: `document.querySelector('[data-testid=status-pill].alarm')`,
    diagram_red: `document.querySelector('[data-testid=equipment-diagram][data-eq-state=anomaly] .dtag.bad')`,
    trend_red: `document.querySelector('[data-testid=trend-chart]') && Number(document.querySelector('[data-testid=trend-chart]').dataset.flagged) > ${R.A06_trend_flagged_before} && document.querySelector('[data-testid=sensor-select]').value === '9701'`,
  })
  await injectPending()
  let h = await waitMarks(['row_red', 'banner'], 150)
  await page.evaluate(() => window.scrollTo(0, 0))
  if (want('02')) await shot('02_A06_EQP05', { marks: { ...h } })
  // W1-P3-06 O: 추세 적색 점(서버 trend = 판정 루프와 같은 기준선·알람 웨이퍼)까지 기다린다
  h = await waitMarks(['row_red', 'banner', 'diagram_red', 'trend_red'], 60)
  if (!('trend_red' in h)) R.failures.push('A06: 추세 적색 점 60초 안에 안 나옴')
  await page.evaluate(() => { const el = document.querySelector('.stage-head'); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 8) })
  if (want('03')) await shot('03_A06_diagram', { marks: { ...h }, trend_flagged: await page.evaluate(() => document.querySelector('[data-testid=trend-chart]')?.dataset.flagged ?? null) })
  R.timings.A06_inject = await marks()
  await sA.stop()
  R.server_timings.A06_inject = sA.hit

  // A06 해제 → 정상(측정만)
  await page.evaluate(() => window.scrollTo(0, 0))
  await demo('EQP-05')
  const sA2 = serverWatch('EQP-05', ['normal'])
  await startMarks('A06 EQP-05 해제', { row_normal: `${row('EQP-05')}?.dataset.eqState === 'normal'`, banner_gone: `!document.querySelector('[data-testid=alarm-banner]')`, header_normal: `/대 정상/.test(document.querySelector('[data-testid=status-pill]').textContent)` })
  await page.getByTestId('demo-clear').click()
  R.timings.A06_clear = await waitMarks(['row_normal', 'banner_gone', 'header_normal'], 180)
  await sA2.stop()
  R.server_timings.A06_clear = sA2.hit

  // ── 04·05 LINK EQP-03 ──
  await demo('EQP-03', 'path:LINK')
  const sL = serverWatch('EQP-03', ['delayed', 'down'])
  await startMarks('LINK EQP-03 주입', {
    row_navy_first: `['delayed', 'down'].includes(${row('EQP-03')}?.dataset.eqState)`,
    row_down: `${row('EQP-03')}?.dataset.eqState === 'down'`,
    diagram_down: `document.querySelector('[data-testid=equipment-diagram][data-eq-state=down]')`,
    hop_unknown_scr01: `document.querySelector('[data-testid=path-strip] [data-testid=path-hop][data-state=unknown]')`,
    // W1-P3-06 O: 진단 문장(배너·근거) — 끊김이면 '끊김 의심', 시각은 KST
    diag_kst: `/마지막 수신 \\d\\d:\\d\\d:\\d\\d\\(KST\\)/.test(document.body.innerText)`,
    diag_down: `/LINK-03\\(통신\\) 구간 끊김 의심/.test(document.body.innerText)`,
  })
  await injectPending()
  h = await waitMarks(['row_navy_first', 'row_down', 'diagram_down', 'diag_down', 'diag_kst'], 150)
  await page.evaluate(() => window.scrollTo(0, 0))
  const diagText = await page.evaluate(() => [...document.querySelectorAll('.reason, [data-testid=alarm-banner]')].map((e) => e.textContent.trim().replace(/\s+/g, ' ')).filter((x) => /마지막 수신/.test(x)))
  if (/UTC/.test(diagText.join(' '))) R.failures.push('LINK: 진단 문장에 UTC')
  if (want('04')) await shot('04_LINK_EQP03', { marks: { ...h }, diagnosis_text: diagText })
  await waitMarks(['hop_unknown_scr01'], 30)
  if (want('05')) {
  await page.getByTestId('nav-pathmap').click()
  await page.waitForFunction(() => [...document.querySelectorAll('[data-testid=pathmap-row]')].find((r) => r.textContent.includes('EQP-03'))?.querySelector('[data-testid=pathmap-hop][data-state=unknown]'), null, { timeout: 30_000 })
  const eq3 = page.locator('[data-testid=pathmap-row]', { hasText: 'EQP-03' })
  await eq3.locator('[data-testid=pathmap-hop][data-state=unknown]').first().click()
  const server_note = (await getJson('/api/fmc/equipment/EQP-03/path')).hops.filter((x) => x.state === 'unknown').map((x) => `${x.hop_id}: ${x.note}`)
  await shot('05_SCR02_LINK_unknown', {
    eqp03_hops: await eq3.locator('[data-testid=pathmap-hop]').evaluateAll((els) => els.map((e) => [e.dataset.state ?? 'ok', e.textContent.trim().replace(/\s+/g, ' ')])),
    judge: await page.getByTestId('pathmap-judge').innerText(),
    server_note,
  })
  await page.getByTestId('nav-monitor').click()
  }
  R.timings.LINK_inject = await marks()
  await sL.stop()
  R.server_timings.LINK_inject = sL.hit

  // ── 06 LINK 해제 → 재전송 ──
  await page.waitForFunction(() => document.querySelector('[data-testid=trend-chart]'), null, { timeout: 20_000 })
  // 재전송 줄은 주입 중 숨김 → 해제 뒤 지난 기록이 다시 보일 수 있다. 줄의 시각(hh:mm:ss)이 해제 클릭 시각 이후인 것만 '새 재전송'으로 센다
  //   (초 단위 글자 비교라 2초 여유 — 2611272347 실행에서 여유 없이 비교해 재전송 줄을 놓침)
  const clearKst = new Date(Date.now() - 2000).toLocaleTimeString('en-GB', { hour12: false, timeZone: 'Asia/Seoul' })
  await demo('EQP-03')
  const sL2 = serverWatch('EQP-03', ['normal'])
  await startMarks('LINK EQP-03 해제', {
    row_normal: `${row('EQP-03')}?.dataset.eqState === 'normal'`,
    flush_shown: `(() => { const t = document.querySelector('[data-testid=demo-flush]')?.textContent ?? ''; const m = /EQP-03 .*· (\\d\\d:\\d\\d:\\d\\d) ·/.exec(t); return !!m && m[1] >= ${JSON.stringify(clearKst)} })()`,
    diagram_normal: `document.querySelector('[data-testid=equipment-diagram][data-eq-state=normal]')`,
    header_normal: `/대 정상/.test(document.querySelector('[data-testid=status-pill]').textContent)`,
  })
  await page.getByTestId('demo-clear').click()
  h = await waitMarks(['row_normal', 'flush_shown', 'diagram_normal', 'header_normal'], 150)
  await page.locator('[data-testid=equipment-row]', { hasText: 'EQP-03' }).click() // EQP-03 고정(그래프·그림)
  await page.waitForTimeout(1500)
  await page.evaluate(() => window.scrollTo(0, 0))
  if (want('06')) await shot('06_after_clear_spool', { marks: { ...h }, flush: await page.evaluate(() => document.querySelector('[data-testid=demo-flush]')?.textContent ?? null), demo_last_flush: (await getJson('/api/demo/state')).last_flush })
  R.timings.LINK_clear = await marks()
  await sL2.stop()
  R.server_timings.LINK_clear = sL2.hit

  // ── 07·08 SCR-05 ──
  if (want('07') || want('08') || want('09')) {
  await page.getByTestId('nav-data').click()
  await page.getByTestId('sb-grid').waitFor({ timeout: 30_000 })
  await page.waitForFunction(() => !/읽는 중/.test(document.querySelector('[data-testid=schema-browser]')?.textContent ?? ''), null, { timeout: 15_000 }).catch(() => undefined)
  const ed = page.getByTestId('sql-editor')
  await shot('07_SCR05_schema_ghost', { editor_value: await ed.inputValue(), ghost: (await ed.getAttribute('placeholder'))?.slice(0, 80) })
  await ed.focus()
  await page.keyboard.press('Tab')
  const sqlText = await ed.inputValue()
  const t = Date.now()
  await page.getByTestId('sql-run').click()
  await page.waitForSelector('[data-testid=sql-result-table], [data-testid=sql-rejected], [data-testid=sql-error]', { timeout: 15_000 })
  const runMs = Date.now() - t
  await page.getByTestId('sql-panel').evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 8))
  await shot('08_SCR05_sql_result', { sql: sqlText.slice(0, 200), run_ms_browser: runMs, status: (await page.getByTestId('sql-status').count()) ? await page.getByTestId('sql-status').innerText() : null })

  // ── 09 SCR-03 질문 S1 ──
  await page.getByTestId('nav-chat').click()
  await page.getByTestId('chat-input').fill(QUESTION)
  const tq = Date.now()
  await page.getByTestId('chat-send').click()
  await page.waitForFunction(() => /첫 글자/.test([...document.querySelectorAll('[data-testid=msg-assistant]')].at(-1)?.textContent ?? '') || document.querySelector('[data-testid=chat-error]'), null, { timeout: 300_000 })
  const chatMs = Date.now() - tq
  await page.waitForTimeout(500)
  await shot('09_SCR03_chat_S1', {
    chat_ms_browser: chatMs,
    answer: (await page.locator('[data-testid=msg-assistant]').last().innerText()).slice(0, 1200),
    error: (await page.getByTestId('chat-error').count()) ? await page.getByTestId('chat-error').innerText() : null,
  })
  }
} catch (e) {
  R.failures.push(`실행 중단: ${String(e).split('\n')[0]}`)
  console.log(`ERROR ${String(e).split('\n')[0]}`)
  await page.screenshot({ path: resolve(outDir, 'W1-P3-06_final_error.png') }).catch(() => undefined)
} finally {
  // 주입 전부 해제(끝 상태 = 주입 0)
  await fetch(`${API}/api/demo/clear`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(() => undefined)
  R.demo_state_after = (await getJson('/api/demo/state')).injected
  await browser.close()
}
if (R.console_errors.length) R.failures.push(`콘솔 오류 ${R.console_errors.length}`)
R.finished = new Date().toISOString()
writeFileSync(resolve(outDir, JSON_NAME), JSON.stringify(R, null, 2) + '\n')
console.log('timings(화면, 초)', JSON.stringify(R.timings))
console.log('server(게이트웨이 /equipment, 초)', JSON.stringify(R.server_timings))
console.log(`실패 ${R.failures.length}건 ${R.failures.join(' | ')} · 콘솔 오류 ${R.console_errors.length} · 끝 주입 ${JSON.stringify(R.demo_state_after)}`)
process.exit(R.failures.length ? 1 : 0)
