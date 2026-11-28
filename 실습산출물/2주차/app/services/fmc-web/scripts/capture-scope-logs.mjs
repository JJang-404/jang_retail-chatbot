/**
 * W1-P3-06 T 캡처 — 로그 내역(SCR-06) · 이력(SCR-04) · 전체 알람 패널(SCR-01)을 좁은 칸(453)과 넓은 창(1440)에서.
 *   `node scripts/capture-scope-logs.mjs [--base http://127.0.0.1:5184]`
 * 띄워 둔 목업 서버(VITE_MOCK=true, 기본 5184)를 쓴다 — 이 스크립트는 서버를 띄우거나 끄지 않는다.
 * 이상 주입(EQP-03 A07 + LINK 끊김, EQP-05 장비 PC 끊김)을 넣은 상태에서 찍는다 — 전체 알람 패널·알람 로그 줄이 보이게.
 * 결과: ../../../P4_개발/screens/W1-P3-06_T_{alarmboard,history,logs}_{453,1440}.png
 */
import { mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '../../../../P4_개발/screens')
const args = process.argv.slice(2)
const base = args.includes('--base') ? args[args.indexOf('--base') + 1] : 'http://127.0.0.1:5184'

const WIDTHS = [
  { w: 453, h: 900 },
  { w: 1440, h: 900 },
]
const FAULTS = [
  ['EQP-03', ['A07', 'path:LINK']],
  ['EQP-05', ['path:PC']],
]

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
  await page.waitForFunction(() => document.querySelectorAll('[data-testid=demo-injected-item]').length >= 3, null, { timeout: 10_000 })
  // 값 이상(A07)은 서서히 커진다(§R) — 알람이 날 때까지 몇 주기 기다린다
  await page.waitForTimeout(2_000)
}

mkdirSync(outDir, { recursive: true })
const browser = await chromium.launch().catch(() => chromium.launch({ channel: 'chrome' }))
const shots = []
try {
  for (const { w, h } of WIDTHS) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, reducedMotion: 'reduce' })
    const page = await ctx.newPage()
    await page.goto(`${base}/monitor`)
    await page.evaluate(() => {
      for (const k of Object.keys(localStorage)) if (k.startsWith('fmc-web.')) localStorage.removeItem(k)
    })
    await page.reload()
    await page.waitForSelector('[data-testid=demo-bar]')
    await injectFaults(page)
    for (const [name, nav, ready] of [
      ['alarmboard', 'nav-monitor', '[data-testid=alarm-board]'],
      ['history', 'nav-history', '[data-testid=history-table]'],
      ['logs', 'nav-logs', '[data-testid=logs-table]'],
    ]) {
      await page.locator(`[data-testid=${nav}]`).click()
      await page.waitForSelector(ready)
      await page.waitForTimeout(900)
      await page.evaluate(() => window.scrollTo(0, 0))
      const file = resolve(outDir, `W1-P3-06_T_${name}_${w}.png`)
      await page.screenshot({ path: file, fullPage: true, animations: 'disabled' })
      shots.push(file)
    }
    await ctx.close()
  }
} finally {
  await browser.close()
}
console.log(shots.join('\n'))
