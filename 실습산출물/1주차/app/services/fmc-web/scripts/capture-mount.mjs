/**
 * 화면 장착 캡처·실측 — `node scripts/capture-mount.mjs` (W1-P3-06 L: 장비 그림·스키마 브라우저 장착)
 * 이미 떠 있는 dev 서버 2개에 붙는다(띄우거나 끄지 않음):
 *   실제 모드 LIVE_BASE(기본 http://127.0.0.1:5183, VITE_MOCK=false, 라이브 스택 dev-up.sh) — 주입하지 않는다(시나리오 시연은 주 세션 몫)
 *     live_SCR-01_diagram       /monitor  정상 + 장비 그림(스냅샷 또는 대체 값)
 *     live_SCR-05_schema        /data     스키마 브라우저 + 빈 SQL 창 회색 예시
 *     live_SCR-05_browser_sql   /data     스키마 브라우저 [SQL 창에 넣기] → [실행] → 결과 표
 *   목업 모드 MOCK_BASE(기본 http://127.0.0.1:5184, VITE_MOCK=true) — 시연 줄로 주입(브라우저 안 시뮬레이터)
 *     mock_SCR-01_A06           EQP-05 A06 → 그림 OES 이름표 적색
 *     mock_SCR-01_LINK          EQP-03 LINK 끊김 → 그림 네이비 덮개·이름표 미수신
 *     mock_SCR-02_unknown       같은 끊김 → 수집 경로 지도 원인 구간 네이비 + 뒤 구간 '확인 불가(상류 끊김)'
 * 측정(화면마다): 가로 스크롤, 글자 13px 미만·대비 4.5:1 미만(capture.mjs checkText 와 같은 계산), 콘솔 오류, 그림 크기·이름표 겹침.
 * 콘솔 줄 중 스냅샷 엔드포인트 404(아직 없음 — 60초마다 한 번 다시 묻는 줄)는 expected_network_errors 로 따로 센다.
 * 결과: P4_개발/screens/W1-P3-06_L_*.png · W1-P3-06_L_mount.json. 브라우저: 설치된 Chrome(channel=chrome), 1440×900.
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = process.env.CAPTURE_OUT_DIR ? resolve(process.env.CAPTURE_OUT_DIR) : resolve(here, '../../../../P4_개발/screens')
const LIVE = process.env.LIVE_BASE ?? 'http://127.0.0.1:5183'
const MOCK = process.env.MOCK_BASE ?? 'http://127.0.0.1:5184'
const API = process.env.FMC_API_TARGET ?? 'http://127.0.0.1:18080'
const ONLY = process.env.ONLY ? process.env.ONLY.split(',') : null
mkdirSync(outDir, { recursive: true })

/** capture.mjs checkText 와 같은 계산(보이는 글자 노드: 크기·대비, 빈 입력칸 placeholder 대비) */
const checkText = (page) => page.evaluate(() => {
  for (const a of document.getAnimations()) { a.pause(); a.currentTime = 750 }
  const parse = (c) => { const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r, g, b, a } }
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b) }
  const over = (t, b) => ({ r: t.r * t.a + b.r * (1 - t.a), g: t.g * t.a + b.g * (1 - t.a), b: t.b * t.a + b.b * (1 - t.a), a: 1 })
  const bgOf = (el) => { const L = []; for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0) { L.push(c); if (c.a >= 1) break } } let base = { r: 255, g: 255, b: 255, a: 1 }; for (const l of L.reverse()) base = over(l, base); return base }
  const opOf = (el) => { let o = 1; for (let e = el; e; e = e.parentElement) o *= Number(getComputedStyle(e).opacity); return o }
  const ratioOf = (fg, bg) => { const L1 = lum(fg), L2 = lum(bg); return (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05) }
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  let n = 0, minSize = Infinity, minC = Infinity, disabledLow = 0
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
    const isSvg = el instanceof SVGElement
    const fg0 = parse(isSvg ? cs.fill : cs.color)
    if (!fg0) continue
    const bg = bgOf(el)
    const ratio = ratioOf(over({ ...fg0, a: opOf(el) * (fg0.a ?? 1) }, bg), bg)
    if (el.closest('button:disabled, input:disabled, select:disabled, textarea:disabled')) { if (ratio < 4.5) disabledLow++; continue }
    minC = Math.min(minC, ratio)
    if (ratio < 4.5) low.push({ text: t.textContent.trim().slice(0, 30), ratio: +ratio.toFixed(2) })
  }
  const ghosts = []
  for (const el of document.querySelectorAll('input[placeholder], textarea[placeholder]')) {
    if (el.value || !el.placeholder || el.disabled) continue
    const fg = parse(getComputedStyle(el, '::placeholder').color), bg = bgOf(el)
    const ratio = ratioOf(over({ ...fg, a: fg.a ?? 1 }, bg), bg)
    ghosts.push({ testid: el.dataset.testid ?? null, ratio: +ratio.toFixed(2), text: el.placeholder.slice(0, 40) })
    minC = Math.min(minC, ratio)
    if (ratio < 4.5) low.push({ text: `placeholder ${el.dataset.testid}`, ratio: +ratio.toFixed(2) })
  }
  return { text_nodes: n, min_font_px: minSize, min_contrast: +minC.toFixed(2), under_13px: small, under_4_5: low, placeholders: ghosts, disabled_under_4_5_exempt: disabledLow }
})

/** 장비 그림 크기·이름표 겹침·영역 밖 */
const diagramCheck = (page) => page.evaluate(() => {
  const d = document.querySelector('[data-testid=equipment-diagram]')
  if (!d) return null
  const st = d.querySelector('.stage').getBoundingClientRect()
  const tags = [...d.querySelectorAll('.stage .dtag')].map((e) => ({ svid: e.dataset.svid, r: e.getBoundingClientRect(), bad: e.classList.contains('bad'), comm: e.dataset.state === 'comm', sel: e.getAttribute('aria-pressed') === 'true' }))
  let overlaps = 0
  for (let i = 0; i < tags.length; i++) for (let j = i + 1; j < tags.length; j++) {
    const a = tags[i].r, b = tags[j].r
    if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) overlaps++
  }
  const outside = tags.filter((t) => t.r.left < st.left - 1 || t.r.right > st.right + 1 || t.r.top < st.top - 1 || t.r.bottom > st.bottom + 1).length
  return {
    size: [Math.round(st.width), Math.round(st.height)], tags: tags.length, overlaps, outside,
    bad: tags.filter((t) => t.bad).map((t) => t.svid), comm: tags.filter((t) => t.comm).length, selected: tags.filter((t) => t.sel).map((t) => t.svid),
    eq_state: d.dataset.eqState, step: d.dataset.step, source: document.querySelector('[data-testid=diagram-source]')?.dataset.source ?? null,
    source_text: document.querySelector('[data-testid=diagram-source]')?.textContent?.trim() ?? null,
  }
})

const R = { started: new Date().toISOString(), live: LIVE, mock: MOCK, screens: {}, expected_network_errors: [], failures: [] }
const browser = await chromium.launch({ channel: process.env.PW_CHANNEL ?? 'chrome' })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: 'ko-KR', timezoneId: 'Asia/Seoul' })

async function screen(id, base, path, prepare) {
  if (ONLY && !ONLY.includes(id)) return
  const page = await ctx.newPage()
  const errors = []
  page.on('console', (m) => {
    if (m.type() !== 'error') return
    const t = m.text()
    if (/status of 404/.test(t) && /snapshot/.test(m.location()?.url ?? '')) R.expected_network_errors.push(`${id}: ${t} (${m.location().url.replace(/^https?:\/\/[^/]+/, '')})`)
    else errors.push(t)
  })
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
  const t0 = Date.now()
  try {
    await page.goto(base + path, { waitUntil: 'domcontentloaded' })
    const extra = (await prepare(page)) ?? {}
    await page.mouse.move(0, 0)
    await page.waitForTimeout(400)
    const png = resolve(outDir, `W1-P3-06_L_${id}.png`)
    await page.screenshot({ path: png, animations: 'disabled' })
    const doc = await page.evaluate(() => ({ scroll_w: document.documentElement.scrollWidth, client_w: document.documentElement.clientWidth, scroll_h: document.documentElement.scrollHeight }))
    if (doc.scroll_h > 900) await page.screenshot({ path: resolve(outDir, `W1-P3-06_L_${id}-full.png`), fullPage: true, animations: 'disabled' })
    const text = await checkText(page)
    const diagram = await diagramCheck(page)
    const r = { path: base + path, png: `W1-P3-06_L_${id}.png`, ms: Date.now() - t0, doc, horizontal_scroll: doc.scroll_w > doc.client_w, text, diagram, console_errors: errors, ...extra }
    R.screens[id] = r
    const fails = []
    if (r.horizontal_scroll) fails.push('가로 스크롤')
    if (text.under_13px.length) fails.push(`13px 미만 ${text.under_13px.length}`)
    if (text.under_4_5.length) fails.push(`대비 미달 ${text.under_4_5.length}`)
    if (errors.length) fails.push(`콘솔 오류 ${errors.length}`)
    if (diagram && (diagram.overlaps || diagram.outside)) fails.push(`이름표 겹침 ${diagram.overlaps}·밖 ${diagram.outside}`)
    if (fails.length) R.failures.push(`${id}: ${fails.join(', ')}`)
    console.log(`${id} ${fails.length ? 'FAIL ' + fails.join(', ') : 'PASS'} · 문서 ${doc.scroll_w}/${doc.client_w}×${doc.scroll_h} · 글자 ${text.text_nodes} 최소 ${text.min_font_px}px 대비 ${text.min_contrast}:1${diagram ? ` · 그림 ${diagram.size.join('×')} ${diagram.eq_state}/${diagram.step} bad[${diagram.bad}] comm ${diagram.comm} src ${diagram.source}` : ''}`)
  } catch (e) {
    R.failures.push(`${id}: ${String(e).split('\n')[0]}`)
    console.log(`${id} ERROR ${String(e).split('\n')[0]}`)
    await page.screenshot({ path: resolve(outDir, `W1-P3-06_L_${id}_error.png`) }).catch(() => undefined)
  } finally {
    await page.close()
  }
}
const injectBar = async (page, eq, kind) => {
  await page.getByTestId('demo-equipment').selectOption(eq)
  // 시연 줄 체크 박스(W1-P3-06 Q): 체크 = 주입
  await page.getByTestId(`demo-kind-${kind}`).check()
}
const waitDiagram = (page, extra = 'true') => page.waitForFunction(`document.querySelectorAll('[data-testid=equipment-row]').length === 8 && document.querySelector('[data-testid=trend-chart]') && document.querySelector('[data-testid=equipment-diagram]') && (${extra})`, null, { timeout: 40_000 })

// ── 실제 모드(주입 없음) ──
R.demo_state_before = await fetch(`${API}/api/demo/state`).then((r) => r.json()).catch((e) => String(e))
R.snapshot_endpoint_status = await fetch(`${API}/api/fmc/equipment/EQP-01/snapshot`).then((r) => r.status).catch(() => 0)

await screen('live_SCR-01_diagram', LIVE, '/monitor', async (page) => {
  await waitDiagram(page)
  return { focus: await page.getByTestId('focus-head').innerText() }
})
await screen('live_SCR-05_schema', LIVE, '/data', async (page) => {
  await page.getByTestId('sb-grid').waitFor({ timeout: 30_000 })
  await page.waitForFunction(() => !/읽는 중/.test(document.querySelector('[data-testid=schema-browser]')?.textContent ?? ''), null, { timeout: 15_000 }).catch(() => undefined)
  const ed = page.getByTestId('sql-editor')
  return { editor_value: await ed.inputValue(), ghost: await ed.getAttribute('placeholder'), howto: await page.getByTestId('data-howto').innerText() }
})
await screen('live_SCR-05_browser_sql', LIVE, '/data', async (page) => {
  await page.getByTestId('sb-grid').waitFor({ timeout: 30_000 })
  const shown = await page.getByTestId('sb-sql').innerText()
  await page.getByTestId('sb-insert-sql').click()
  const inEditor = await page.getByTestId('sql-editor').inputValue()
  const t = Date.now()
  await page.getByTestId('sql-run').click()
  await page.waitForSelector('[data-testid=sql-result-table], [data-testid=sql-rejected], [data-testid=sql-error]', { timeout: 15_000 })
  const runMs = Date.now() - t
  // 없는 요소의 innerText 는 기본 30초를 기다리므로 개수부터 본다
  const textOf = async (id) => ((await page.getByTestId(id).count()) ? page.getByTestId(id).innerText() : null)
  const status = await textOf('sql-status')
  const rejected = await textOf('sql-rejected')
  // 결과가 보이게 SQL 창 위치로
  await page.getByTestId('sql-panel').evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 120))
  return { insert_equals_shown: inEditor === shown, sql: inEditor, run_ms_browser: runMs, status, rejected }
})
R.demo_state_after = await fetch(`${API}/api/demo/state`).then((r) => r.json()).catch((e) => String(e))

// ── 목업 모드(시연 줄 주입) ──
await screen('mock_SCR-01_A06', MOCK, '/monitor', async (page) => {
  await waitDiagram(page)
  await injectBar(page, 'EQP-05', 'A06')
  await waitDiagram(page, "document.querySelector('[data-testid=equipment-diagram][data-eq-state=anomaly] .dtag.bad')")
})
await screen('mock_SCR-01_LINK', MOCK, '/monitor', async (page) => {
  await waitDiagram(page)
  await injectBar(page, 'EQP-03', 'path:LINK')
  await waitDiagram(page, "document.querySelector('[data-testid=equipment-diagram][data-eq-state=down]')")
})
await screen('mock_SCR-02_unknown', MOCK, '/path-map', async (page) => {
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=pathmap-row]').length === 8, null, { timeout: 20_000 })
  await injectBar(page, 'EQP-03', 'path:LINK')
  await page.waitForFunction(() => document.querySelector('[data-testid=pathmap-hop][data-state=unknown]'), null, { timeout: 20_000 })
  await page.locator('[data-testid=pathmap-row]', { hasText: 'EQP-03' }).locator('[data-testid=pathmap-hop][data-state=unknown]').first().click()
  return {
    eqp03_hops: await page.locator('[data-testid=pathmap-row]', { hasText: 'EQP-03' }).locator('[data-testid=pathmap-hop]').evaluateAll((els) => els.map((e) => [e.dataset.state ?? 'ok', e.textContent.trim(), e.classList.contains('blink')])),
    judge: await page.getByTestId('pathmap-judge').innerText(),
  }
})

await browser.close()
R.finished = new Date().toISOString()
writeFileSync(resolve(outDir, 'W1-P3-06_L_mount.json'), JSON.stringify(R, null, 2) + '\n')
console.log(`실패 ${R.failures.length}건 · 스냅샷 엔드포인트 ${R.snapshot_endpoint_status} · 예상된 404 줄 ${R.expected_network_errors.length}`)
process.exit(R.failures.length ? 1 : 0)
