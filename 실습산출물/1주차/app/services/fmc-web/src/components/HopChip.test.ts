/// <reference types="node" />
/**
 * 끊김 상태 색상 클래스 테스트(W1-P4-05, FMC-F008-AC1 "끊김은 네이비 점멸, 회색·흰색 0건").
 *   1) fmc-data 상태 → 화면 상태: down → comm, delayed → delayed, 그 밖 → ok (real/adapt.ts)
 *   2) 경로 칩: comm 이면 data-state="comm"(+ blink 옵션이면 .blink), delayed 면 data-state="delayed", 정상은 data-state 없음
 *   3) comm.css 의 [data-state="comm"] 규칙은 네이비 변수만 쓰고, 변수 값은 네이비(색상 205°~235°)이며 무채색이 아니다
 * 실제 화면 계산 색은 scripts/capture.mjs(commcheck)와 check:colors 가 따로 본다.
 */
import { readFileSync } from 'node:fs'
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import type { Hop } from '@/api/types'
import { toEqState, toHopState, toPathStatus, unknownNote } from '@/api/real/adapt'
import HopChip from './HopChip.vue'

const hop = (state: Hop['state']): Hop => ({ id: 'LINK-03', kind: 'link', label: '통신', expected_s: 10, age_s: 64, last_seen: '09:05:46', state })

describe('상태 변환(fmc-data → 화면)', () => {
  it('down → comm, delayed → delayed, unknown → unknown(확인 불가·상류 끊김, W1-P3-06 L), ok·pending → ok', () => {
    expect(['down', 'delayed', 'ok', 'unknown', 'pending'].map(toHopState)).toEqual(['comm', 'delayed', 'ok', 'unknown', 'ok'])
    expect(toEqState({ worst_state: 'unknown', value_alarm: false })).toBe('ok')
  })
  it('장비 상태: 경로 끊김이 값 알람보다 우선', () => {
    expect(toEqState({ worst_state: 'down', value_alarm: true })).toBe('comm')
    expect(toEqState({ worst_state: 'ok', value_alarm: true })).toBe('alarm')
    expect(toEqState({ worst_state: 'ok', value_alarm: false })).toBe('ok')
  })
  it('경로 응답 변환: 원인 구간·담당·진단 문장·구간 note 를 그대로 옮긴다', () => {
    const p = toPathStatus({
      equipment_id: 'EQP-03',
      as_of: '2026-01-05T00:05:00Z',
      simulated: true,
      hops: [
        { hop_id: 'EQP-03', hop_kind: 'equipment', label: '장비 PC', state: 'unknown', note: '확인 불가(상류 끊김)', last_seen: '2026-01-05T00:04:58Z', gap_s: 2, expected_s: 5, owner: '설비 담당' },
        { hop_id: 'LINK-03', hop_kind: 'link', label: '통신', state: 'down', last_seen: '2026-01-05T00:04:00Z', gap_s: 60, expected_s: 10, owner: '네트워크 담당' },
      ],
      diagnosis: { hop_id: 'LINK-03', state: 'down', message: 'LINK-03 구간 끊김. 마지막 수신 09:04:00.' },
    })
    expect(p.hops.map((h) => h.state)).toEqual(['unknown', 'comm'])
    expect(p.hops.map((h) => h.note)).toEqual(['확인 불가(상류 끊김)', null]) // 서버 note 그대로(W1-P3-06 N)
    expect(p.hops[1]!.last_seen).toBe('09:04:00') // KST
    expect(p).toMatchObject({ suspect_hop: 'LINK-03', owner: '네트워크 담당', reason: 'LINK-03 구간 끊김. 마지막 수신 09:04:00.' })
  })
})

describe('HopChip 색 클래스', () => {
  it('끊김: data-state="comm", blink 옵션이면 .blink', () => {
    const w = mount(HopChip, { props: { hop: hop('comm'), blink: true } })
    expect(w.attributes('data-state')).toBe('comm')
    expect(w.classes()).toContain('blink')
    expect(mount(HopChip, { props: { hop: hop('comm') } }).classes()).not.toContain('blink')
  })
  it('지연: data-state="delayed", 점멸 없음', () => {
    const w = mount(HopChip, { props: { hop: hop('delayed'), blink: true } })
    expect(w.attributes('data-state')).toBe('delayed')
    expect(w.classes()).not.toContain('blink')
  })
  it('확인 불가(상류 끊김): data-state="unknown", 점멸 없음, 경과 대신 "확인 불가 (상류 끊김)" 글자, 네이비 규칙(comm) 아님', () => {
    const w = mount(HopChip, { props: { hop: hop('unknown'), blink: true } })
    expect(w.attributes('data-state')).toBe('unknown')
    expect(w.classes()).not.toContain('blink')
    expect(w.text()).toContain('확인 불가')
    expect(w.text()).toContain('(상류 끊김)')
    expect(w.text()).not.toContain('64 / 10')
  })
  it('확인 불가 글자는 서버 note 그대로(W1-P3-06 N), note 없으면 기본 글자', () => {
    const w = mount(HopChip, { props: { hop: { ...hop('unknown'), note: '확인 불가(수집기 끊김)' } } })
    expect(w.text()).toContain('확인 불가')
    expect(w.text()).toContain('(수집기 끊김)')
    expect(w.attributes('title')).toContain('확인 불가(수집기 끊김)')
  })
  it('서버 note 확인 불가(상류 지연)도 그대로(0.3.0 — 원인 구간이 지연)', () => {
    const w = mount(HopChip, { props: { hop: { ...hop('unknown'), note: '확인 불가(상류 지연)' }, cause: 'comm' } })
    expect(w.text()).toContain('(상류 지연)') // note 가 있으면 cause 보다 note
    expect(w.text()).not.toContain('상류 끊김')
  })
  it('note 가 없을 때만 원인 상태로 고른다: 원인 지연 → 상류 지연, 원인 끊김·모름 → 상류 끊김', () => {
    expect(mount(HopChip, { props: { hop: hop('unknown'), cause: 'delayed' } }).text()).toContain('(상류 지연)')
    expect(mount(HopChip, { props: { hop: hop('unknown'), cause: 'comm' } }).text()).toContain('(상류 끊김)')
    expect(unknownNote({ note: null }, 'delayed').full).toBe('확인 불가(상류 지연)')
    expect(unknownNote({ note: null }).full).toBe('확인 불가(상류 끊김)')
    expect(unknownNote({ note: '  확인 불가(상류 지연) ' }, 'comm')).toEqual({ full: '확인 불가(상류 지연)', main: '확인 불가', sub: '(상류 지연)' })
  })
  it('정상: data-state 없음(색 없이 글자만)', () => {
    expect(mount(HopChip, { props: { hop: hop('ok') } }).attributes('data-state')).toBeUndefined()
  })
})

describe('comm.css 끊김 색', () => {
  // CSS ?raw 가져오기는 vitest 에서 빈 문자열이 되어(css 처리 꺼짐) 파일을 직접 읽는다
  const css = readFileSync(`${process.cwd()}/src/styles/comm.css`, 'utf8') // vitest 는 fmc-web 폴더에서 돈다
  const vars = Object.fromEntries([...css.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map((m) => [m[1], m[2]]))
  function hue(hex: string) {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255) as [number, number, number]
    const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min
    if (d === 0) return { h: 0, chroma: 0 }
    const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
    return { h: (h * 60 + 360) % 360, chroma: Math.round(d * 255) }
  }
  it('[data-state="comm"] 규칙은 --comm 계열 변수만 쓴다', () => {
    const rule = /\[data-state="comm"\]\s*\{([^}]*)\}/.exec(css)![1]!
    expect(rule).toMatch(/color:\s*var\(--comm-ink\)/)
    expect(rule).toMatch(/background-color:\s*var\(--comm-bg\)/)
    expect(rule).toMatch(/border-color:\s*var\(--comm\)/)
  })
  it('끊김·지연 변수 값은 모두 네이비(205°~235°)이고 무채색(R·G·B 차 ≤ 24)이 아니다', () => {
    for (const k of ['comm', 'comm-strong', 'comm-on', 'comm-ink', 'comm-bg', 'delay', 'delay-ink', 'delay-bg']) {
      const { h, chroma } = hue(vars[k]!)
      expect(chroma, k).toBeGreaterThan(24)
      expect(h, k).toBeGreaterThanOrEqual(205)
      expect(h, k).toBeLessThanOrEqual(235)
    }
  })
})
