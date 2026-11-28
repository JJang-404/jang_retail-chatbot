/**
 * 그래프 좌표 계산(순수 함수) — 직접 그리는 SVG(라이브러리 없음, app/VERSIONS.md fmc-web 절).
 * 화면 픽셀 = SVG 좌표(viewBox 0 0 w h, 크기는 ResizeObserver로 잰 실제 너비) → 글자가 늘거나 줄지 않는다(축 글자 13px 이상).
 *   trendModel : 웨이퍼 요약값 추세 + 기준선 평균선 + ±3σ 띠 + 이탈 점 + 정상 구간 겹쳐 보기(FMC-F008-AC4)
 *   traceModel : 웨이퍼 안 trace + Step 구간 + 제외·보정 점과 사유(FMC-F010-AC4)
 *   resultSeries: SQL 결과 → 숫자 열마다 작은 그래프(시각 열이 있으면 시간 축)
 */
import type { SqlResult, Trace, TracePoint, Trend, TrendPoint } from '@/api/types'

export interface Box { w: number; h: number; left?: number; right?: number; top?: number; bottom?: number }
export interface Tick { pos: number; label: string }

export function linear(d0: number, d1: number, r0: number, r1: number) {
  const span = d1 - d0 || 1
  return (v: number) => r0 + ((v - d0) / span) * (r1 - r0)
}

/** 보기 좋은 눈금(1·2·5 × 10^n) */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return []
  if (min === max) return [min]
  const raw = (max - min) / Math.max(1, count)
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  const out: number[] = []
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)))
  return out
}

export function fmtNum(v: number): string {
  const a = Math.abs(v)
  if (a >= 1000) return v.toFixed(0)
  if (a >= 100) return v.toFixed(1)
  if (a >= 10) return v.toFixed(2)
  return v.toFixed(3)
}

/** ISO → 'HH:MM'(KST) */
export function hhmm(iso: string, sec = false): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', ...(sec ? { second: '2-digit' } : {}), hour12: false, timeZone: 'Asia/Seoul' })
}

function frame(b: Box) {
  const left = b.left ?? 64, right = b.right ?? 16, top = b.top ?? 12, bottom = b.bottom ?? 30
  return { x0: left, x1: Math.max(left + 10, b.w - right), y0: top, y1: Math.max(top + 10, b.h - bottom) }
}

/** 선 경로. gap(점 사이 x 간격 기준)을 넘으면 선을 끊는다(제외 구간·끊김 구간을 이어 그리지 않음) */
function pathOf(pts: { x: number; y: number }[], gap = Infinity): string {
  return pts.map((p, i) => `${i === 0 || p.x - pts[i - 1]!.x > gap ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join('')
}

export interface TrendModel {
  plot: ReturnType<typeof frame>
  yTicks: Tick[]
  xTicks: Tick[]
  /** 점별 ucl·lcl 을 잇는 띠(다각형 경로). 빈 구간(시간 간격)에서 끊는다 — 세정 후 매수 톱니를 따라 휜다 */
  band: string
  /** 점별 기대값 선·한계선(점선) */
  expected: string
  ucl: string
  lcl: string
  /** 마지막 점의 기대값·ucl·lcl y(오른쪽 끝 글자 자리) */
  meanY: number
  uclY: number
  lclY: number
  last: { expected: number; ucl: number; lcl: number } | null
  line: string
  overlay: string
  points: (TrendPoint & { value: number; x: number; y: number; title: string })[]
  flagged: number
}

/** 시각 간격이 중앙값의 2.5배를 넘으면 그 앞에서 끊는다(끊김·정지 구간을 선으로 잇지 않음). breaks[i] = i 앞에서 끊음 */
export function timeBreaks(tsList: string[]): boolean[] {
  const t = tsList.map((x) => Date.parse(x))
  const d = t.slice(1).map((v, i) => v - t[i]!).filter((v) => Number.isFinite(v) && v > 0).sort((a, b) => a - b)
  const lim = d.length ? d[Math.floor(d.length / 2)]! * 2.5 : Infinity
  return t.map((v, i) => i > 0 && (!Number.isFinite(v - t[i - 1]!) || v - t[i - 1]! > lim))
}

/** (x, y|null) 열 → 경로. y 가 null 이거나 brk 면 선을 끊는다 */
function segPath(pts: { x: number; y: number | null; brk?: boolean }[]): string {
  let out = ''
  let pen = false
  for (const p of pts) {
    if (p.y === null || !Number.isFinite(p.y)) {
      pen = false
      continue
    }
    out += `${pen && !p.brk ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`
    pen = true
  }
  return out
}

/**
 * shown: 그리는 웨이퍼(최근 N매), overlay: 같은 장비 정상 구간(직전 N매)을 같은 x 자리(오른쪽 맞춤)에 겹친다(없으면 빈 선).
 * x = 점 순서(웨이퍼 1매 = 1칸). 값 없는 점(진행 중 웨이퍼)·시각 빈 구간·세정(세정 후 매수 감소)에서는 선·띠를 끊는다.
 * 띠 = 점별 [lcl, ucl](fmc-data 0.2.0 — 정상 값이 세정 후 매수에 따라 톱니처럼 움직임). 이탈 점 = flagged(서버 판정 그대로, 화면은 판정하지 않음).
 */
export function trendModel(t: Trend, box: Box, overlay: TrendPoint[] = [], ruleLabel: (r: string | null) => string = (r) => r ?? ''): TrendModel {
  const plot = frame(box)
  const shown = t.points
  const n = Math.max(shown.length, overlay.length, 2)
  const fin = (v: number | null | undefined): v is number => typeof v === 'number' && Number.isFinite(v)
  const vals = [
    ...shown.flatMap((p) => [p.value, p.ucl, p.lcl]),
    ...overlay.map((p) => p.value),
    ...(shown.length ? [] : [t.baseline.ucl, t.baseline.lcl]),
  ].filter(fin)
  let lo = vals.length ? Math.min(...vals) : 0, hi = vals.length ? Math.max(...vals) : 1
  const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.01 || 1
  lo -= pad
  hi += pad
  const x = linear(0, n - 1, plot.x0 + 6, plot.x1 - 6)
  const y = linear(lo, hi, plot.y1, plot.y0)
  // 오른쪽 끝을 맞춘다(최근 웨이퍼가 항상 오른쪽 끝)
  const off = n - shown.length
  // 세정(세정 후 매수가 줄어듦)에서도 끊는다 — 톱니가 떨어지는 세로선은 측정값이 아니다
  const cleanBreaks = (ps: TrendPoint[]) => ps.map((p, i) => i > 0 && p.wafers_since_clean != null && ps[i - 1]!.wafers_since_clean != null && p.wafers_since_clean < ps[i - 1]!.wafers_since_clean!)
  const tb = timeBreaks(shown.map((p) => p.ts))
  const cb = cleanBreaks(shown)
  const brk = tb.map((v, i) => v || cb[i]!)
  const xs = shown.map((_, i) => x(i + off))
  const points = shown
    .map((p, i) => ({ p, i }))
    .filter((o): o is { p: TrendPoint & { value: number }; i: number } => fin(o.p.value))
    .map(({ p, i }) => ({
      ...p,
      x: xs[i]!,
      y: y(p.value),
      title: `${p.wafer_id} · ${hhmm(p.ts, true)} · ${fmtNum(p.value)} ${t.unit} · 기대 ${fmtNum(p.expected)}${p.flagged ? ` · 이탈(${ruleLabel(p.rule)})` : ''}`,
    }))
  // 띠: 구간(끊김 사이)마다 위 경계 →, 아래 경계 ← 로 닫힌 다각형
  const segs: number[][] = []
  shown.forEach((p, i) => {
    if (!fin(p.ucl) || !fin(p.lcl)) return
    if (!segs.length || brk[i] || !fin(shown[i - 1]?.ucl)) segs.push([])
    segs.at(-1)!.push(i)
  })
  const band = segs
    .map((sg) => {
      if (sg.length === 1) {
        const i = sg[0]!
        return `M${(xs[i]! - 3).toFixed(1)},${y(shown[i]!.ucl).toFixed(1)}H${(xs[i]! + 3).toFixed(1)}V${y(shown[i]!.lcl).toFixed(1)}H${(xs[i]! - 3).toFixed(1)}Z`
      }
      const up = sg.map((i, k) => `${k ? 'L' : 'M'}${xs[i]!.toFixed(1)},${y(shown[i]!.ucl).toFixed(1)}`).join('')
      const dn = [...sg].reverse().map((i) => `L${xs[i]!.toFixed(1)},${y(shown[i]!.lcl).toFixed(1)}`).join('')
      return `${up}${dn}Z`
    })
    .join('')
  const lineOf = (f: (p: TrendPoint) => number | null) => segPath(shown.map((p, i) => ({ x: xs[i]!, y: fin(f(p)) ? y(f(p) as number) : null, brk: brk[i] })))
  const ovOff = n - overlay.length
  const ovCb = cleanBreaks(overlay)
  const ovBrk = timeBreaks(overlay.map((p) => p.ts)).map((v, i) => v || ovCb[i]!)
  const lastP = [...shown].reverse().find((p) => fin(p.ucl) && fin(p.lcl))
  const last = lastP ? { expected: lastP.expected, ucl: lastP.ucl, lcl: lastP.lcl } : shown.length ? null : { expected: t.baseline.mean, ucl: t.baseline.ucl, lcl: t.baseline.lcl }
  // 시각 눈금 수: 칸이 좁으면 줄인다(글자 '11:05' 13px ≈ 38px — 56px마다 1개, 2~6개). 칸 크기 조절로 좁혀도 눈금 글자가 겹치지 않게(W1-P3-06 S)
  const step = Math.max(1, Math.ceil(n / Math.min(6, Math.max(2, Math.floor((plot.x1 - plot.x0) / 56)))))
  const xTicks: Tick[] = []
  for (let i = shown.length - 1; i >= 0; i -= step) xTicks.unshift({ pos: xs[i]!, label: hhmm(shown[i]!.ts) })
  return {
    plot,
    yTicks: niceTicks(lo, hi, 4).map((v) => ({ pos: y(v), label: fmtNum(v) })),
    xTicks,
    band,
    expected: lineOf((p) => p.expected),
    ucl: lineOf((p) => p.ucl),
    lcl: lineOf((p) => p.lcl),
    meanY: y(last?.expected ?? t.baseline.mean),
    uclY: y(last?.ucl ?? t.baseline.ucl),
    lclY: y(last?.lcl ?? t.baseline.lcl),
    last,
    line: lineOf((p) => p.value),
    // 겹쳐 보기는 '정상 구간'만 — 적색 점이나 자기 띠(lcl~ucl) 밖 점(지난 주입·이상)은 빼고 그 자리에서 선을 끊는다
    overlay: segPath(overlay.map((p, i) => ({ x: x(i + ovOff), y: fin(p.value) && !p.flagged && !(p.value > p.ucl || p.value < p.lcl) ? y(p.value) : null, brk: ovBrk[i] }))),
    points,
    flagged: points.filter((p) => p.flagged).length,
  }
}

/** 점 간격 중앙값의 2.5배 — 이보다 멀면 빠진 점이 있는 것으로 보고 선을 끊는다 */
export function gapPx(xs: number[]): number {
  const d = xs.slice(1).map((v, i) => v - xs[i]!).filter((v) => v > 0).sort((a, b) => a - b)
  return d.length ? d[Math.floor(d.length / 2)]! * 2.5 : Infinity
}

export interface TraceModel {
  plot: ReturnType<typeof frame>
  yTicks: Tick[]
  xTicks: Tick[]
  steps: { x: number; w: number; label: string; odd: boolean }[]
  line: string
  kept: { x: number; y: number; title: string }[]
  excluded: { x: number; y: number; title: string; reason: string }[]
  filled: { x: number; y: number; title: string; reason: string }[]
  counts: Record<TracePoint['status'], number>
}

/** Step 이 바뀌거나 시각 간격이 중앙값의 2.5배를 넘으면 선을 끊는다(Step 사이 값 차이를 가짜 오르막·스파이크로 잇지 않음) */
function tracePath(pts: { x: number; y: number; step: string }[]): string {
  const gap = gapPx(pts.map((p) => p.x))
  return pts.map((p, i) => `${i === 0 || p.step !== pts[i - 1]!.step || p.x - pts[i - 1]!.x > gap ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join('')
}

/**
 * trace: 남긴 점은 선, 제외 점(×)·보간 점(□)은 따로. 제외 점 중 값이 없는 것(결측 제외)은 축 아래 줄에 표시.
 * 점은 시각(ts)순으로 x 에 놓는다. markers=false(전처리 보기)면 제외 점은 그리지도, y 범위에 넣지도 않는다 —
 * 전처리 보기에서 꺼진 RF(0 V) 같은 제외 값이 축을 늘려 남긴 값이 납작해지지 않게.
 * Step 바탕 띠는 다음 Step 시작까지 이어 그린다(실제 end_ts 는 그 Step 마지막 샘플 시각).
 */
export function traceModel(tr: Trace, box: Box, opts: { markers?: boolean } = {}): TraceModel {
  const markers = opts.markers ?? true
  const plot = frame(box)
  const all = [...tr.points].filter((p) => Number.isFinite(Date.parse(p.ts))).sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts))
  const pts = markers ? all : all.filter((p) => p.status !== 'excluded')
  const tsAll = [...tr.steps.flatMap((s) => [Date.parse(s.start_ts), Date.parse(s.end_ts)]), ...all.map((p) => Date.parse(p.ts))].filter(Number.isFinite)
  const t0 = tsAll.length ? Math.min(...tsAll) : 0
  const t1 = tsAll.length ? Math.max(...tsAll) : 1000
  const sec = (iso: string) => (Date.parse(iso) - t0) / 1000
  const span = Math.max(1, (t1 - t0) / 1000)
  const vals = pts.map((p) => p.value).filter((v): v is number => v !== null && Number.isFinite(v))
  let lo = Math.min(...vals), hi = Math.max(...vals)
  if (!vals.length) [lo, hi] = [0, 1]
  const pad = (hi - lo) * 0.06 || Math.abs(hi) * 0.01 || 1
  lo -= pad
  hi += pad
  const x = linear(0, span, plot.x0, plot.x1)
  const y = linear(lo, hi, plot.y1, plot.y0)
  const lab = (p: TracePoint) => `${hhmm(p.ts, true)} · ${p.step_id} · ${p.value === null ? '값 없음' : `${fmtNum(p.value)} ${tr.unit}`}`
  const keptPts = all.filter((p) => p.status !== 'excluded' && p.value !== null)
  const counts = { kept: 0, excluded: 0, filled: 0 }
  for (const p of tr.points) counts[p.status]++
  const stepEnd = (i: number) => (tr.steps[i + 1] ? sec(tr.steps[i + 1]!.start_ts) : span)
  return {
    plot,
    yTicks: niceTicks(lo, hi, 4).map((v) => ({ pos: y(v), label: fmtNum(v) })),
    xTicks: niceTicks(0, span, Math.min(6, Math.max(2, Math.floor((plot.x1 - plot.x0) / 48)))).map((s) => ({ pos: x(s), label: `${s}초` })), // 좁은 칸에서는 눈금 수를 줄임(W1-P3-06 S)
    steps: tr.steps.map((s, i) => ({ x: x(sec(s.start_ts)), w: x(Math.max(stepEnd(i), sec(s.end_ts))) - x(sec(s.start_ts)), label: s.step_id, odd: i % 2 === 1 })),
    line: tracePath(keptPts.map((p) => ({ x: x(sec(p.ts)), y: y(p.value as number), step: p.step_id }))),
    kept: keptPts.filter((p) => p.status === 'kept').map((p) => ({ x: x(sec(p.ts)), y: y(p.value as number), title: lab(p) })),
    excluded: markers ? all.filter((p) => p.status === 'excluded').map((p) => ({ x: x(sec(p.ts)), y: p.value === null ? plot.y1 - 4 : y(p.value), title: `${lab(p)} · 제외: ${p.reason ?? ''}`, reason: p.reason ?? '' })) : [],
    filled: markers ? all.filter((p) => p.status === 'filled' && p.value !== null).map((p) => ({ x: x(sec(p.ts)), y: y(p.value as number), title: `${lab(p)} · 보정: ${p.reason ?? ''}`, reason: p.reason ?? '' })) : [],
    counts,
  }
}

/* ── SQL 결과 → 그래프 ───────────────────────────────────── */
const ISO = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/
const TIME_NAME = /(^ts$|_ts$|_at$|time|date)/i
const ID_NAME = /(_id$|^svid$|^id$|^n$)/i

export interface ResultSeries {
  x: { name: string; kind: 'time' | 'index'; values: (number | string)[] }
  series: { name: string; values: (number | null)[] }[]
}

/** 숫자 열(ID 같은 열 제외)이 하나 이상이면 그래프 모델, 아니면 null. 시각 열이 있으면 시간순으로 정렬해 x로 쓴다 */
export function resultSeries(r: Pick<SqlResult, 'columns' | 'rows'>): ResultSeries | null {
  if (!r.rows.length) return null
  const col = (i: number) => r.rows.map((row) => row[i])
  const timeIdx = r.columns.findIndex((c, i) => TIME_NAME.test(c) && col(i).every((v) => v === null || (typeof v === 'string' && ISO.test(v))))
  const numIdx = r.columns
    .map((c, i) => ({ c, i }))
    .filter(({ c, i }) => i !== timeIdx && !ID_NAME.test(c) && col(i).some((v) => typeof v === 'number') && col(i).every((v) => v === null || typeof v === 'number'))
  if (!numIdx.length) return null
  let rows = r.rows
  if (timeIdx >= 0) rows = [...rows].sort((a, b) => String(a[timeIdx]).localeCompare(String(b[timeIdx])))
  return {
    x: timeIdx >= 0
      ? { name: r.columns[timeIdx]!, kind: 'time', values: rows.map((row) => String(row[timeIdx])) }
      : { name: '행 번호', kind: 'index', values: rows.map((_, i) => i + 1) },
    series: numIdx.slice(0, 4).map(({ c, i }) => ({ name: c, values: rows.map((row) => (typeof row[i] === 'number' ? (row[i] as number) : null)) })),
  }
}

/** 작은 그래프 한 칸(시간 축이면 실제 시각 간격, 아니면 행 순서) */
export function seriesModel(rs: ResultSeries, idx: number, box: Box) {
  const plot = frame({ left: 60, bottom: 26, top: 8, right: 10, ...box })
  const s = rs.series[idx]!
  const xs = rs.x.kind === 'time' ? rs.x.values.map((v) => Date.parse(String(v))) : rs.x.values.map(Number)
  const ok = s.values.map((v, i) => ({ v, xv: xs[i]! })).filter((p): p is { v: number; xv: number } => p.v !== null && Number.isFinite(p.xv))
  const vs = ok.map((p) => p.v)
  let lo = Math.min(...vs), hi = Math.max(...vs)
  const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1
  lo -= pad
  hi += pad
  const xmin = Math.min(...ok.map((p) => p.xv)), xmax = Math.max(...ok.map((p) => p.xv))
  const x = linear(xmin, xmax === xmin ? xmin + 1 : xmax, plot.x0 + 4, plot.x1 - 4)
  const y = linear(lo, hi, plot.y1, plot.y0)
  const pts = ok.map((p) => ({ x: x(p.xv), y: y(p.v), title: `${rs.x.kind === 'time' ? hhmm(new Date(p.xv).toISOString(), true) : `${p.xv}행`} · ${s.name} ${fmtNum(p.v)}` }))
  const xt = rs.x.kind === 'time'
    ? [xmin, (xmin + xmax) / 2, xmax].map((v) => ({ pos: x(v), label: hhmm(new Date(v).toISOString()) }))
    : niceTicks(xmin, xmax, 4).filter((v) => Number.isInteger(v)).map((v) => ({ pos: x(v), label: String(v) }))
  return { plot, name: s.name, line: pathOf(pts), points: pts, yTicks: niceTicks(lo, hi, 3).map((v) => ({ pos: y(v), label: fmtNum(v) })), xTicks: xt }
}
