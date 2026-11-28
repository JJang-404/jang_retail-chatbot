/**
 * 장비 그림 이름표 자동 배치 — 겹침 없이(W1-P3-06 P)
 *
 * 왜: 이름표(센서 값)는 글자를 16px로 고정한 HTML이고 그림(SVG)은 화면 폭에 따라 줄어든다.
 *     좌표를 손으로 고정하면 그림이 작아질 때 이름표끼리·부품 글자와 겹친다(매처 Load·Tune·RF 전압·OES 등).
 * 방법: 실제 화면 픽셀로 잰 이름표 크기와 그림 부품(상자·글자·배관 선)을 장애물로 두고,
 *       부품(anchor) 둘레 후보 자리 중 비용이 가장 낮은 곳에 하나씩 놓는다(탐욕 배치 + 2회 다시 놓기).
 *   비용(낮을수록 좋음):
 *     - 그림 밖으로 나간 넓이 · 다른 이름표와 겹친 넓이 → 아주 큼(사실상 금지)
 *     - 부품 상자·글자와 겹친 넓이 → 큼(그림을 가리지 않게)
 *     - 배관·전선이 이름표 밑으로 지나간 길이 → 중간
 *     - 지시선이 다른 이름표를 가로지름 → 큼, 지시선 길이 → 작음(부품 가까이)
 *     - 손으로 정한 자리(pin)에서 멀어짐 → 아주 작음(같은 조건이면 원래 자리)
 *   다 놓은 뒤에도 이름표끼리 겹치거나 그림 밖으로 나가면 ok=false → 화면은 '목록 보기'(번호 + 아래 표)로 바꾼다.
 * 같은 입력이면 같은 결과(난수 없음) — 5초 조회마다 이름표가 흔들리지 않게.
 */

export interface Rect {
  x: number
  y: number
  w: number
  h: number
  /** 장애물 무게(기본 1). 그림 글자는 2 — 가리면 못 읽는다 */
  weight?: number
}
export interface Seg {
  x1: number
  y1: number
  x2: number
  y2: number
}
export interface PlaceTag {
  id: number
  /** 부품 쪽 끝점(px) */
  anchor: [number, number]
  /** 손으로 정한 이름표 기준 자리(px, 이름표 가운데) — 같은 조건이면 이 자리 */
  prefer: [number, number]
  w: number
  h: number
}
export interface PlaceInput {
  stage: { w: number; h: number }
  tags: PlaceTag[]
  /** 부품 상자·그림 글자(px) */
  obstacles: Rect[]
  /** 배관·전선·벽(px) */
  lines: Seg[]
  /** 이름표 사이 최소 간격(px) */
  gap?: number
}
export interface Placed {
  id: number
  x: number
  y: number
  w: number
  h: number
  /** 지시선: 부품 → 이름표 가장 가까운 점 */
  leader: [number, number, number, number]
}
export interface PlaceResult {
  placed: Placed[]
  /** 이름표끼리 겹침·그림 밖 0건이면 true */
  ok: boolean
  /** 이름표가 부품 상자·글자를 가린 넓이 합(px²) — 검증용 */
  coverArea: number
  /** 그 가운데 그림 글자(weight ≥ 2)를 가린 넓이(px²) — 크면 글자를 못 읽으니 화면은 목록 보기로 */
  textCover: number
  /** 가장 긴 지시선(px) */
  maxLeader: number
  /** 지시선이 부품 상자·글자를 6px 넘게 가로지른 이름표 수 — 1 이상이면 어느 부품 값인지 헷갈린다 */
  leaderBlocked: number
}

const W_OUT = 400
const W_TAG = 400
const W_OBS = 6
const W_LINE = 3
const W_LEADER_X = 900
const W_LEADER_OBS = 40
const W_LEN = 1.6
const W_PREF = 0.08

export function overlapArea(a: Rect, b: Rect): number {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  return w > 0 && h > 0 ? w * h : 0
}

/** 선분이 사각형 안을 지나는 길이(Liang–Barsky 자르기) */
export function segInRect(s: Seg, r: Rect): number {
  let t0 = 0
  let t1 = 1
  const dx = s.x2 - s.x1
  const dy = s.y2 - s.y1
  const p = [-dx, dx, -dy, dy]
  const q = [s.x1 - r.x, r.x + r.w - s.x1, s.y1 - r.y, r.y + r.h - s.y1]
  for (let i = 0; i < 4; i++) {
    if (p[i] === 0) {
      if (q[i]! < 0) return 0
    } else {
      const t = q[i]! / p[i]!
      if (p[i]! < 0) t0 = Math.max(t0, t)
      else t1 = Math.min(t1, t)
    }
  }
  return t1 > t0 ? (t1 - t0) * Math.hypot(dx, dy) : 0
}

/** 점에서 사각형 테두리까지 가장 가까운 점(점이 안에 있으면 점 자신) */
export function nearestOnRect(px: number, py: number, r: Rect): [number, number] {
  return [Math.max(r.x, Math.min(px, r.x + r.w)), Math.max(r.y, Math.min(py, r.y + r.h))]
}

function outsideArea(r: Rect, sw: number, sh: number): number {
  const inside = overlapArea(r, { x: 0, y: 0, w: sw, h: sh })
  return r.w * r.h - inside
}

/** 부품 둘레 후보 자리(이름표 왼쪽 위 좌표). 첫 후보 = 손으로 정한 자리 */
function candidates(t: PlaceTag): [number, number][] {
  const out: [number, number][] = [[t.prefer[0] - t.w / 2, t.prefer[1] - t.h / 2]]
  const [ax, ay] = t.anchor
  const DIST = [4, 10, 20, 34, 52, 74, 100, 130, 166, 210]
  const N = 24
  for (const d of DIST) {
    for (let k = 0; k < N; k++) {
      const a = (k / N) * Math.PI * 2
      const cx = Math.cos(a)
      const cy = Math.sin(a)
      // 이름표 가장자리가 anchor에서 d만큼 떨어지게(가로·세로 반폭 투영)
      const reach = d + Math.min(Math.abs(cx) > 1e-6 ? t.w / 2 / Math.abs(cx) : Infinity, Math.abs(cy) > 1e-6 ? t.h / 2 / Math.abs(cy) : Infinity)
      out.push([ax + cx * reach - t.w / 2, ay + cy * reach - t.h / 2])
    }
  }
  return out
}

function leaderOf(t: PlaceTag, r: Rect): [number, number, number, number] {
  const [bx, by] = nearestOnRect(t.anchor[0], t.anchor[1], r)
  return [t.anchor[0], t.anchor[1], bx, by]
}

function cost(t: PlaceTag, r: Rect, others: Placed[], inp: PlaceInput, gap: number): number {
  const g: Rect = { x: r.x - gap, y: r.y - gap, w: r.w + gap * 2, h: r.h + gap * 2 }
  let c = outsideArea(r, inp.stage.w, inp.stage.h) * W_OUT
  for (const o of others) c += overlapArea(g, o) * W_TAG
  for (const ob of inp.obstacles) c += overlapArea(r, ob) * W_OBS * (ob.weight ?? 1)
  for (const s of inp.lines) c += segInRect(s, r) * W_LINE
  const [x1, y1, x2, y2] = leaderOf(t, r)
  const leader: Seg = { x1, y1, x2, y2 }
  const len = Math.hypot(x2 - x1, y2 - y1)
  if (len > 1) {
    for (const o of others) if (segInRect(leader, { x: o.x + 1, y: o.y + 1, w: o.w - 2, h: o.h - 2 }) > 0) c += W_LEADER_X
    for (const ob of inp.obstacles) c += segInRect(leader, ob) * W_LEADER_OBS
  }
  c += len * W_LEN
  c += Math.hypot(r.x + r.w / 2 - t.prefer[0], r.y + r.h / 2 - t.prefer[1]) * W_PREF
  return c
}

function best(t: PlaceTag, others: Placed[], inp: PlaceInput, gap: number): Placed {
  let bestC = Infinity
  let bestR: Rect = { x: 0, y: 0, w: t.w, h: t.h }
  for (const [x, y] of candidates(t)) {
    const r = { x: Math.round(x), y: Math.round(y), w: t.w, h: t.h }
    const c = cost(t, r, others, inp, gap)
    if (c < bestC - 1e-9) {
      bestC = c
      bestR = r
    }
  }
  return { id: t.id, ...bestR, leader: leaderOf(t, bestR) }
}

export function placeTags(inp: PlaceInput): PlaceResult {
  const gap = inp.gap ?? 4
  // 놓을 순서: 붐비는 곳(이웃 anchor가 가까운 것)부터 — 자리가 적은 이름표가 먼저 고른다
  const crowd = (t: PlaceTag) => inp.tags.reduce((n, o) => n + (o !== t && Math.hypot(o.anchor[0] - t.anchor[0], o.anchor[1] - t.anchor[1]) < (t.w + t.h) ? 1 : 0), 0)
  const order = [...inp.tags].sort((a, b) => crowd(b) - crowd(a) || a.id - b.id)
  let placed: Placed[] = []
  for (const t of order) placed.push(best(t, placed, inp, gap))
  // 다시 놓기 2회: 나중에 놓인 이름표를 알고 나서 앞 이름표가 더 좋은 자리를 고른다
  for (let round = 0; round < 2; round++) {
    for (const t of order) {
      const rest = placed.filter((p) => p.id !== t.id)
      const p = best(t, rest, inp, gap)
      placed = [...rest, p]
    }
  }
  const byId = new Map(placed.map((p) => [p.id, p]))
  const result = inp.tags.map((t) => byId.get(t.id)!)
  let ok = true
  let coverArea = 0
  let textCover = 0
  let maxLeader = 0
  let leaderBlocked = 0
  for (let i = 0; i < result.length; i++) {
    const a = result[i]!
    if (outsideArea(a, inp.stage.w, inp.stage.h) > 0.5) ok = false
    for (let j = i + 1; j < result.length; j++) if (overlapArea(a, result[j]!) > 0.5) ok = false
    for (const ob of inp.obstacles) {
      const o = overlapArea(a, ob)
      coverArea += o
      if ((ob.weight ?? 1) >= 2) textCover += o
    }
    maxLeader = Math.max(maxLeader, Math.hypot(a.leader[2] - a.leader[0], a.leader[3] - a.leader[1]))
    const [x1, y1, x2, y2] = a.leader
    const through = inp.obstacles.reduce((n, ob) => n + segInRect({ x1, y1, x2, y2 }, ob), 0)
    if (through > 6) leaderBlocked++
  }
  return { placed: result, ok, coverArea: Math.round(coverArea), textCover: Math.round(textCover), maxLeader: Math.round(maxLeader), leaderBlocked }
}
