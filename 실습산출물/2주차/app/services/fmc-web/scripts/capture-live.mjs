/**
 * 실연동 캡처 — `npm run capture:live` (W1-P4-05 [검증] "실연동 모드에서 S1 질문 1회 → 토큰 스트림·출처 표시를 Playwright로 1장")
 * 구성 참고: scripts/capture.mjs(목업 캡처, 리테일 web/scripts/capture.mjs 복사본)
 *
 * 전제: api-gateway 가 FMC_API_TARGET(기본 http://localhost:18080)에서 돌고, 그 뒤 chat-service·fmc-agent·fmc-data·retrieval-service 가 떠 있다.
 * 1) Vite dev 서버를 실제 모드(VITE_MOCK=false, 포트 5183)로 띄운다 — /api 는 vite.config.ts 프록시로 게이트웨이에 간다.
 *    포트는 게이트웨이 CORS 허용 출처(CORS_ALLOWED_ORIGINS, 기본 http://localhost:5183)와 같아야 한다:
 *    프록시(changeOrigin)는 Host 만 바꾸고 브라우저의 Origin 은 그대로 두므로, POST 는 다른 출처로 보여 허용 목록에 없으면 403(W1-P4-05 실측).
 * 2) /monitor 를 열어 폴링 간격을 잰다(/api/fmc/equipment 요청 시각, 기본 35초 관찰).
 * 3) /chat 에서 S1 질문을 보내고 첫 글자(브라우저 기준)·done 까지 시간을 잰 뒤, 첫 출처 칩을 펼쳐 1장 저장.
 * 4) 끊김·지연 표시(data-state)와 그 안 요소의 계산 색에 무채색이 있으면 실패(capture.mjs 와 같은 검사).
 * 결과: <OUT>/W1-P4-05_S1_live.png, W1-P4-05_monitor_live.png, W1-P4-05_live.json
 */
import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const here = dirname(fileURLToPath(import.meta.url))
const webDir = resolve(here, '..')
const outDir = process.env.CAPTURE_OUT_DIR ? resolve(process.env.CAPTURE_OUT_DIR) : resolve(webDir, '../../../P4_개발/screens')
const PORT = Number(process.env.LIVE_PORT ?? 5183)
const BASE = `http://localhost:${PORT}`
const QUESTION = process.env.LIVE_QUESTION ?? '3번 설비 데이터가 안 와요'
const POLL_OBSERVE_MS = Number(process.env.POLL_OBSERVE_MS ?? 35_000)

async function isUp() {
  try {
    return (await fetch(BASE)).ok
  } catch {
    return false
  }
}

async function startServer() {
  if (await isUp()) throw new Error(`포트 ${PORT}가 이미 쓰이고 있습니다(실제 모드 서버인지 알 수 없음)`)
  const proc = spawn('npx', ['vite', '--port', String(PORT), '--strictPort'], {
    cwd: webDir,
    env: { ...process.env, VITE_MOCK: 'false' },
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

/** capture.mjs 와 같은 무채색 검사(R·G·B 최대-최소 ≤ 24, 투명 제외) */
async function commCheck(page) {
  return page.evaluate(() => {
    const parse = (v) => {
      const m = /rgba?\(([^)]+)\)/.exec(v)
      if (!m) return null
      const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number)
      if (p.length === 4 && p[3] === 0) return null
      return p.slice(0, 3)
    }
    const bad = []
    let n = 0
    for (const root of document.querySelectorAll('[data-state="comm"],[data-state="delayed"]')) {
      for (const el of [root, ...root.querySelectorAll('*')]) {
        const cs = getComputedStyle(el)
        for (const prop of ['color', 'background-color', 'border-top-color']) {
          const c = parse(cs.getPropertyValue(prop))
          if (!c) continue
          if (prop === 'border-top-color' && cs.borderTopWidth === '0px') continue
          n++
          if (Math.max(...c) - Math.min(...c) <= 24) bad.push({ testid: el.closest('[data-testid]')?.getAttribute('data-testid'), prop, value: cs.getPropertyValue(prop) })
        }
      }
    }
    return { regions: document.querySelectorAll('[data-state="comm"],[data-state="delayed"]').length, checked: n, bad }
  })
}

const server = await startServer()
mkdirSync(outDir, { recursive: true })
const result = { question: QUESTION, base: BASE, api_target: process.env.FMC_API_TARGET ?? 'http://localhost:18080' }
let browser
try {
  try {
    browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {})
  } catch {
    browser = await chromium.launch({ channel: 'chrome' })
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const consoleErrors = []
  page.on('console', (m) => m.type() === 'error' && consoleErrors.push(m.text()))

  // ── 모니터링: 폴링 간격 측정 ─────────────────────────
  const eqReq = []
  page.on('request', (r) => r.url().endsWith('/api/fmc/equipment') && eqReq.push(Date.now()))
  await page.goto(`${BASE}/monitor`)
  await page.waitForSelector('[data-testid=live-status]', { timeout: 20_000 })
  await page.waitForTimeout(POLL_OBSERVE_MS)
  const gaps = eqReq.slice(1).map((t, i) => t - eqReq[i])
  result.monitor = {
    equipment_requests: eqReq.length,
    poll_gaps_ms: gaps,
    max_gap_ms: gaps.length ? Math.max(...gaps) : null,
    api_mode: await page.textContent('[data-testid=api-mode]'),
    live_status: (await page.textContent('[data-testid=live-status]'))?.replace(/\s+/g, ' ').trim(),
    rows: await page.$$eval('[data-testid=equipment-card]', (els) => els.map((e) => e.textContent.replace(/\s+/g, ' ').trim())),
    commcheck: await commCheck(page),
  }
  await page.screenshot({ path: resolve(outDir, 'W1-P4-05_monitor_live.png'), animations: 'disabled' })

  // ── 질문 창: S1 1회 ────────────────────────────────
  await page.goto(`${BASE}/chat`)
  await page.fill('[data-testid=chat-input]', QUESTION)
  const t0 = Date.now()
  await page.click('[data-testid=chat-send]')
  // 첫 글자 또는 오류가 보일 때까지(오류면 아래 검사에서 실패)
  await page.waitForFunction(
    () => (document.querySelector('[data-testid=msg-assistant] .text')?.textContent ?? '').replace('▍', '').trim().length > 0 || !!document.querySelector('[data-testid=chat-error]'),
    null,
    { timeout: 180_000, polling: 50 },
  )
  result.browser_first_token_ms = Date.now() - t0
  await page.waitForFunction(() => !document.querySelector('[data-testid=stream-cursor]'), null, { timeout: 180_000 })
  result.browser_total_ms = Date.now() - t0
  const chips = await page.$$('[data-testid=citation-chip]')
  if (chips[0]) await chips[0].click()
  result.chat = await page.evaluate(() => {
    const t = (s) => document.querySelector(s)?.textContent?.replace(/\s+/g, ' ').trim() ?? null
    return {
      answer: t('[data-testid=msg-assistant] .text'),
      meta: t('[data-testid=msg-assistant] .who'),
      agent_chips: [...document.querySelectorAll('[data-testid=agent-chip]')].map((e) => `${e.textContent.trim()}:${e.getAttribute('data-agent-state')}`),
      citation_chips: [...document.querySelectorAll('[data-testid=citation-chip]')].map((e) => e.textContent.replace(/\s+/g, ' ').trim()),
      snippet: t('[data-testid=citation-snippet]'),
      sse_counts: Object.fromEntries([...document.querySelectorAll('[data-testid=sse-counts] tr')].map((r) => [r.cells[0].textContent.trim(), Number(r.cells[1].textContent)])),
      error: t('[data-testid=chat-error]'),
    }
  })
  await page.screenshot({ path: resolve(outDir, 'W1-P4-05_S1_live.png'), animations: 'disabled' })
  result.console_errors = consoleErrors
  const ok =
    result.chat.sse_counts.token > 0 &&
    result.chat.sse_counts.done === 1 &&
    result.chat.citation_chips.length > 0 &&
    !result.chat.error &&
    result.monitor.max_gap_ms !== null &&
    result.monitor.max_gap_ms <= 15_000 &&
    result.monitor.commcheck.bad.length === 0
  result.pass = ok
  writeFileSync(resolve(outDir, 'W1-P4-05_live.json'), JSON.stringify(result, null, 2) + '\n')
  console.log(JSON.stringify(result, null, 2))
  console.log(ok ? 'PASS: 실연동 S1 토큰·출처 표시, 폴링 ≤15초, 끊김 색 무채색 0건' : 'FAIL')
  process.exitCode = ok ? 0 : 1
} finally {
  await browser?.close()
  server?.kill()
}
