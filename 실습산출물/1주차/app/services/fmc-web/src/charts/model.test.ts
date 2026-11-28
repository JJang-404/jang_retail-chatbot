/**
 * 그래프 좌표 계산 — 추세(±3σ 띠·평균선·이탈 점·정상 구간 겹쳐 보기), trace(제외·보정 점, 빈 구간 선 끊기), SQL 결과 → 그래프.
 */
import { describe, expect, it } from 'vitest'
import type { Trace, Trend } from '@/api/types'
import { niceTicks, resultSeries, timeBreaks, traceModel, trendModel } from './model'

const ts = (i: number) => new Date(Date.UTC(2026, 10, 27, 1, 0, i * 15)).toISOString()
const flat = { expected: 80, ucl: 81.5, lcl: 78.5 }
const trend: Trend = {
  svid: 9701, sensor_name: 'SPOES_N367', unit: 'count', stat: 'mean',
  baseline: { mean: 80, sigma: 0.5, ucl: 81.5, lcl: 78.5, learned_from_wafers: 30 },
  points: [79.8, 80.2, 80.1, 79.9, 76.0, 75.8].map((v, i) => ({ wafer_id: `W${i}`, lot_id: 'L1', ts: ts(i), value: v, ...flat, flagged: v < 78.5, rule: v < 78.5 ? 'sigma5_single' : null })),
}
/** 띠 경로의 꼭짓점 y 목록(위 경계 → 아래 경계 순) */
const ys = (d: string) => [...d.matchAll(/[ML](-?[\d.]+),(-?[\d.]+)/g)].map((m) => Number(m[2]))

describe('trendModel', () => {
  const m = trendModel(trend, { w: 600, h: 240 })
  it('±3σ 띠 = 점별 ucl~lcl 사이(위 y < 아래 y), 기대값 선은 띠 안 가운데', () => {
    expect(m.band.startsWith('M')).toBe(true)
    expect(m.band.endsWith('Z')).toBe(true)
    expect(m.uclY).toBeLessThan(m.meanY)
    expect(m.meanY).toBeLessThan(m.lclY)
    expect(m.meanY).toBeCloseTo((m.uclY + m.lclY) / 2)
    const y = ys(m.band)
    expect(Math.min(...y)).toBeCloseTo(m.uclY, 0)
    expect(Math.max(...y)).toBeCloseTo(m.lclY, 0)
  })
  it('이탈 점 = 서버 flagged 그대로 2개, 띠 아래(lcl 아래)에 그린다', () => {
    expect(m.flagged).toBe(2)
    for (const p of m.points.filter((x) => x.flagged)) expect(p.y).toBeGreaterThan(m.lclY)
    expect(m.points.filter((x) => x.flagged).map((p) => p.title)).toEqual([expect.stringContaining('이탈'), expect.stringContaining('이탈')])
  })
  it('점은 그림 영역 안, 최근 웨이퍼가 오른쪽 끝', () => {
    for (const p of m.points) {
      expect(p.x).toBeGreaterThanOrEqual(m.plot.x0)
      expect(p.x).toBeLessThanOrEqual(m.plot.x1)
      expect(p.y).toBeGreaterThanOrEqual(m.plot.y0)
      expect(p.y).toBeLessThanOrEqual(m.plot.y1)
    }
    expect(m.points.at(-1)!.x).toBeGreaterThan(m.points[0]!.x)
  })
  it('정상 구간 겹쳐 보기: overlay 점이 있으면 경로를 만들고 같은 x 자리(오른쪽 맞춤)', () => {
    const ov = trend.points.slice(0, 4).map((p) => ({ ...p, flagged: false }))
    const m2 = trendModel(trend, { w: 600, h: 240 }, ov)
    expect(m2.overlay.startsWith('M')).toBe(true)
    expect(m2.overlay.split('L')).toHaveLength(4)
    expect(trendModel(trend, { w: 600, h: 240 }).overlay).toBe('')
  })
})

describe('trendModel — 실데이터 모양(점별 띠·값 없음·빈 구간)', () => {
  // 세정 후 매수 톱니: 0,1,2,3,4 매 → 기대값 +0.4씩, 5매째 세정(0으로 돌아감). σ 0.1
  const saw = Array.from({ length: 10 }, (_, i) => i % 5)
  const live: Trend = {
    svid: 1010, sensor_name: 'HTR_OUT', unit: 'pct', stat: 'mean',
    baseline: { mean: 45, sigma: 0.1, ucl: 45.3, lcl: 44.7, learned_from_wafers: 10 },
    points: saw.map((k, i) => {
      const e = 45 + 0.4 * k
      return { wafer_id: `L-W${i}`, lot_id: 'L', ts: ts(i), value: i === 9 ? null : e + 0.05, expected: e, ucl: e + 0.3, lcl: e - 0.3, flagged: false, rule: null, wafers_since_clean: k }
    }),
  }
  const m = trendModel(live, { w: 600, h: 240 })
  it('띠가 점마다 다른 ucl·lcl 을 따라 휜다(평평한 직사각형이 아님), 세정에서 끊긴다', () => {
    const segs = m.band.split('Z').filter(Boolean)
    expect(segs).toHaveLength(2)
    const up = ys(segs[0]!).slice(0, 5)
    expect(new Set(up.map((v) => v.toFixed(0))).size).toBe(5)
    for (let i = 1; i < 5; i++) expect(up[i]!).toBeLessThan(up[i - 1]!) // 매수가 늘면 위로(y 작아짐)
    expect(m.expected.split(/[ML]/).filter(Boolean)).toHaveLength(10)
    expect(m.expected.match(/M/g)).toHaveLength(2)
  })
  it('flagged 가 모두 false 면 이탈 점 0개(화면이 다시 판정하지 않음)', () => {
    expect(m.flagged).toBe(0)
    expect(m.points.some((p) => p.flagged)).toBe(false)
  })
  it('값이 null 인 진행 중 웨이퍼는 점·선에서 빠진다(y=0 으로 떨어지는 세로선 없음)', () => {
    expect(m.points).toHaveLength(9)
    for (const y of ys(m.line)) expect(y).toBeLessThanOrEqual(m.plot.y1)
    expect(m.line.match(/M/g)).toHaveLength(2) // 세정 1번에서만 끊김
  })
  it('겹쳐 보기에 값 없는 점이 섞여도 선을 끊고 그림 영역을 벗어나지 않는다', () => {
    const ov = live.points.map((p, i) => ({ ...p, value: i === 3 ? null : p.value }))
    const m2 = trendModel(live, { w: 600, h: 240 }, ov)
    expect(m2.overlay.match(/M/g)!.length).toBeGreaterThanOrEqual(2)
    for (const y of ys(m2.overlay)) {
      expect(y).toBeGreaterThanOrEqual(m2.plot.y0)
      expect(y).toBeLessThanOrEqual(m2.plot.y1)
    }
  })
  it('겹쳐 보기는 정상 구간만: 띠 밖·적색 점(지난 이상)은 빼고 끊는다', () => {
    const ov = live.points.map((p, i) => ({ ...p, value: i === 2 ? p.lcl - 5 : p.value, flagged: i === 6 }))
    const m2 = trendModel(live, { w: 600, h: 240 }, ov)
    expect(ys(m2.overlay)).toHaveLength(7) // 10점 − 띠 밖 1 − 적색 1 − 값 없음 1
  })
  it('시각 빈 구간(끊김)에서는 선·띠를 끊는다', () => {
    // 세정 없이(매수 0~9) 3번째 점 뒤 5분 빈 구간
    const gap: Trend = { ...live, points: live.points.map((p, i) => ({ ...p, wafers_since_clean: i, ts: ts(i < 3 ? i : i + 20) })) }
    const m3 = trendModel(gap, { w: 600, h: 240 })
    expect(m3.line.match(/M/g)).toHaveLength(2)
    expect(m3.band.match(/Z/g)).toHaveLength(2)
    expect(timeBreaks(gap.points.map((p) => p.ts)).filter(Boolean)).toHaveLength(1)
  })
})

describe('traceModel', () => {
  const t0 = Date.UTC(2026, 10, 27, 1, 0, 0)
  const at = (s: number) => new Date(t0 + s * 1000).toISOString()
  const tr: Trace = {
    svid: 1001, unit: 'V',
    steps: [{ step_id: 'S1', start_ts: at(0), end_ts: at(5) }, { step_id: 'S2', start_ts: at(5), end_ts: at(10) }],
    points: [
      { ts: at(0), value: 250, step_id: 'S1', status: 'excluded', reason: '안정화 구간' },
      { ts: at(1), value: 251, step_id: 'S1', status: 'kept', reason: null },
      { ts: at(2), value: 251.2, step_id: 'S1', status: 'kept', reason: null },
      { ts: at(3), value: 251.1, step_id: 'S1', status: 'filled', reason: '결측(앞뒤 값 선형 보간)' },
      { ts: at(4), value: 251.3, step_id: 'S1', status: 'kept', reason: null },
      { ts: at(5), value: 260, step_id: 'S2', status: 'excluded', reason: '이상치(±4σ 밖)' },
      { ts: at(6), value: null, step_id: 'S2', status: 'excluded', reason: '결측(제외)' },
      { ts: at(7), value: 252, step_id: 'S2', status: 'excluded', reason: '안정화 구간' },
      { ts: at(8), value: 252.1, step_id: 'S2', status: 'kept', reason: null },
      { ts: at(9), value: 252.2, step_id: 'S2', status: 'kept', reason: null },
    ],
  }
  const m = traceModel(tr, { w: 500, h: 200 })
  it('상태별 개수와 사유(title)', () => {
    expect(m.counts).toEqual({ kept: 5, excluded: 4, filled: 1 })
    expect(m.excluded.map((e) => e.reason)).toEqual(['안정화 구간', '이상치(±4σ 밖)', '결측(제외)', '안정화 구간'])
    expect(m.filled[0]!.title).toContain('보정: 결측')
  })
  it('값 없는 제외 점은 축 바로 위에 놓는다', () => {
    expect(m.excluded[2]!.y).toBeCloseTo(m.plot.y1 - 4)
  })
  it('제외로 빈 구간(4초→8초)은 선을 끊는다(M 두 번)', () => {
    expect(m.line.match(/M/g)).toHaveLength(2)
  })
  it('Step 구간 2개, 번갈아 바탕', () => {
    expect(m.steps.map((s) => [s.label, s.odd])).toEqual([['S1', false], ['S2', true]])
  })
  it('Step 이 바뀌면 간격이 좁아도 선을 끊는다 · 점 순서가 섞여 와도 시각순으로 잇는다', () => {
    const t2: Trace = {
      svid: 1001, unit: 'V',
      steps: [{ step_id: 'STABILIZE', start_ts: at(0), end_ts: at(1) }, { step_id: 'DEP', start_ts: at(2), end_ts: at(5) }],
      points: [
        { ts: at(3), value: 254, step_id: 'DEP', status: 'kept', reason: null },
        { ts: at(0), value: 0, step_id: 'STABILIZE', status: 'kept', reason: null },
        { ts: at(1), value: 0, step_id: 'STABILIZE', status: 'kept', reason: null },
        { ts: at(2), value: 254.1, step_id: 'DEP', status: 'kept', reason: null },
        { ts: at(4), value: 254.2, step_id: 'DEP', status: 'kept', reason: null },
      ],
    }
    const m2 = traceModel(t2, { w: 500, h: 200 })
    expect(m2.line.match(/M/g)).toHaveLength(2)
    const xs = [...m2.line.matchAll(/[ML](-?[\d.]+),/g)].map((x) => Number(x[1]))
    expect(xs).toEqual([...xs].sort((a, b) => a - b))
  })
  it('전처리 보기(markers=false): 제외·보정 표시 없음, 제외 값은 y 범위에서도 뺀다', () => {
    const pre = traceModel(tr, { w: 500, h: 200 }, { markers: false })
    expect(pre.excluded).toHaveLength(0)
    expect(pre.filled).toHaveLength(0)
    expect(Math.max(...pre.yTicks.map((t) => Number(t.label)))).toBeLessThan(260)
  })
})

describe('resultSeries(SQL 결과 → 그래프)', () => {
  it('시각 열이 있으면 시간 축 + 시간순 정렬, ID 열은 빼고 숫자 열만', () => {
    const rs = resultSeries({ columns: ['wafer_ts', 'wafer_id', 'svid', 'stat_mean'], rows: [[ts(2), 'W2', 1010, 40.2], [ts(0), 'W0', 1010, 40.0], [ts(1), 'W1', 1010, 40.1]] })!
    expect(rs.x.kind).toBe('time')
    expect(rs.series.map((s) => s.name)).toEqual(['stat_mean'])
    expect(rs.series[0]!.values).toEqual([40.0, 40.1, 40.2])
  })
  it('시각 열이 없으면 행 순서, 숫자 열이 없으면 null', () => {
    const rs = resultSeries({ columns: ['equipment_id', 'alarms'], rows: [['EQP-05', 3], ['EQP-03', 1]] })!
    expect(rs.x.kind).toBe('index')
    expect(rs.series[0]!.values).toEqual([3, 1])
    expect(resultSeries({ columns: ['equipment_id'], rows: [['EQP-01']] })).toBeNull()
    expect(resultSeries({ columns: ['n'], rows: [] })).toBeNull()
  })
})

describe('niceTicks', () => {
  it('1·2·2.5·5 단위', () => {
    expect(niceTicks(0, 10, 5)).toEqual([0, 2, 4, 6, 8, 10])
    expect(niceTicks(0, 10, 4)).toEqual([0, 2.5, 5, 7.5, 10])
    expect(niceTicks(250.5, 252.5, 4)).toEqual([250.5, 251, 251.5, 252, 252.5])
  })
})
