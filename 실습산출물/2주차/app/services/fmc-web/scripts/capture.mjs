/**
 * 화면 캡처 스크립트 — `npm run capture` (W1-P3-06 재설계 반영)
 * 출처: 실습산출물/1주차/app/services/web/scripts/capture.mjs (리테일, J-6 복사 후 화면·검사 바꿈)
 *
 * 1) Vite dev 서버를 목업 모드(VITE_MOCK=true)로 띄운다(포트 5198, 이미 떠 있으면 재사용). 목업 = 브라우저 안 시뮬레이터, 8대 정상으로 시작.
 * 2) Playwright로 1440×900 캡처(점멸 애니메이션은 캡처 때 멈춤: animations 'disabled'). 화면마다 새 페이지 = 새 시뮬레이터(정상 시작).
 *      SCR-01            /monitor  정상(8/8, 그래프·TTTM, 색 없음)
 *      SCR-01-A06-EQP05  시연 줄로 EQP-05에 A06(OES 창 오염) 주입 → 배너 7항목·이탈 점(적색)
 *      SCR-01-LINK-EQP03 시연 줄로 EQP-03에 path:LINK 주입 → 끊김 네이비(행·구간·배너)
 *      SCR-02 /path-map(정상) · SCR-02-LINK-EQP03(끊김 원인 네이비 + 뒤 구간 확인 불가) · SCR-03 /chat(질문 4가지) · SCR-04 /history
 *      SCR-05            /data  '실무에서 쓰는 SQL' 추세 예시 실행 → 결과 표 + 시간 축 그래프
 *      SCR-05-raw        /data  trace [원본] → 제외·보정 점과 사유 표(그 구역으로 스크롤)
 * 3) 저장: 실습산출물/1주차/P3_설계/screens/
 *      SCR-xx.png · SCR-xx.boxes.json(data-testid → 보이는 첫 요소 x,y,w,h, 개수 — 번호 마커 위치용)
 *      SCR-xx-full.png — 문서가 900px보다 길면 전체 페이지도
 *      SCR-xx.commcheck.json — 끊김·지연 표시(data-state="comm"|"delayed")와 그 안 요소의 계산 색에 무채색이 있는지(FMC-F008-AC1)
 *      SCR-xx.textcheck.json — 보이는 글자 노드 전체: 글자 크기 최소(기준 13px 이상)·대비 최소(기준 4.5:1, 비활성 버튼은 WCAG 예외로 따로 셈)
 *    콘솔 오류·가로 스크롤·무채색·13px 미만·대비 미달이 하나라도 있으면 종료 코드 1
 *
 * 환경 변수: PW_CHANNEL=chrome 이면 설치된 Google Chrome을 쓴다(기본은 Playwright Chromium, 실패 시 chrome으로 대체).
 */
import { spawn } from 'node:child_process'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const webDir = resolve(here, '..')
const outDir = process.env.CAPTURE_OUT_DIR ? resolve(process.env.CAPTURE_OUT_DIR) : resolve(webDir, '../../../P3_설계/screens')
const PORT = 5198
const BASE = `http://localhost:${PORT}`
const VIEWPORT = { width: 1440, height: 900 }

async function isUp() {
  try {
    return (await fetch(BASE)).ok
  } catch {
    return false
  }
}

async function startServer() {
  if (await isUp()) return null
  const proc = spawn('npx', ['vite', '--port', String(PORT), '--strictPort'], {
    cwd: webDir,
    env: { ...process.env, VITE_MOCK: 'true' },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  proc.stderr.on('data', (d) => process.stderr.write(d))
  for (let i = 0; i < 60; i++) {
    if (await isUp()) return proc
    await new Promise((r) => setTimeout(r, 500))
  }
  proc.kill()
  throw new Error('dev 서버가 30초 안에 뜨지 않았습니다')
}

async function collectBoxes(page) {
  return page.evaluate(({ w, h }) => {
    const out = {}
    // 키: data-testid, 그리고 data-state가 있으면 'testid@상태'(예: equipment-card@comm)도 — 번호 마커를 끊김 요소에 놓기 위해
    for (const el of document.querySelectorAll('[data-testid]')) {
      const tid = el.getAttribute('data-testid')
      const r = el.getBoundingClientRect()
      const visible = r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < h && r.left < w
      const keys = el.dataset.state ? [tid, `${tid}@${el.dataset.state}`] : [tid]
      for (const id of keys) {
      if (!out[id]) out[id] = { x: 0, y: 0, w: 0, h: 0, count: 0, visible: false }
      out[id].count++
      if (visible && !out[id].visible) {
        const x = Math.max(0, r.left)
        const y = Math.max(0, r.top)
        Object.assign(out[id], {
          x: Math.round(x),
          y: Math.round(y),
          w: Math.round(Math.min(r.right, w) - x),
          h: Math.round(Math.min(r.bottom, h) - y),
          visible: true,
        })
      }
      }
    }
    return out
  }, { w: VIEWPORT.width, h: VIEWPORT.height })
}

/** 끊김·지연 표시 요소와 그 안 모든 요소의 계산 색을 검사한다(투명 0은 제외, 테두리는 두께 > 0일 때만) */
async function checkCommColors(page) {
  return page.evaluate(() => {
    const parse = (c) => {
      const m = c && c.match(/rgba?\(([^)]+)\)/)
      if (!m) return null
      const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number)
      return { r, g, b, a }
    }
    const achromatic = ({ r, g, b }) => Math.max(r, g, b) - Math.min(r, g, b) <= 24
    const roots = [...document.querySelectorAll('[data-state="comm"], [data-state="delayed"], .comm')]
    const seen = new Set()
    const bad = []
    let checked = 0
    for (const root of roots) {
      for (const el of [root, ...root.querySelectorAll('*')]) {
        if (seen.has(el)) continue
        seen.add(el)
        const r = el.getBoundingClientRect()
        if (r.width === 0 && r.height === 0) continue
        const cs = getComputedStyle(el)
        const props = [['color', cs.color], ['background-color', cs.backgroundColor]]
        for (const side of ['Top', 'Right', 'Bottom', 'Left']) {
          if (parseFloat(cs[`border${side}Width`]) > 0 && cs[`border${side}Style`] !== 'none') props.push([`border-${side.toLowerCase()}-color`, cs[`border${side}Color`]])
        }
        if (el instanceof SVGElement) {
          // g(묶음)는 직접 칠하지 않고, line은 fill이 그려지지 않는다 → 그려지는 속성만 검사
          const tag = el.tagName.toLowerCase()
          if (!['g', 'line', 'svg'].includes(tag)) props.push(['fill', cs.fill])
          if (tag !== 'g' && tag !== 'svg' && parseFloat(cs.strokeWidth) > 0) props.push(['stroke', cs.stroke])
        }
        for (const [name, val] of props) {
          const c = parse(val)
          if (!c || c.a === 0) continue
          if (name === 'color' && !(el.textContent ?? '').trim()) continue // 글자가 없는 요소의 color는 보이지 않음
          checked++
          if (achromatic(c)) bad.push({ testid: el.closest('[data-testid]')?.getAttribute('data-testid') ?? null, tag: el.tagName.toLowerCase(), cls: String(el.className?.baseVal ?? el.className ?? ''), prop: name, value: val })
        }
      }
    }
    return { roots: roots.length, by_state: { comm: roots.filter((e) => e.dataset.state === 'comm' || e.classList.contains('comm')).length, delayed: roots.filter((e) => e.dataset.state === 'delayed').length }, checked, bad }
  })
}

async function waitIdle(page) {
  await page.waitForFunction(() => !document.querySelector('[data-testid=stream-cursor]') && !document.querySelector('[data-testid=chat-input]')?.disabled, null, { timeout: 30_000 })
}

/** 보이는 글자 노드의 글자 크기·대비. 바탕은 위로 올라가며 처음 만나는 불투명 바탕(반투명은 겹쳐 계산), 투명도는 조상 opacity 곱 */
async function checkText(page) {
  return page.evaluate(() => {
    // 점멸(끊김 표시)은 캡처와 같은 '켜짐' 상태에서 잰다. 꺼짐(opacity .55) 반쪽은 문서에 따로 적는다
    for (const a of document.getAnimations()) { a.pause(); a.currentTime = 750 }
    const parse = (c) => {
      const m = c && c.match(/rgba?\(([^)]+)\)/)
      if (!m) return null
      const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number)
      return { r, g, b, a }
    }
    const lum = ({ r, g, b }) => {
      const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    }
    const over = (top, bot) => ({ r: top.r * top.a + bot.r * (1 - top.a), g: top.g * top.a + bot.g * (1 - top.a), b: top.b * top.a + bot.b * (1 - top.a), a: 1 })
    function bgOf(el) {
      const layers = []
      for (let e = el; e; e = e.parentElement) {
        const c = parse(getComputedStyle(e).backgroundColor)
        if (c && c.a > 0) { layers.push(c); if (c.a >= 1) break }
      }
      let base = { r: 255, g: 255, b: 255, a: 1 }
      for (const l of layers.reverse()) base = over(l, base)
      return base
    }
    function opacityOf(el) { let o = 1; for (let e = el; e; e = e.parentElement) o *= Number(getComputedStyle(e).opacity); return o }
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    let n = 0, minSize = Infinity, minContrast = Infinity, small = [], low = [], disabledLow = 0
    for (let t = walker.nextNode(); t; t = walker.nextNode()) {
      if (!t.textContent.trim()) continue
      const el = t.parentElement
      if (!el || el.closest('title, style, script, option')) continue
      const r = el.getBoundingClientRect()
      if (r.width === 0 || r.height === 0) continue
      const cs = getComputedStyle(el)
      if (cs.visibility === 'hidden' || cs.display === 'none') continue
      n++
      const size = parseFloat(cs.fontSize)
      minSize = Math.min(minSize, size)
      if (size < 13) small.push({ text: t.textContent.trim().slice(0, 30), size, tag: el.tagName.toLowerCase() })
      const isSvg = el instanceof SVGElement
      const fg0 = parse(isSvg ? cs.fill : cs.color)
      if (!fg0) continue
      const bg = bgOf(el)
      const op = opacityOf(el) * (fg0.a ?? 1)
      const fg = over({ ...fg0, a: op }, bg)
      const L1 = lum(fg), L2 = lum(bg)
      const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05)
      const disabled = !!el.closest('button:disabled, input:disabled, select:disabled, textarea:disabled')
      if (disabled) { if (ratio < 4.5) disabledLow++; continue }
      minContrast = Math.min(minContrast, ratio)
      if (ratio < 4.5) low.push({ text: t.textContent.trim().slice(0, 30), ratio: Number(ratio.toFixed(2)), fg: isSvg ? cs.fill : cs.color, bg: `rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)})` })
    }
    // 회색 예시(placeholder) — 빈 입력칸만
    const ghosts = []
    for (const el of document.querySelectorAll('input[placeholder], textarea[placeholder]')) {
      if (el.value || !el.placeholder || el.disabled) continue
      const fg = parse(getComputedStyle(el, '::placeholder').color)
      const bg = bgOf(el)
      const L1 = lum(over({ ...fg, a: fg.a ?? 1 }, bg)), L2 = lum(bg)
      const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05)
      ghosts.push({ testid: el.dataset.testid ?? null, ratio: Number(ratio.toFixed(2)), size: parseFloat(getComputedStyle(el).fontSize) })
      minContrast = Math.min(minContrast, ratio)
      if (ratio < 4.5) low.push({ text: `placeholder ${el.dataset.testid}`, ratio: Number(ratio.toFixed(2)) })
    }
    return { text_nodes: n, placeholders: ghosts, min_font_px: minSize, min_contrast: Number(minContrast.toFixed(2)), under_13px: small, under_4_5: low, disabled_under_4_5_exempt: disabledLow }
  })
}

async function waitMonitor(page) {
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=equipment-row]').length === 8 && document.querySelector('[data-testid=trend-chart]') && document.querySelector('[data-testid=trace-chart]') && document.querySelector('[data-testid=equipment-diagram]'))
}
async function inject(page, eq, kind) {
  await page.getByTestId('demo-equipment').selectOption(eq)
  // 시연 줄 체크 박스(W1-P3-06 Q): 체크 = 주입
  await page.getByTestId(`demo-kind-${kind}`).check()
}

const SCREENS = [
  { id: 'SCR-01', path: '/monitor', prepare: waitMonitor },
  {
    id: 'SCR-01-A06-EQP05',
    path: '/monitor',
    async prepare(page) {
      await waitMonitor(page)
      await inject(page, 'EQP-05', 'A06')
      await page.waitForFunction(() => document.querySelector('[data-testid=alarm-banner]') && Number(document.querySelector('[data-testid=trend-chart]')?.getAttribute('data-flagged')) > 0 && document.querySelector('[data-testid=focus-head]')?.textContent?.includes('EQP-05') && document.querySelector('[data-testid=equipment-diagram][data-eq-state=anomaly] .dtag.bad'))
    },
  },
  {
    id: 'SCR-01-LINK-EQP03',
    path: '/monitor',
    async prepare(page) {
      await waitMonitor(page)
      await inject(page, 'EQP-03', 'path:LINK')
      await page.waitForFunction(() => document.querySelector('[data-testid=alarm-banner][data-state=comm]') && document.querySelector('[data-testid=equipment-row][data-state=comm]') && document.querySelector('[data-testid=equipment-diagram][data-eq-state=down]'))
    },
  },
  {
    id: 'SCR-02',
    path: '/path-map',
    async prepare(page) {
      await page.waitForFunction(() => document.querySelectorAll('[data-testid=pathmap-row]').length === 8)
      await page.getByTestId('pathmap-replay').click()
      await page.waitForFunction(() => /멈춤|끝까지 도착/.test(document.querySelector('[data-testid=pathmap-replay-msg]')?.textContent ?? ''), null, { timeout: 10_000 })
    },
  },
  {
    // W1-P3-06 L: 끊김 원인 구간(LINK-03)만 네이비 점멸, 그 뒤 구간은 '확인 불가(상류 끊김)' 중립
    id: 'SCR-02-LINK-EQP03',
    path: '/path-map',
    async prepare(page) {
      await page.waitForFunction(() => document.querySelectorAll('[data-testid=pathmap-row]').length === 8)
      await inject(page, 'EQP-03', 'path:LINK')
      await page.waitForFunction(() => document.querySelectorAll('[data-testid=pathmap-hop][data-state=unknown]').length > 0 && document.querySelector('[data-testid=pathmap-hop][data-state=comm]'))
      await page.locator('[data-testid=pathmap-row]', { hasText: 'EQP-03' }).locator('[data-testid=pathmap-hop][data-state=unknown]').first().click()
    },
  },
  {
    id: 'SCR-03',
    path: '/chat',
    async prepare(page) {
      for (let i = 0; i < 4; i++) {
        await page.getByTestId('suggestion-chip').nth(i).click()
        await page.waitForFunction((n) => document.querySelectorAll('[data-testid=msg-assistant]').length === n, i + 1)
        await waitIdle(page)
      }
      await page.getByTestId('citation-chip').nth(2).click() // ③ 첫 출처(D1) 펼침
      await page.getByTestId('citation-snippet').waitFor()
      await page.waitForFunction(() => document.querySelector('[data-testid=chat-input]')?.getAttribute('placeholder'))
      await page.evaluate(() => { const l = document.querySelector('[data-testid=chat-log]'); l.scrollTop = l.scrollHeight })
    },
  },
  { id: 'SCR-04', path: '/history', async prepare(page) { await page.getByTestId('history-row').first().waitFor() } },
  {
    id: 'SCR-05',
    path: '/data',
    async prepare(page) {
      await page.locator('[data-testid=sql-example][data-example-id=ex-trend]').click()
      await page.getByTestId('sql-run').click()
      await page.getByTestId('sql-chart').waitFor()
      await page.getByTestId('trace-chart').waitFor()
    },
  },
  {
    id: 'SCR-05-raw',
    path: '/data',
    async prepare(page) {
      await page.getByTestId('trace-chart').waitFor()
      await page.getByTestId('trace-mode-raw').click()
      await page.getByTestId('trace-reasons').waitFor()
      await page.getByTestId('preprocess-panel').evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 110))
    },
  },
]

async function launch() {
  if (process.env.PW_CHANNEL) return chromium.launch({ channel: process.env.PW_CHANNEL })
  try {
    return await chromium.launch()
  } catch (e) {
    console.log(`Playwright Chromium 실행 실패 → 설치된 Google Chrome(channel=chrome)으로 대체: ${String(e).split('\n')[0]}`)
    return chromium.launch({ channel: 'chrome' })
  }
}

async function main() {
  mkdirSync(outDir, { recursive: true })
  const server = await startServer()
  const browser = await launch()
  console.log(`브라우저: ${browser.browserType().name()} ${browser.version()}`)
  let failed = 0
  try {
    const context = await browser.newContext({ viewport: VIEWPORT, deviceScaleFactor: 1, locale: 'ko-KR', timezoneId: 'Asia/Seoul' })
    const shots = SCREENS
    for (const s of shots) {
      const page = await context.newPage()
      const errors = []
      page.on('pageerror', (e) => errors.push(String(e)))
      page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
      await page.goto(BASE + s.path, { waitUntil: 'networkidle' })
      await s.prepare(page)
      await page.mouse.move(0, 0)
      await page.waitForTimeout(300)
      const png = resolve(outDir, `${s.id}.png`)
      await page.screenshot({ path: png, animations: 'disabled' })
      const colors = await checkCommColors(page)
      const text = await checkText(page)
      writeFileSync(resolve(outDir, `${s.id}.textcheck.json`), JSON.stringify({ screen: s.id, path: s.path, rule: '글자 13px 이상, 대비 4.5:1 이상(비활성 컨트롤은 WCAG 1.4.3 예외로 따로 셈)', ...text }, null, 2) + '\n')
      if (text.under_13px.length) errors.push(`13px 미만 글자 ${text.under_13px.length}개: ${JSON.stringify(text.under_13px.slice(0, 3))}`)
      if (text.under_4_5.length) errors.push(`대비 4.5:1 미만 ${text.under_4_5.length}개: ${JSON.stringify(text.under_4_5.slice(0, 3))}`)
      const docScroll = await page.evaluate(() => ({ w: document.documentElement.scrollWidth, h: document.documentElement.scrollHeight }))
      let line = `${s.id} ${s.path} → ${png} · 끊김/지연 표시 ${colors.roots}곳(comm ${colors.by_state.comm}·delayed ${colors.by_state.delayed}) 색 ${colors.checked}개 검사 무채색 ${colors.bad.length}건 · 문서 ${docScroll.w}×${docScroll.h} · 글자 ${text.text_nodes}개 최소 ${text.min_font_px}px 대비 최소 ${text.min_contrast}:1 · 콘솔 오류 ${errors.filter((e) => !/^(13px|대비)/.test(e)).length}건`
      const fullPng = resolve(outDir, `${s.id}-full.png`)
      if (docScroll.h > VIEWPORT.height) {
        await page.screenshot({ path: fullPng, fullPage: true, animations: 'disabled' })
        line += ` · 전체 페이지 ${fullPng}`
      } else rmSync(fullPng, { force: true }) // 스크롤이 없어지면 지난 전체 페이지 캡처를 지운다
      if (docScroll.w > VIEWPORT.width) errors.push(`가로 스크롤 ${docScroll.w}px > ${VIEWPORT.width}px`)
      {
        const boxes = await collectBoxes(page)
        writeFileSync(resolve(outDir, `${s.id}.boxes.json`), JSON.stringify({ screen: s.id, path: s.path, viewport: VIEWPORT, captured_at: new Date().toISOString(), note: 'CSS px, 뷰포트 좌상단 기준. 같은 testid가 여러 개면 화면에 보이는 첫 번째 요소의 상자와 전체 개수(count)', boxes }, null, 2) + '\n')
        line += ` · testid ${Object.keys(boxes).length}종(보임 ${Object.values(boxes).filter((b) => b.visible).length})`
      }
      writeFileSync(resolve(outDir, `${s.id}.commcheck.json`), JSON.stringify({ screen: s.id, path: s.path, rule: '무채색 = max(R,G,B) - min(R,G,B) <= 24 (회색·흰색·검정), 투명 제외', ...colors }, null, 2) + '\n')
      console.log(line)
      for (const b of colors.bad) console.log(`  무채색: ${JSON.stringify(b)}`)
      for (const e of errors) console.log(`  오류: ${e}`)
      if (colors.bad.length || errors.length) failed++
      await page.close()
    }
  } finally {
    await browser.close()
    server?.kill()
  }
  console.log(failed ? `FAIL: ${failed}화면` : `PASS: ${SCREENS.length}화면 — 끊김·지연 표시 무채색 0건, 13px 미만 0, 대비 4.5:1 미만 0, 콘솔 오류 0건`)
  process.exit(failed ? 1 : 0)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
