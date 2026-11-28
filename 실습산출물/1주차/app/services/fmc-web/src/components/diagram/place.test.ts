/**
 * 이름표 자동 배치(place.ts) 테스트 — W1-P3-06 P
 *   1) 붐비는 곳: 같은 부품에 이름표 여러 개 → 서로 겹치지 않고 그림 안에
 *   2) 장애물(부품 글자)이 있으면 비켜 간다
 *   3) 공간이 모자라면 ok=false(화면은 목록 보기)
 *   4) 같은 입력이면 같은 결과(5초 조회마다 흔들리지 않게)
 *   5) 기하 도우미: 겹친 넓이 · 선분이 사각형 안을 지나는 길이 · 가장 가까운 점
 */
import { describe, expect, it } from 'vitest'
import { nearestOnRect, overlapArea, placeTags, segInRect, type PlaceTag, type Rect } from './place'

const tag = (id: number, ax: number, ay: number, w = 90, h = 40): PlaceTag => ({ id, anchor: [ax, ay], prefer: [ax + w / 2 + 6, ay], w, h })
const overlaps = (rs: Rect[]) => {
  let n = 0
  for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) if (overlapArea(rs[i]!, rs[j]!) > 0.5) n++
  return n
}

describe('기하 도우미', () => {
  it('겹친 넓이', () => {
    expect(overlapArea({ x: 0, y: 0, w: 10, h: 10 }, { x: 5, y: 5, w: 10, h: 10 })).toBe(25)
    expect(overlapArea({ x: 0, y: 0, w: 10, h: 10 }, { x: 10, y: 0, w: 10, h: 10 })).toBe(0)
  })
  it('선분이 사각형 안을 지나는 길이', () => {
    expect(segInRect({ x1: -10, y1: 5, x2: 20, y2: 5 }, { x: 0, y: 0, w: 10, h: 10 })).toBeCloseTo(10)
    expect(segInRect({ x1: -10, y1: 20, x2: 20, y2: 20 }, { x: 0, y: 0, w: 10, h: 10 })).toBe(0)
    expect(segInRect({ x1: 0, y1: 0, x2: 10, y2: 10 }, { x: 0, y: 0, w: 10, h: 10 })).toBeCloseTo(Math.SQRT2 * 10)
  })
  it('가장 가까운 점', () => {
    expect(nearestOnRect(-5, 5, { x: 0, y: 0, w: 10, h: 10 })).toEqual([0, 5])
    expect(nearestOnRect(15, 20, { x: 0, y: 0, w: 10, h: 10 })).toEqual([10, 10])
  })
})

describe('placeTags', () => {
  it('한 부품에 이름표 4개 → 서로 겹치지 않고 그림 안에, 지시선은 부품에서 시작', () => {
    const tags = [tag(1, 300, 200), tag(2, 302, 204), tag(3, 298, 196), tag(4, 300, 210)]
    const r = placeTags({ stage: { w: 600, h: 400 }, tags, obstacles: [], lines: [] })
    expect(r.ok).toBe(true)
    expect(overlaps(r.placed)).toBe(0)
    for (const p of r.placed) {
      expect(p.x).toBeGreaterThanOrEqual(0)
      expect(p.y).toBeGreaterThanOrEqual(0)
      expect(p.x + p.w).toBeLessThanOrEqual(600)
      expect(p.y + p.h).toBeLessThanOrEqual(400)
      const t = tags.find((x) => x.id === p.id)!
      expect([p.leader[0], p.leader[1]]).toEqual(t.anchor)
    }
  })

  it('비어 있으면 부품 바로 옆에 붙는다(지시선 10px 이내, 부품 끝점을 덮지 않음)', () => {
    const t = tag(1, 100, 100)
    const r = placeTags({ stage: { w: 600, h: 400 }, tags: [t], obstacles: [], lines: [] })
    const p = r.placed[0]!
    const len = Math.hypot(p.leader[2] - p.leader[0], p.leader[3] - p.leader[1])
    expect(len).toBeGreaterThan(0)
    expect(len).toBeLessThanOrEqual(10)
  })

  it('손으로 정한 자리에 부품 글자가 있으면 비켜 가서 글자를 가리지 않는다', () => {
    const t = tag(1, 200, 200)
    const label: Rect = { x: 200, y: 175, w: 110, h: 50, weight: 2 }
    const r = placeTags({ stage: { w: 600, h: 400 }, tags: [t], obstacles: [label], lines: [] })
    expect(r.textCover).toBe(0)
    expect(overlapArea(r.placed[0]!, label)).toBe(0)
  })

  it('그림이 너무 작으면 ok=false', () => {
    const tags = Array.from({ length: 6 }, (_, i) => tag(i + 1, 50, 30))
    const r = placeTags({ stage: { w: 120, h: 80 }, tags, obstacles: [], lines: [] })
    expect(r.ok).toBe(false)
  })

  it('같은 입력이면 같은 결과', () => {
    const inp = { stage: { w: 600, h: 400 }, tags: [tag(1, 300, 200), tag(2, 310, 205), tag(3, 120, 80)], obstacles: [{ x: 280, y: 150, w: 60, h: 30 }], lines: [{ x1: 0, y1: 220, x2: 600, y2: 220 }] }
    expect(placeTags(inp)).toEqual(placeTags(inp))
  })
})
