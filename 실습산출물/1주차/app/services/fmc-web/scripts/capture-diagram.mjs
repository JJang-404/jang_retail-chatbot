/**
 * 장비 그림(EquipmentDiagram) 미리보기 캡처 — `node scripts/capture-diagram.mjs` (W1-P3-06 F)
 *
 * 1) Vite dev 서버(포트 5199, 목업)를 띄우고 개발용 하네스 /src/dev/preview.html?state=… 를 연다(라우터와 무관).
 * 2) 3상태를 캡처: normal(DEP 정상) · anomaly(EQP-05 A06 OES 창 오염) · down(LINK 끊김, 마지막 값)
 *      → P4_개발/screens/W1-P3-06_diagram_{normal,anomaly,down}.png (애니메이션은 멈춘 상태로)
 * 3) 같은 페이지에서 잰다(capture.mjs와 같은 기준):
 *      - 끊김 표시(data-state="comm")와 그 안 요소의 계산 색에 무채색(R·G·B 최대-최소 ≤ 24) 0건
 *      - 그림 안 보이는 글자 최소 크기 13px 이상, 이름표 값 16px
 *      - 이름표끼리 겹침 0건, 흐름 점선 개수·플라즈마 빗금 여부
 *    결과 JSON: P4_개발/screens/W1-P3-06_diagram_check.json. 하나라도 어긋나면 종료 코드 1
 */
import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const webDir = resolve(here, '..')
const outDir = resolve(webDir, '../../../P4_개발/screens')
const PORT = 5199
const BASE = `http://localhost:${PORT}`
const WIDTHS = [828, 668] // 패널 폭 → 그림 800px(최대) / 640px(최소 폭)

async function isUp() {
  try {
    return (await fetch(`${BASE}/src/dev/preview.html`)).ok
  } catch {
    return false
  }
}
async function startServer() {
  if (await isUp()) return null
  const proc = spawn('npx', ['vite', '--port', String(PORT), '--strictPort'], { cwd: webDir, env: { ...process.env, VITE_MOCK: 'true' }, stdio: ['ignore', 'pipe', 'pipe'] })
  proc.stderr.on('data', (d) => process.stderr.write(d))
  for (let i = 0; i < 60; i++) {
    if (await isUp()) return proc
    await new Promise((r) => setTimeout(r, 500))
  }
  proc.kill()
  throw new Error('dev 서버가 30초 안에 뜨지 않았습니다')
}

function measure(page) {
  return page.evaluate(() => {
    const parse = (c) => {
      const m = c && c.match(/rgba?\(([^)]+)\)/)
      if (!m) return null
      const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number)
      return { r, g, b, a }
    }
    const achromatic = ({ r, g, b }) => Math.max(r, g, b) - Math.min(r, g, b) <= 24
    const root = document.querySelector('[data-testid=equipment-diagram]')
    // 1) 끊김 표시 색
    const commRoots = [...root.querySelectorAll('[data-state="comm"], .comm')]
    const seen = new Set()
    const commBad = []
    let commChecked = 0
    for (const r0 of commRoots) {
      for (const el of [r0, ...r0.querySelectorAll('*')]) {
        if (seen.has(el)) continue
        seen.add(el)
        const cs = getComputedStyle(el)
        const props = [['color', cs.color], ['background-color', cs.backgroundColor]]
        for (const side of ['Top', 'Right', 'Bottom', 'Left']) {
          if (parseFloat(cs[`border${side}Width`]) > 0 && cs[`border${side}Style`] !== 'none') props.push([`border-${side}`, cs[`border${side}Color`]])
        }
        if (el instanceof SVGElement) {
          const tag = el.tagName.toLowerCase()
          if (!['g', 'line', 'svg'].includes(tag)) props.push(['fill', cs.fill])
          if (tag !== 'g' && tag !== 'svg' && parseFloat(cs.strokeWidth) > 0) props.push(['stroke', cs.stroke])
        }
        for (const [name, val] of props) {
          const c = parse(val)
          if (!c || c.a === 0) continue
          if (name === 'color' && !(el.textContent ?? '').trim()) continue
          commChecked++
          if (achromatic(c)) commBad.push({ tag: el.tagName.toLowerCase(), cls: String(el.className?.baseVal ?? el.className ?? ''), prop: name, value: val })
        }
      }
    }
    // 2) 글자 크기(보이는 글자 노드 전체 — SVG text는 화면 크기로 환산)
    const sizes = []
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    while (walker.nextNode()) {
      const n = walker.currentNode
      if (!n.textContent.trim()) continue
      const el = n.parentElement
      if (el.closest('title, desc')) continue
      const r = el.getBoundingClientRect()
      if (r.width === 0) continue
      let px = parseFloat(getComputedStyle(el).fontSize)
      if (el instanceof SVGElement) {
        const svg = el.ownerSVGElement
        px *= svg.getBoundingClientRect().width / svg.viewBox.baseVal.width
      }
      sizes.push({ text: n.textContent.trim().slice(0, 20), px: +px.toFixed(2) })
    }
    // 3) 이름표 겹침·값 글자 크기
    const tags = [...root.querySelectorAll('.stage > .dtag')].map((t) => ({ svid: t.dataset.svid, r: t.getBoundingClientRect(), vpx: parseFloat(getComputedStyle(t.querySelector('.vl')).fontSize) }))
    const overlaps = []
    for (let i = 0; i < tags.length; i++)
      for (let j = i + 1; j < tags.length; j++) {
        const a = tags[i].r, b = tags[j].r
        if (a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5) overlaps.push([tags[i].svid, tags[j].svid])
      }
    const stage = root.querySelector('.stage').getBoundingClientRect()
    const outside = tags.filter((t) => t.r.left < stage.left - 1 || t.r.right > stage.right + 1 || t.r.top < stage.top - 1 || t.r.bottom > stage.bottom + 1).map((t) => t.svid)
    return {
      diagram_px: { w: Math.round(stage.width), h: Math.round(stage.height) },
      tags: tags.length,
      tag_value_px: [...new Set(tags.map((t) => t.vpx))],
      tag_overlaps: overlaps,
      tags_outside: outside,
      min_text_px: Math.min(...sizes.map((s) => s.px)),
      text_nodes: sizes.length,
      smallest: sizes.sort((a, b) => a.px - b.px).slice(0, 3),
      comm_roots: commRoots.length,
      comm_checked: commChecked,
      comm_achromatic: commBad,
      flows: [...root.querySelectorAll('[data-flow]')].map((e) => e.dataset.flow),
      plasma_hatch: !!root.querySelector('[data-testid=plasma-hatch]'),
      red_tags: [...root.querySelectorAll('.dtag.bad')].map((e) => e.dataset.svid),
      missing_tags: [...root.querySelectorAll('.dtag[data-state=comm]')].length,
    }
  })
}

const server = await startServer()
let browser
try {
  browser = await chromium.launch({ channel: process.env.PW_CHANNEL }).catch(() => chromium.launch({ channel: 'chrome' }))
  mkdirSync(outDir, { recursive: true })
  const result = {}
  let fail = 0
  for (const width of WIDTHS) {
    for (const state of ['normal', 'anomaly', 'down']) {
      const page = await browser.newPage({ viewport: { width: width + 40, height: 720 }, deviceScaleFactor: 2 })
      const errors = []
      page.on('pageerror', (e) => errors.push(String(e)))
      page.on('response', (r) => r.status() >= 400 && !r.url().endsWith('/favicon.ico') && errors.push(`${r.status()} ${r.url()}`))
      await page.goto(`${BASE}/src/dev/preview.html?state=${state}&w=${width}`)
      await page.waitForSelector('[data-testid=equipment-diagram] .dtag')
      const m = await measure(page)
      if (width === WIDTHS[0]) {
        // 캡처(클릭 전). anomaly 는 하네스가 알람 센서(OES)를 미리 고른 상태
        await page.locator('.panel').screenshot({ path: resolve(outDir, `W1-P3-06_diagram_${state}.png`), animations: 'disabled' })
      }
      // 클릭 → select 이벤트(하네스가 선택 SVID를 적는다)
      await page.click('[data-testid=diagram-tag-1003]')
      m.click_emits = await page.textContent('[data-testid=preview-last]')
      m.errors = errors
      const key = `${state}@${width}`
      result[key] = m
      const bad =
        errors.length || m.comm_achromatic.length || m.min_text_px < 13 || m.tag_overlaps.length || m.tags_outside.length || m.tags !== 11 || !m.tag_value_px.every((p) => p === 16)
      if (bad) fail++
      console.log(`${bad ? 'FAIL' : 'ok  '} ${key} 그림 ${m.diagram_px.w}×${m.diagram_px.h} 이름표 ${m.tags} 겹침 ${m.tag_overlaps.length} 밖 ${m.tags_outside.length} 최소 글자 ${m.min_text_px}px 값 ${m.tag_value_px}px 끊김 색 ${m.comm_checked}개 중 무채색 ${m.comm_achromatic.length} 흐름 [${m.flows}] 빗금 ${m.plasma_hatch} 적색 [${m.red_tags}] 미수신 ${m.missing_tags} 클릭 '${m.click_emits}' 오류 ${errors.length}`)
      await page.close()
    }
  }
  writeFileSync(resolve(outDir, 'W1-P3-06_diagram_check.json'), JSON.stringify(result, null, 2))
  console.log(fail ? `FAIL ${fail}건` : 'PASS 6/6')
  process.exitCode = fail ? 1 : 0
} finally {
  await browser?.close()
  server?.kill()
}
