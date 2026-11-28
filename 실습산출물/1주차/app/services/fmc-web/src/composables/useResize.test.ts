/**
 * 크기 조절(useResize.ts) 테스트 — W1-P3-06 P
 *   저장값 읽기·범위 자르기·저장, 키보드(화살표·Shift·Home/End), 두 번 누름 = 기본값, 끌기
 */
import { nextTick } from 'vue'
import { beforeEach, describe, expect, it } from 'vitest'
import { dragHandlers, resetSizes, storedSize, useSizes } from './useResize'

beforeEach(() => window.localStorage.clear())

describe('storedSize', () => {
  it('저장값이 없으면 기본값, 있으면 그 값(범위 밖이면 잘라 냄)', () => {
    expect(storedSize('k1', 390, 220, 820).value).toBe(390)
    window.localStorage.setItem('k2', '500')
    expect(storedSize('k2', 390, 220, 820).value).toBe(500)
    window.localStorage.setItem('k3', '9999')
    expect(storedSize('k3', 390, 220, 820).value).toBe(820)
    window.localStorage.setItem('k4', 'abc')
    expect(storedSize('k4', 390, 220, 820).value).toBe(390)
  })
  it('바꾸면 저장된다', async () => {
    const v = storedSize('k5', 390, 220, 820)
    v.value = 450
    await nextTick()
    expect(window.localStorage.getItem('k5')).toBe('450')
  })
})

describe('dragHandlers', () => {
  const key = (k: string, shift = false) => new KeyboardEvent('keydown', { key: k, shiftKey: shift })
  it('세로 손잡이: ↓ +16, Shift+↓ +64, ↑ -16, Home 최소, End 최대, 두 번 누름 기본', () => {
    const v = storedSize('g', 390, 220, 820)
    const h = dragHandlers(v, { axis: 'y', sign: 1, min: 220, max: 820, def: 390 })
    h.onKeydown(key('ArrowDown'))
    expect(v.value).toBe(406)
    h.onKeydown(key('ArrowDown', true))
    expect(v.value).toBe(470)
    h.onKeydown(key('ArrowUp'))
    expect(v.value).toBe(454)
    h.onKeydown(key('Home'))
    expect(v.value).toBe(220)
    h.onKeydown(key('End'))
    expect(v.value).toBe(820)
    h.onDblclick()
    expect(v.value).toBe(390)
  })
  it('오른쪽 열 경계(sign -1): → 누르면 오른쪽 패널이 좁아진다', () => {
    const v = storedSize('r', 306, 290, 600)
    const h = dragHandlers(v, { axis: 'x', sign: -1, min: 290, max: 600, def: 306 })
    h.onKeydown(key('ArrowRight'))
    expect(v.value).toBe(290)
    h.onKeydown(key('ArrowLeft'))
    expect(v.value).toBe(306)
  })
  it('끌기: 움직인 만큼 바뀌고 범위에서 멈춘다', () => {
    const v = storedSize('d', 390, 220, 820)
    const h = dragHandlers(v, { axis: 'y', sign: 1, min: 220, max: 820, def: 390 })
    const el = document.createElement('div')
    const down = new MouseEvent('pointerdown', { button: 0, clientY: 100 }) as PointerEvent
    Object.defineProperty(down, 'currentTarget', { value: el })
    Object.defineProperty(down, 'pointerId', { value: 1 })
    h.onPointerdown(down)
    expect(h.dragging.value).toBe(true)
    el.dispatchEvent(new MouseEvent('pointermove', { clientY: 160 }))
    expect(v.value).toBe(450)
    el.dispatchEvent(new MouseEvent('pointermove', { clientY: -900 }))
    expect(v.value).toBe(220)
    el.dispatchEvent(new MouseEvent('pointerup'))
    expect(h.dragging.value).toBe(false)
  })
})

describe('W1-P3-06 S — 동적 한계·화면별 초기화', () => {
  const key = (k: string) => new KeyboardEvent('keydown', { key: k })
  it('min·max가 함수면 그때그때 한계(창 크기)로 자른다 — End = 지금 최대', () => {
    const v = storedSize('dyn', 300, 100, 4000)
    let max = 500
    const h = dragHandlers(v, { axis: 'x', sign: 1, min: () => 100, max: () => max, def: 300 })
    h.onKeydown(key('End'))
    expect(v.value).toBe(500)
    max = 350
    h.onKeydown(key('ArrowRight')) // 저장 값 500이 한계 350으로 잘린 뒤 +16 → 다시 350
    expect(v.value).toBe(350)
  })
  it('useSizes + resetSizes: 같은 화면(하위 접두어 포함) 값을 모두 기본값으로, 다른 화면은 그대로', () => {
    const a = useSizes('t.screen')
    const b = useSizes('t.screen.child')
    const c = useSizes('t.other')
    const x = a.size('x', 100)
    const y = b.size('y', 200)
    const z = c.size('z', 300)
    x.value = 1
    y.value = 2
    z.value = 3
    a.reset()
    expect([x.value, y.value, z.value]).toEqual([100, 200, 3])
    resetSizes('t.other')
    expect(z.value).toBe(300)
  })
})
