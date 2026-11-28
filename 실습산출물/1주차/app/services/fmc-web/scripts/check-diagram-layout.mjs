/**
 * 장비 그림 이름표 겹침·크기 조절 검사 — `node scripts/check-diagram-layout.mjs [BASE]` (W1-P3-06 P)
 *
 * 실연동 화면(기본 http://localhost:5183/monitor, fmc-web-live)을 창 폭 3가지 × 그림 높이 여러 값으로 열고 잰다.
 *   - 이름표끼리 겹침 0, 그림 밖 0, 이름표가 부품 상자·그림 글자를 가린 넓이(px²)
 *   - 지시선 길이 최대(px) — 이름표가 자기 부품에서 너무 멀지 않게
 *   - 목록 보기(그림이 너무 작을 때) 여부
 *   - 크기 조절: 그림 크기 손잡이 끌기 → 그림 높이가 바뀌고 새로고침 뒤에도 유지, 두 번 누르면 기본
 *   - 열 경계(장비 목록 | 가운데 | 오른쪽) 끌기 → 열 폭이 바뀜
 * 캡처: P4_개발/screens/W1-P3-06_P_{폭}_{높이}.png(그림 부분), 결과 JSON W1-P3-06_P_layout_check.json
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '../../../../P4_개발/screens')
const BASE = process.argv[2] ?? 'http://localhost:5183'
const VIEWPORTS = [
  [1280, 800],
  [1440, 900],
  [1920, 1080],
]
const HEIGHTS = [260, 390, 520]
const SHOTS = new Set(['1440x390', '1280x390', '1920x520', '1440x260', '1440x520', '1920x390'])

async function measure(page) {
  return page.evaluate(() => {
    const root = document.querySelector('[data-testid=equipment-diagram]')
    const st = root.querySelector('.stage')
    const sr = st.getBoundingClientRect()
    const tags = [...root.querySelectorAll('.stage > .dtag')].map((e) => ({ svid: e.dataset.svid, n: e.querySelector('.nm').textContent, r: e.getBoundingClientRect() }))
    const svg = root.querySelector('svg.eqd-svg')
    const obs = [...svg.querySelectorAll('rect.box, circle.box, text.lab, path.valve, rect.wafer')]
      .filter((e) => !(e.tagName === 'rect' && e.closest('[data-part=gas-box]')))
      .map((e) => ({ n: (e.textContent || e.getAttribute('class')).trim().slice(0, 12), r: e.getBoundingClientRect() }))
    const ov = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top))
    const tagTag = []
    const covers = []
    const outside = []
    let coverArea = 0
    for (let i = 0; i < tags.length; i++) {
      const a = tags[i].r
      if (a.left < sr.left - 0.5 || a.top < sr.top - 0.5 || a.right > sr.right + 0.5 || a.bottom > sr.bottom + 0.5) outside.push(tags[i].n)
      for (let j = i + 1; j < tags.length; j++) {
        const o = ov(a, tags[j].r)
        if (o > 0.5) tagTag.push(`${tags[i].n}×${tags[j].n}:${Math.round(o)}`)
      }
      for (const b of obs) {
        const o = ov(a, b.r)
        if (o > 1) {
          covers.push(`${tags[i].n}×${b.n}:${Math.round(o)}`)
          coverArea += o
        }
      }
    }
    const leaders = [...root.querySelectorAll('svg.leaders line.leader')].map((l) => ({
      svid: l.dataset.svid,
      len: Math.round(Math.hypot(l.x2.baseVal.value - l.x1.baseVal.value, l.y2.baseVal.value - l.y1.baseVal.value)),
    }))
    const valuePx = [...root.querySelectorAll('.dtag .vl')].map((e) => parseFloat(getComputedStyle(e).fontSize))
    return {
      stage: [Math.round(sr.width), Math.round(sr.height)],
      listMode: !!root.querySelector('[data-testid=diagram-tag-list]'),
      tags: root.querySelectorAll('.dtag[data-testid^=diagram-tag-]').length,
      tagTag,
      outside,
      covers,
      coverArea: Math.round(coverArea),
      maxLeader: Math.max(0, ...leaders.map((l) => l.len)),
      leaders,
      valuePx: [...new Set(valuePx)],
    }
  })
}

const settle = (page) => page.waitForTimeout(700)

const browser = await chromium.launch().catch(() => chromium.launch({ channel: 'chrome' }))
mkdirSync(outDir, { recursive: true })
const result = { base: BASE, layouts: {}, resize: {} }
let fail = 0
try {
  for (const [vw, vh] of VIEWPORTS) {
    const ctx = await browser.newContext({ viewport: { width: vw, height: vh }, deviceScaleFactor: 2 })
    const page = await ctx.newPage()
    await page.goto(`${BASE}/monitor`)
    await page.evaluate(() => {
      for (const k of Object.keys(localStorage)) if (k.startsWith('fmc-web.monitor.')) localStorage.removeItem(k)
    })
    await page.reload()
    await page.waitForSelector('[data-testid=equipment-diagram] .dtag')
    for (const h of HEIGHTS) {
      await page.evaluate((hh) => localStorage.setItem('fmc-web.monitor.diagram-h', String(hh)), h)
      await page.reload()
      await page.waitForSelector('[data-testid=equipment-diagram] .dtag')
      await settle(page)
      const m = await measure(page)
      const key = `${vw}x${h}`
      result.layouts[key] = m
      const bad = m.tags !== 11 || m.tagTag.length || m.outside.length || m.valuePx.some((p) => p < 16)
      if (bad) fail++
      console.log(`${bad ? 'FAIL' : 'ok  '} 창 ${vw}×${vh} 그림 높이 ${h} → 그림 ${m.stage.join('×')} ${m.listMode ? '목록 보기' : '그림 위'} 이름표 ${m.tags} 겹침 ${m.tagTag.length} 밖 ${m.outside.length} 가림 ${m.coverArea}px² 지시선 최대 ${m.maxLeader}px 값 ${m.valuePx}px`)
      if (m.covers.length) console.log(`       가림: ${m.covers.join(', ')}`)
      if (SHOTS.has(key)) {
        await page.locator('.panel.center').screenshot({ path: resolve(outDir, `W1-P3-06_P_${vw}_${h}.png`), animations: 'disabled' })
      }
    }
    await ctx.close()
  }

  // 크기 조절(1440×900): 손잡이 끌기 · 새로고침 유지 · 두 번 눌러 기본 · 열 경계 끌기
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage()
  await page.goto(`${BASE}/monitor`)
  await page.evaluate(() => {
    for (const k of Object.keys(localStorage)) if (k.startsWith('fmc-web.monitor.')) localStorage.removeItem(k)
  })
  await page.reload()
  await page.waitForSelector('[data-testid=diagram-resize]')
  await settle(page)
  const stageH = () => page.evaluate(() => Math.round(document.querySelector('[data-testid=equipment-diagram] .stage').getBoundingClientRect().height))
  const colW = () => page.evaluate(() => [...document.querySelectorAll('.grid > .panel')].map((e) => Math.round(e.getBoundingClientRect().width)))
  const h0 = await stageH()
  const grip = await page.locator('[data-testid=diagram-resize]').boundingBox()
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2)
  await page.mouse.down()
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2 - 100, { steps: 8 })
  await page.mouse.up()
  await settle(page)
  const h1 = await stageH()
  await page.reload()
  await page.waitForSelector('[data-testid=diagram-resize]')
  await settle(page)
  const h2 = await stageH()
  await page.locator('[data-testid=diagram-resize]').focus()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await settle(page)
  const h3 = await stageH()
  await page.locator('[data-testid=diagram-resize]').dblclick()
  await settle(page)
  const h4 = await stageH()
  const c0 = await colW()
  const split = await page.locator('[data-testid=col-split-right]').boundingBox()
  await page.mouse.move(split.x + split.width / 2, split.y + 200)
  await page.mouse.down()
  await page.mouse.move(split.x + split.width / 2 + 120, split.y + 200, { steps: 8 })
  await page.mouse.up()
  await settle(page)
  const c1 = await colW()
  const m1 = await measure(page)
  await page.locator('.panel.center').screenshot({ path: resolve(outDir, 'W1-P3-06_P_resized_right_panel.png'), animations: 'disabled' })
  const splitL = await page.locator('[data-testid=col-split-left]').boundingBox()
  await page.mouse.move(splitL.x + splitL.width / 2, splitL.y + 200)
  await page.mouse.down()
  await page.mouse.move(splitL.x + splitL.width / 2 - 80, splitL.y + 200, { steps: 8 })
  await page.mouse.up()
  await settle(page)
  const c2 = await colW()
  const grip2 = await page.locator('[data-testid=diagram-resize]').boundingBox()
  await page.mouse.move(grip2.x + grip2.width / 2, grip2.y + grip2.height / 2)
  await page.mouse.down()
  await page.mouse.move(grip2.x + grip2.width / 2, grip2.y + grip2.height / 2 + 160, { steps: 8 })
  await page.mouse.up()
  await settle(page)
  const m2 = await measure(page)
  await page.screenshot({ path: resolve(outDir, 'W1-P3-06_P_resized_full.png'), animations: 'disabled' })
  result.resize = {
    drag_up_100: [h0, h1],
    kept_after_reload: h2,
    arrow_down_x2: h3,
    dblclick_reset: h4,
    right_split_drag_120: [c0, c1],
    left_split_drag_minus80: c2,
    after_right_split: { stage: m1.stage, tagTag: m1.tagTag.length, outside: m1.outside.length, coverArea: m1.coverArea, maxLeader: m1.maxLeader, listMode: m1.listMode },
    enlarged: { stage: m2.stage, tagTag: m2.tagTag.length, outside: m2.outside.length, coverArea: m2.coverArea, maxLeader: m2.maxLeader, listMode: m2.listMode },
  }
  const okResize = h1 < h0 && h2 === h1 && h3 > h2 && h4 === h0 && c1[2] < c0[2] && c1[1] > c0[1] && c2[0] < c1[0] && m2.stage[1] > m1.stage[1] && !m1.tagTag.length && !m2.tagTag.length
  if (!okResize) fail++
  console.log(`${okResize ? 'ok  ' : 'FAIL'} 크기 조절: 그림 높이 ${h0}→끌기 ${h1}→새로고침 ${h2}→↓2번 ${h3}→두 번 누름 ${h4} · 열 폭 ${c0}→오른쪽 경계 ${c1}→왼쪽 경계 ${c2} · 키운 그림 ${m2.stage.join('×')} 겹침 ${m2.tagTag.length}`)
  await ctx.close()
} finally {
  await browser.close()
}
writeFileSync(resolve(outDir, 'W1-P3-06_P_layout_check.json'), JSON.stringify(result, null, 2))
console.log(fail ? `실패 ${fail}건` : '모두 통과')
process.exit(fail ? 1 : 0)
