/**
 * 끊김·지연 색 정적 검사 — `npm run check:colors` (FMC-F008-AC1 "끊김은 네이비(파랑) 계열 점멸, 회색·흰색 0건")
 *
 * 검사 1 — 끊김·지연 색에 무채색 0건(바꾸지 않음)
 *   1) src/styles/comm.css 의 모든 색 값(#hex·rgb()·흰색 이름) — 이 파일은 끊김·지연 전용이라 무채색이 하나도 없어야 한다
 *   2) src 아래 .vue·.css 에서 data-state="comm"/"delayed" 를 고르는 CSS 규칙 블록 안의 색 값
 *   판정: 무채색 = max(R,G,B) − min(R,G,B) ≤ 24 (회색·흰색·검정). 'white'·'gray'·'grey'·'silver'·'black' 이름도 실패.
 * 검사 2 — 끊김·지연 색은 네이비 계열(2026-11-28 색 개정 3: 청록 → 사용자 지정 팔레트 #516C8D·#304163·#28385E)
 *   검사 1의 색 값이 모두 색상(hue) 205°~235°, 채도(HSL) > 0.15(네이비는 저채도라 0.4 기준을 쓰지 않는다) 여야 한다.
 * 검사 3 — src 전체에 주황·황색(15°~70°)·보라(260°~330°) 색 0건(채도 > 0.4)
 *   src 아래 .vue·.css·.ts·.json 과 index.html 의 #hex·rgb()·hsl() 값(주석 포함 전체 글자),
 *   CSS(스타일 블록·.css)와 SVG 속성(fill·stroke·color=)의 색 이름(orange·gold·yellow·purple 등).
 *   목업 JSON의 'Gold'(데이터 층 이름)는 색이 아니라 CSS·속성 문맥에서만 이름을 본다.
 * 실제 화면 계산 색 검사는 scripts/capture.mjs(SCR-0n.commcheck.json)가 따로 한다.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const src = join(root, 'src')
const HEX = /#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b/g
const RGB = /rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)/g
const HSL = /hsla?\(\s*(-?[\d.]+)(?:deg)?[ ,]+([\d.]+)%[ ,]+([\d.]+)%/g
const NAMES = /\b(white|gray|grey|silver|black|gainsboro|whitesmoke)\b/gi
// 주황·황색·갈색·보라 계열 CSS 색 이름
const WARM_PURPLE_NAMES =
  /\b(orange|darkorange|orangered|gold|goldenrod|darkgoldenrod|palegoldenrod|yellow|lightyellow|yellowgreen|greenyellow|coral|lightcoral|tomato|peru|chocolate|sienna|saddlebrown|brown|sandybrown|burlywood|tan|moccasin|peachpuff|wheat|khaki|darkkhaki|navajowhite|bisque|blanchedalmond|papayawhip|cornsilk|lemonchiffon|oldlace|linen|seashell|floralwhite|antiquewhite|purple|violet|darkviolet|blueviolet|mediumpurple|rebeccapurple|orchid|darkorchid|mediumorchid|plum|thistle|magenta|fuchsia|darkmagenta|indigo|lavender|amber)\b/gi
const FORBIDDEN = [
  { name: '주황·황색', from: 15, to: 70 },
  { name: '보라', from: 260, to: 330 },
]
const NAVY = { from: 205, to: 235 }

const toRgb = (h) => (h.length === 3 ? [...h].map((c) => parseInt(c + c, 16)) : [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)))
const achro = ([r, g, b]) => Math.max(r, g, b) - Math.min(r, g, b) <= 24
/** RGB → [색상°, HSL 채도 0~1] */
function hueSat([r, g, b]) {
  const [R, G, B] = [r / 255, g / 255, b / 255]
  const max = Math.max(R, G, B), min = Math.min(R, G, B), d = max - min, l = (max + min) / 2
  if (d === 0) return [0, 0]
  const s = d / (1 - Math.abs(2 * l - 1))
  let h = max === R ? ((G - B) / d) % 6 : max === G ? (B - R) / d + 2 : (R - G) / d + 4
  h *= 60
  if (h < 0) h += 360
  return [h, s]
}
const fmtHs = (rgb) => { const [h, s] = hueSat(rgb); return `색상 ${h.toFixed(0)}° 채도 ${s.toFixed(2)}` }

function colorsIn(text) {
  const out = []
  for (const m of text.matchAll(HEX)) out.push({ v: m[0], rgb: toRgb(m[1]) })
  for (const m of text.matchAll(RGB)) out.push({ v: m[0], rgb: [m[1], m[2], m[3]].map(Number) })
  for (const m of text.matchAll(NAMES)) out.push({ v: m[0], rgb: [0, 0, 0] })
  return out
}
const stripComments = (t) => t.replace(/\/\*[\s\S]*?\*\//g, '')

function walk(d) {
  return readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]))
}
const styleOf = (f, text) =>
  [...text.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join('\n') || (f.endsWith('.css') ? text : '')

// ── 검사 1·2: 끊김·지연 색 ──────────────────────────────────────
const rows = []
const commCss = stripComments(readFileSync(join(src, 'styles/comm.css'), 'utf8'))
for (const c of colorsIn(commCss)) rows.push({ file: 'src/styles/comm.css', where: '파일 전체', ...c })
for (const f of walk(src).filter((f) => /\.(vue|css)$/.test(f) && !f.endsWith('comm.css'))) {
  const text = readFileSync(f, 'utf8')
  for (const m of stripComments(styleOf(f, text)).matchAll(/([^{}]+)\{([^}]*)\}/g)) {
    if (/data-state=['"]?(comm|delayed)/.test(m[1]) || /\.comm\b/.test(m[1])) {
      for (const c of colorsIn(m[2])) rows.push({ file: relative(root, f), where: m[1].trim(), ...c })
    }
  }
}
const bad = rows.filter((r) => achro(r.rgb))
const notNavy = rows.filter((r) => {
  if (achro(r.rgb)) return false // 검사 1에서 이미 실패
  const [h, s] = hueSat(r.rgb)
  return !(h >= NAVY.from && h <= NAVY.to && s > 0.15)
})
console.log(`[검사 1·2] 끊김·지연 색 값 ${rows.length}개 (comm.css ${rows.filter((r) => r.file.endsWith('comm.css')).length}개)`)
for (const r of rows) {
  const flag = achro(r.rgb) ? 'FAIL(무채색)' : notNavy.includes(r) ? 'FAIL(네이비 아님)' : 'ok'
  console.log(`  ${flag.padEnd(4)} ${r.file} [${r.where}] ${r.v} → rgb(${r.rgb.join(',')}) ${fmtHs(r.rgb)}`)
}
console.log(bad.length ? `FAIL: 무채색 ${bad.length}건` : 'PASS: 끊김·지연 색에 회색·흰색·검정 0건')
console.log(notNavy.length ? `FAIL: 네이비(${NAVY.from}°~${NAVY.to}°) 아닌 색 ${notNavy.length}건` : `PASS: 끊김·지연 색 모두 네이비 계열(${NAVY.from}°~${NAVY.to}°)`)

// ── 검사 3: src 전체 주황·황색·보라 0건 ──────────────────────────
const scanFiles = [...walk(src).filter((f) => /\.(vue|css|ts|json)$/.test(f)), join(root, 'index.html')]
const warm = []
let scanned = 0
for (const f of scanFiles) {
  const text = readFileSync(f, 'utf8')
  const vals = []
  for (const m of text.matchAll(HEX)) vals.push({ v: m[0], rgb: toRgb(m[1]) })
  for (const m of text.matchAll(RGB)) vals.push({ v: m[0], rgb: [m[1], m[2], m[3]].map(Number) })
  for (const m of text.matchAll(HSL)) {
    const h = ((Number(m[1]) % 360) + 360) % 360
    vals.push({ v: m[0], hs: [h, Number(m[2]) / 100] })
  }
  scanned += vals.length
  for (const c of vals) {
    const [h, s] = c.hs ?? hueSat(c.rgb)
    const hit = FORBIDDEN.find((r) => h >= r.from && h < r.to && s > 0.4)
    if (hit) warm.push({ file: relative(root, f), v: c.v, why: `${hit.name} 색상 ${h.toFixed(0)}° 채도 ${s.toFixed(2)}` })
  }
  // 색 이름: CSS 문맥(스타일 블록·.css)과 SVG·style 속성만
  const css = styleOf(f, text)
  for (const m of css.matchAll(WARM_PURPLE_NAMES)) warm.push({ file: relative(root, f), v: m[0], why: 'CSS 색 이름' })
  if (f.endsWith('.vue') || f.endsWith('.html')) {
    const tpl = text.replace(/<style[^>]*>[\s\S]*?<\/style>/g, '')
    for (const m of tpl.matchAll(/(?:fill|stroke|color|style)\s*=\s*["']([^"']*)["']/g)) {
      for (const n of m[1].matchAll(WARM_PURPLE_NAMES)) warm.push({ file: relative(root, f), v: n[0], why: '속성 색 이름' })
    }
  }
}
console.log(`[검사 3] src 전체 파일 ${scanFiles.length}개 · 색 값 ${scanned}개 중 주황·황색(15°~70°)·보라(260°~330°) ${warm.length}건`)
for (const w of warm) console.log(`  FAIL ${w.file} ${w.v} (${w.why})`)
console.log(warm.length ? `FAIL: 주황·황색·보라 ${warm.length}건` : 'PASS: 주황·황색·보라 색 0건')

process.exit(bad.length || notNavy.length || warm.length ? 1 : 0)
