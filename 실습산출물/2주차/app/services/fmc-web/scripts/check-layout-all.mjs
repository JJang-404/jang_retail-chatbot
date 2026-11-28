/**
 * 전 화면 칸 크기 조절·배치 검사 — `node scripts/check-layout-all.mjs [--base http://127.0.0.1:5186]` (W1-P3-06 S)
 *
 * 사용자 지시 "박스마다 크기 조절할 수 있는 자율성": 모든 구역 경계에 분할선(Splitter, role=separator).
 * 목업 서버(VITE_MOCK=true, 빈 포트 5186~)를 직접 띄우고 끝나면 끈다(--base를 주면 그 서버를 쓴다).
 * 화면 6개(SCR-06 로그 내역 포함) × 창 폭 380·453(사용자 칸 실측)·621·900·1440 — 사용자는 Claude 앱 옆 칸을 수시로 넓혔다 좁힌다. 시연 줄로 동시 다발 이상(장비 3대 · 값 이상 + 경로 끊김·지연)을 넣은 상태에서 잰다.
 *
 * 기본 크기에서(하나라도 있으면 exit 1)
 *   겹침: 보이는 글자 요소·패널 둘의 상자가 겹치는데 한쪽이 다른 쪽을 품지 않음
 *   잘림: 글자가 자기 상자를 넘침 또는 overflow:hidden 조상에 잘림(칸 안 스크롤 상자는 제외 — 의도한 스크롤)
 *   한 글자씩 꺾임: 3글자 폭보다 좁은 칸에서 3줄 이상, 또는 2줄 이상인데 줄당 평균 3.5글자 미만
 *   페이지 가로 넘침: documentElement.scrollWidth > innerWidth
 * 분할선마다
 *   (0) 잠기지 않음: 어느 창 폭에서도 최소 < 최대이고, 마우스로 끌면 값이 실제로 바뀐다(453px에서 열 분할선이 잠겼던 일 재발 방지)
 *   (a) 끝까지(Home·End, 그리고 마우스로 창 끝까지) 끌어도 겹침 0 · 페이지 가로 넘침 0
 *   (b) 최소에서 멈춤: Home = aria-valuemin, 거기서 더 끌어도 그대로 · 마우스 끌기는 범위 안에서 움직인 쪽으로 바뀜
 *   (c) 새로고침 뒤 크기 유지(localStorage)
 *   (d) 두 번 누름 = 기본값, [기본 크기로] = 화면의 모든 분할선 기본값
 *   (e) 청록(teal) 계산 색 0건(색상 165°~200° · 채도 > 0.3)
 * 캡처: ../../../P4_개발/screens/W1-P3-06_S_{화면}_{폭}.png (다섯 화면 453·621, /monitor·/path-map 1440) — 기본 크기·이상 주입 상태
 */
import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')
const outDir = resolve(here, '../../../../P4_개발/screens')
const args = process.argv.slice(2)
const argBase = args.includes('--base') ? args[args.indexOf('--base') + 1] : null

const ROUTES = [
  { path: '/monitor', nav: 'nav-monitor', name: 'monitor' },
  { path: '/path-map', nav: 'nav-pathmap', name: 'path-map' },
  { path: '/data', nav: 'nav-data', name: 'data' },
  { path: '/chat', nav: 'nav-chat', name: 'chat' },
  { path: '/history', nav: 'nav-history', name: 'history' },
  { path: '/logs', nav: 'nav-logs', name: 'logs' },
]
const WIDTHS = [380, 453, 621, 900, 1440]
const heightOf = (w) => (w <= 453 ? 718 : w === 621 ? 718 : w < 1440 ? 800 : 900)
const SHOTS = new Set(['monitor@1440', 'path-map@1440', ...ROUTES.map((r) => `${r.name}@453`), ...ROUTES.map((r) => `${r.name}@621`)])
/** 동시 다발 주입: 장비 3대 × (값 이상 + 경로) */
const FAULTS = [
  ['EQP-03', ['A05', 'path:LINK']],
  ['EQP-05', ['A07', 'path:PC']],
  ['EQP-07', ['A08', 'path:delay']],
]

function freePort(start) {
  return new Promise((ok) => {
    const s = createServer()
    s.once('error', () => ok(freePort(start + 1)))
    s.listen(start, '127.0.0.1', () => s.close(() => ok(start)))
  })
}

async function startServer() {
  const port = await freePort(5186)
  const child = spawn(resolve(root, 'node_modules/.bin/vite'), ['--strictPort', '--host', '127.0.0.1', '--port', String(port)], {
    cwd: root,
    env: { ...process.env, VITE_MOCK: 'true' },
    stdio: ['ignore', 'pipe', 'pipe'],
    detached: true,
  })
  const base = `http://127.0.0.1:${port}`
  for (let i = 0; i < 100; i++) {
    try {
      const r = await fetch(base + '/')
      if (r.ok) return { base, stop: () => { try { process.kill(-child.pid, 'SIGTERM') } catch { /* 이미 끝남 */ } } }
    } catch { /* 아직 */ }
    await new Promise((r) => setTimeout(r, 200))
  }
  try { process.kill(-child.pid, 'SIGTERM') } catch { /* */ }
  throw new Error(`목업 서버(${base})가 20초 안에 뜨지 않음`)
}

/** 브라우저 안에서 재는 함수 — 결과 = { overlap, clipped, perChar, docOverflow, teal } */
function measure() {
  const vis = (el) => {
    // 닫힌 <details> 안(content-visibility)·display none 조상까지 본다
    if (el.checkVisibility && !el.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true })) return false
    const cs = getComputedStyle(el)
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse') return false
    if (Number(cs.opacity) === 0 && !el.closest('.blink')) return false
    const r = el.getBoundingClientRect()
    return r.width > 0.5 && r.height > 0.5
  }
  const label = (el) => {
    const id = el.dataset?.testid ? `[${el.dataset.testid}]` : ''
    const cls = typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : ''
    const t = (el.innerText ?? el.textContent ?? '').trim().replace(/\s+/g, ' ').slice(0, 24)
    return `${el.tagName.toLowerCase()}${id}${cls}${t ? ` "${t}"` : ''}`
  }
  /** 조상 overflow로 잘린 뒤 실제로 보이는 사각형 + 어떤 종류 조상에 잘렸는지 */
  const visibleRect = (el) => {
    const r = el.getBoundingClientRect()
    let x1 = r.left, y1 = r.top, x2 = r.right, y2 = r.bottom
    let hardClip = false
    for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const cs = getComputedStyle(a)
      const ox = cs.overflowX, oy = cs.overflowY
      if (ox === 'visible' && oy === 'visible') continue
      const ar = a.getBoundingClientRect()
      const scroll = /auto|scroll/
      const nx1 = ox === 'visible' ? x1 : Math.max(x1, ar.left)
      const nx2 = ox === 'visible' ? x2 : Math.min(x2, ar.right)
      const ny1 = oy === 'visible' ? y1 : Math.max(y1, ar.top)
      const ny2 = oy === 'visible' ? y2 : Math.min(y2, ar.bottom)
      const cut = nx1 - x1 > 1 || x2 - nx2 > 1 || ny1 - y1 > 1 || y2 - ny2 > 1
      if (cut && !(scroll.test(ox) || scroll.test(oy))) hardClip = true
      x1 = nx1; x2 = nx2; y1 = ny1; y2 = ny2
      if (cs.position === 'fixed') break
    }
    return { x1, y1, x2, y2, hardClip, empty: x2 - x1 < 1 || y2 - y1 < 1 }
  }
  const ownText = (el) => [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent.trim()).map((n) => n.textContent).join('').trim()
  const inSvg = (el) => !!el.parentElement?.closest('svg')
  const all = [...document.querySelectorAll('body *')].filter((el) => !inSvg(el) && !['SCRIPT', 'STYLE', 'TITLE', 'DESC', 'DEFS', 'OPTION', 'BR'].includes(el.tagName.toUpperCase()))
  const shown = all.filter(vis)
  const FORM = new Set(['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'IMG'])
  const PANEL = '.panel, .banner, aside, header, nav, section, fieldset, table, svg:not(.eqd-svg):not(.leaders), .demo, .bar, .legend, .line'
  const textEls = shown.filter((el) => ownText(el) || FORM.has(el.tagName) || el.matches(PANEL))

  // (a) 겹침
  // 줄을 넘긴 인라인 요소는 줄 조각(getClientRects)마다 따로 — 두 줄을 감싼 큰 사각형으로 재면 옆 글자와 겹친 것처럼 보임
  const boxes = []
  for (const el of textEls) {
    const v = visibleRect(el)
    if (v.empty) continue
    const inline = getComputedStyle(el).display === 'inline'
    const frags = inline ? [...el.getClientRects()] : [el.getBoundingClientRect()]
    for (const f of frags) {
      const x1 = Math.max(f.left, v.x1), x2 = Math.min(f.right, v.x2), y1 = Math.max(f.top, v.y1), y2 = Math.min(f.bottom, v.y2)
      if (x2 - x1 >= 1 && y2 - y1 >= 1) boxes.push({ el, x1, y1, x2, y2 })
    }
  }
  const overlap = []
  for (let i = 0; i < boxes.length; i++) {
    const A = boxes[i]
    for (let j = i + 1; j < boxes.length; j++) {
      const B = boxes[j]
      const w = Math.min(A.x2, B.x2) - Math.max(A.x1, B.x1)
      const h = Math.min(A.y2, B.y2) - Math.max(A.y1, B.y1)
      if (w <= 2 || h <= 2) continue
      if (A.el.contains(B.el) || B.el.contains(A.el)) continue
      overlap.push(`${label(A.el)}  ×  ${label(B.el)}  (${Math.round(w)}×${Math.round(h)})`)
      if (overlap.length > 40) break
    }
    if (overlap.length > 40) break
  }

  // 그래프(svg.chart) 안 글자끼리 겹침 — 칸을 좁혔을 때 눈금 글자가 서로 덮이는지(장비 그림 svg는 check-diagram-layout.mjs가 따로 잰다)
  for (const svg of document.querySelectorAll('svg.chart')) {
    if (!vis(svg)) continue
    const ts = [...svg.querySelectorAll('text')].map((t) => ({ t, r: t.getBoundingClientRect() })).filter((x) => x.r.width > 0)
    for (let i = 0; i < ts.length; i++)
      for (let j = i + 1; j < ts.length; j++) {
        const A = ts[i].r, B = ts[j].r
        const w = Math.min(A.right, B.right) - Math.max(A.left, B.left)
        const h = Math.min(A.bottom, B.bottom) - Math.max(A.top, B.top)
        if (w > 1 && h > 1) overlap.push(`그래프 글자 "${ts[i].t.textContent.trim()}" × "${ts[j].t.textContent.trim()}" (${Math.round(w)}×${Math.round(h)})`)
      }
  }

  // (b) 잘림
  const clipped = []
  for (const el of shown) {
    const t = ownText(el)
    if (!t && el.tagName !== 'BUTTON') continue
    const cs = getComputedStyle(el)
    const v = visibleRect(el)
    if (!v.empty && v.hardClip) { clipped.push(`${label(el)} — 조상 overflow:hidden에 잘림`); continue }
    if (cs.display.startsWith('inline') && cs.display !== 'inline-block' && cs.display !== 'inline-flex') continue
    if (/auto|scroll/.test(cs.overflowX)) continue
    if (el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0) clipped.push(`${label(el)} — 글자가 상자를 넘침(${el.scrollWidth} > ${el.clientWidth})`)
  }

  // (c) 한 글자씩 꺾임
  const perChar = []
  for (const el of shown) {
    const nodes = [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent.trim())
    if (!nodes.length) continue
    const text = nodes.map((n) => n.textContent).join('').trim()
    const chars = [...text.replace(/\s+/g, '')].length
    if (chars < 2) continue
    const tops = new Set()
    for (const n of nodes) {
      const rg = document.createRange()
      rg.selectNodeContents(n)
      for (const r of rg.getClientRects()) if (r.width > 0.5) tops.add(Math.round(r.top))
    }
    const lines = tops.size
    if (lines < 2) continue
    const fs = parseFloat(getComputedStyle(el).fontSize) || 16
    const w = el.getBoundingClientRect().width
    if ((w < fs * 3 && lines >= 3) || chars / lines < 3.5) perChar.push(`${label(el)} — 폭 ${Math.round(w)}px에 ${lines}줄(${chars}글자)`)
  }

  // (d) 문서 가로 넘침
  const docOverflow = document.documentElement.scrollWidth > window.innerWidth ? document.documentElement.scrollWidth - window.innerWidth : 0

  // (e) 청록
  const teal = []
  const hsl = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/)
    if (!m) return null
    const [r, g, b, a = 1] = m[1].split(/[\s,/]+/).filter(Boolean).map(Number)
    if (a === 0) return null
    const R = r / 255, G = g / 255, B = b / 255
    const mx = Math.max(R, G, B), mn = Math.min(R, G, B), d = mx - mn
    const l = (mx + mn) / 2
    if (d === 0) return { h: 0, s: 0 }
    const s = d / (1 - Math.abs(2 * l - 1))
    let h = mx === R ? ((G - B) / d) % 6 : mx === G ? (B - R) / d + 2 : (R - G) / d + 4
    h = (h * 60 + 360) % 360
    return { h, s }
  }
  for (const el of document.querySelectorAll('body, body *')) {
    for (const pseudo of [null, '::before', '::after']) {
      const cs = getComputedStyle(el, pseudo)
      for (const p of ['color', 'backgroundColor', 'borderTopColor', 'borderLeftColor', 'borderBottomColor', 'borderRightColor', 'outlineColor', 'fill', 'stroke']) {
        const v = cs[p]
        if (!v) continue
        const c = hsl(v)
        if (c && c.h >= 165 && c.h <= 200 && c.s > 0.3) teal.push(`${label(el)}${pseudo ?? ''} ${p}=${v}`)
      }
    }
    if (teal.length > 20) break
  }
  return { overlap, clipped, perChar, docOverflow, teal }
}

async function injectFaults(page) {
  for (const [eq, kinds] of FAULTS) {
    await page.selectOption('[data-testid=demo-equipment]', eq)
    for (const k of kinds) {
      const box = page.locator(`[data-testid="demo-kind-${k}"]`)
      if (!(await box.isChecked())) {
        await box.check()
        await page.waitForFunction((sel) => !document.querySelector(sel)?.disabled, `[data-testid="demo-kind-${k}"]`)
      }
    }
  }
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=demo-injected-item]').length >= 6, null, { timeout: 10_000 })
  await page.waitForTimeout(800)
}

/** 분할선 상태 읽기 */
const readSplit = (page, id) =>
  page.locator(`[data-testid="${id}"]`).evaluate((el) => ({
    now: Number(el.getAttribute('aria-valuenow')), min: Number(el.getAttribute('aria-valuemin')), max: Number(el.getAttribute('aria-valuemax')),
    def: Number(el.dataset.def), sign: Number(el.dataset.sign), axis: el.dataset.axis,
  }))
const splitIds = (page) =>
  page.evaluate(() => [...document.querySelectorAll('main [role=separator][data-testid]')].filter((e) => e.getBoundingClientRect().width > 0).map((e) => e.dataset.testid))

/** 마우스로 끌기: 분할선 가운데에서 dir(+1 = 값 커지는 쪽) 방향으로 창 끝까지 */
async function dragToEdge(page, id, dir) {
  const loc = page.locator(`[data-testid="${id}"]`)
  await loc.scrollIntoViewIfNeeded()
  const s = await readSplit(page, id)
  const box = await loc.boundingBox()
  const vp = page.viewportSize()
  // 누를 자리는 분할선에서 '지금 화면에 보이는' 부분 가운데 — 세로 선은 화면보다 길어 box.y가 음수일 수 있다
  const mid = (lo, hi) => (Math.max(lo, 0) + Math.min(hi, lo === box.x ? vp.width : vp.height)) / 2
  const cx = box.width > vp.width ? mid(box.x, box.x + box.width) : box.x + box.width / 2
  const cy = box.height > 60 ? mid(box.y, box.y + box.height) : box.y + box.height / 2
  const along = dir * s.sign // 화면 좌표에서 움직일 방향(+ = 오른쪽·아래)
  const tx = s.axis === 'x' ? (along > 0 ? vp.width - 2 : 1) : cx
  const ty = s.axis === 'y' ? (along > 0 ? vp.height - 2 : 1) : cy
  await page.mouse.move(cx, cy)
  await page.mouse.down()
  await page.mouse.move(tx, ty, { steps: 6 })
  await page.mouse.up()
  await page.waitForTimeout(120)
  return readSplit(page, id)
}

const server = argBase ? { base: argBase, stop: () => {} } : await startServer()
const browser = await chromium.launch().catch(() => chromium.launch({ channel: 'chrome' }))
mkdirSync(outDir, { recursive: true })
const rows = []
const splitRows = []
let failures = 0
const fail = (msg) => {
  failures++
  console.log(`  FAIL ${msg}`)
}
try {
  for (const r of ROUTES) {
    for (const w of WIDTHS) {
      const ctx = await browser.newContext({ viewport: { width: w, height: heightOf(w) }, deviceScaleFactor: 1, reducedMotion: 'reduce' })
      const page = await ctx.newPage()
      const errors = []
      page.on('pageerror', (e) => errors.push(String(e)))
      await page.goto(`${server.base}${r.path}`)
      await page.evaluate(() => {
        for (const k of Object.keys(localStorage)) if (k.startsWith('fmc-web.')) localStorage.removeItem(k)
      })
      await page.reload()
      await page.waitForSelector('[data-testid=demo-bar]')
      await injectFaults(page)
      if (r.name === 'chat') {
        await page.locator('[data-testid=suggestion-chip]').first().click()
        await page.waitForFunction(() => !document.querySelector('[data-testid=stream-cursor]') && document.querySelector('[data-testid=msg-assistant]'), null, { timeout: 20_000 })
      }
      if (r.name === 'data') {
        await page.locator('[data-testid=sql-example]').first().click().catch(() => {})
        await page.locator('[data-testid=sql-run]').click().catch(() => {})
        await page.waitForTimeout(600)
      }
      await page.locator('[data-testid=reset-sizes]').click()
      await page.evaluate(() => window.scrollTo(0, 0))
      await page.waitForTimeout(400)
      console.log(`\n${r.path} @${w}`)

      // 기본 크기
      const m = await page.evaluate(measure)
      const n = m.overlap.length + m.clipped.length + m.perChar.length + (m.docOverflow ? 1 : 0) + m.teal.length
      for (const x of m.overlap.slice(0, 10)) fail(`겹침 ${x}`)
      for (const x of m.clipped.slice(0, 10)) fail(`잘림 ${x}`)
      for (const x of m.perChar.slice(0, 10)) fail(`글자 꺾임 ${x}`)
      if (m.docOverflow) fail(`페이지 가로 넘침 ${m.docOverflow}px`)
      for (const x of m.teal.slice(0, 5)) fail(`(e) 청록 ${x}`)
      if (SHOTS.has(`${r.name}@${w}`)) await page.screenshot({ path: resolve(outDir, `W1-P3-06_S_${r.name}_${w}.png`), fullPage: true, animations: 'disabled' })

      // 분할선마다
      const ids = await splitIds(page)
      if (!ids.length) fail('분할선 0개')
      const changed = {}
      for (const id of ids) {
        const res = { route: r.path, w, id, lock: 'ok', a: 'ok', b: 'ok', c: '-', d: 'ok' }
        const s0 = await readSplit(page, id)
        // (0) 잠김: 최소 = 최대면 사용자가 아예 못 끈다
        if (!(s0.min < s0.max)) { res.lock = 'FAIL'; fail(`(0) ${id} 잠김 — 최소 ${s0.min} = 최대 ${s0.max} (지금 값 ${s0.now})`) }
        // (b) 마우스 끌기: 줄이는 쪽 → 범위 안 · 줄었거나 이미 최소
        const sDown = await dragToEdge(page, id, -1)
        if (sDown.now < sDown.min || sDown.now > s0.now) { res.b = 'FAIL'; fail(`(b) ${id} 줄이는 쪽 끌기 ${s0.now} → ${sDown.now} (최소 ${sDown.min})`) }
        const sUp = await dragToEdge(page, id, +1)
        if (sUp.now > sUp.max || sUp.now < sDown.now) { res.b = 'FAIL'; fail(`(b) ${id} 늘리는 쪽 끌기 ${sDown.now} → ${sUp.now} (최대 ${sUp.max})`) }
        // (0) 끌어서 값이 실제로 바뀌는가(최소 → 늘리기)
        if (s0.min < s0.max && sUp.now <= sDown.now) { res.lock = 'FAIL'; fail(`(0) ${id} 끌어도 값이 안 바뀜 (${sDown.now} → ${sUp.now})`) }
        // (a)(b) Home = 최소에서 멈춤 + 더 끌어도 그대로 · End = 최대. 양 끝에서 겹침·넘침
        const loc = page.locator(`[data-testid="${id}"]`)
        for (const [k, want] of [['Home', 'min'], ['End', 'max']]) {
          await loc.focus()
          await page.keyboard.press(k)
          await page.waitForTimeout(250)
          let st = await readSplit(page, id)
          if (st.now !== st[want]) { res.b = 'FAIL'; fail(`(b) ${id} ${k} → ${st.now}, 기대 ${want} ${st[want]}`) }
          if (k === 'Home') {
            st = await dragToEdge(page, id, -1)
            if (st.now !== st.min) { res.b = 'FAIL'; fail(`(b) ${id} 최소에서 더 끌었더니 ${st.now} (최소 ${st.min})`) }
          }
          const mm = await page.evaluate(measure)
          if (mm.overlap.length || mm.docOverflow) {
            res.a = 'FAIL'
            fail(`(a) ${id} ${want} 끝에서 겹침 ${mm.overlap.length} · 페이지 넘침 ${mm.docOverflow}px${mm.overlap[0] ? ` — ${mm.overlap[0]}` : ''}`)
          }
        }
        // (d) 두 번 누름 = 기본
        await loc.dblclick()
        await page.waitForTimeout(150)
        const sd = await readSplit(page, id)
        const defShown = Math.max(sd.min, Math.min(sd.max, sd.def))
        if (sd.now !== defShown) { res.d = 'FAIL'; fail(`(d) ${id} 두 번 누름 → ${sd.now}, 기대 ${defShown}`) }
        // (c) 준비: 키 한 번으로 기본값에서 바꿔 둔다
        await loc.focus()
        await page.keyboard.press(sd.axis === 'x' ? (sd.now - 16 >= sd.min ? 'ArrowLeft' : 'ArrowRight') : (sd.now - 16 >= sd.min ? 'ArrowUp' : 'ArrowDown'))
        await page.waitForTimeout(100)
        changed[id] = (await readSplit(page, id)).now
        splitRows.push(res)
      }
      // (c) 새로고침 뒤 유지(목업은 새로고침하면 주입이 풀리므로 다시 넣는다 — 배너 영역 분할선은 배너가 있어야 보임)
      await page.reload()
      await page.waitForSelector('[data-testid=demo-bar]')
      await injectFaults(page)
      if (r.name === 'data') {
        await page.locator('[data-testid=sql-example]').first().click().catch(() => {})
        await page.locator('[data-testid=sql-run]').click().catch(() => {})
        await page.waitForTimeout(600)
      }
      for (const id of Object.keys(changed)) {
        const row = splitRows.find((x) => x.route === r.path && x.w === w && x.id === id)
        if (!(await page.locator(`[data-testid="${id}"]`).count())) { row.c = 'FAIL'; fail(`(c) ${id} 새로고침 뒤 분할선 없음`); continue }
        const st = await readSplit(page, id)
        row.c = st.now === changed[id] ? 'ok' : 'FAIL'
        if (row.c === 'FAIL') fail(`(c) ${id} 새로고침 뒤 ${st.now}, 기대 ${changed[id]}`)
      }
      // (d) [기본 크기로] = 모두 기본값
      await page.locator('[data-testid=reset-sizes]').click()
      await page.waitForTimeout(300)
      for (const id of Object.keys(changed)) {
        if (!(await page.locator(`[data-testid="${id}"]`).count())) continue
        const st = await readSplit(page, id)
        const defShown = Math.max(st.min, Math.min(st.max, st.def))
        if (st.now !== defShown) {
          splitRows.find((x) => x.route === r.path && x.w === w && x.id === id).d = 'FAIL'
          fail(`(d) ${id} [기본 크기로] 뒤 ${st.now}, 기대 ${defShown}`)
        }
      }
      if (errors.length) fail(`페이지 오류 ${errors.length}건: ${errors[0]}`)
      rows.push({ route: r.path, w, overlap: m.overlap.length, clipped: m.clipped.length, perChar: m.perChar.length, doc: m.docOverflow, teal: m.teal.length, splits: ids.length, ok: !n })
      await ctx.close()
    }
  }
} finally {
  await browser.close()
  server.stop()
}

console.log('\n[기본 크기] 화면        폭   겹침 잘림 글자꺾임 가로넘침px 청록 분할선')
for (const x of rows) console.log(`${x.route.padEnd(18)} ${String(x.w).padStart(4)} ${String(x.overlap).padStart(6)} ${String(x.clipped).padStart(4)} ${String(x.perChar).padStart(8)} ${String(x.doc).padStart(10)} ${String(x.teal).padStart(4)} ${String(x.splits).padStart(6)}`)
console.log('\n[분할선] 화면      폭   분할선                 (0)안잠김 (a)끝까지 (b)최소멈춤 (c)새로고침 (d)기본값')
for (const x of splitRows) console.log(`${x.route.padEnd(10)} ${String(x.w).padStart(4)}  ${x.id.padEnd(22)} ${x.lock.padStart(8)} ${x.a.padStart(8)} ${x.b.padStart(10)} ${x.c.padStart(10)} ${x.d.padStart(9)}`)
writeFileSync(resolve(outDir, 'W1-P3-06_S_layout_check.json'), JSON.stringify({ base: server.base, widths: WIDTHS, rows, splitRows }, null, 2))
console.log(`\n${failures ? `실패 ${failures}건` : '전부 통과'} · 캡처 ${outDir}`)
process.exit(failures ? 1 : 0)
