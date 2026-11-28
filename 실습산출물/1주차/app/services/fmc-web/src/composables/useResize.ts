/**
 * 화면 크기 조절(W1-P3-06 P) — 끌어서 크기 바꾸기 + 브라우저에 기억.
 *   storedSize: localStorage 숫자 하나(못 쓰면 기본값, 범위 밖이면 잘라 냄)
 *   dragHandlers: 손잡이에 붙일 pointer·키보드·두 번 누름 처리
 *     - 끌기: 움직인 px × sign 만큼 값 변경(axis 'x' | 'y')
 *     - 키보드: 화살표 ±16px(Shift면 ±64px), Home = 최소, End = 최대
 *     - 두 번 누름: 기본값
 *   W1-P3-06 S(사용자 지시 "박스마다 크기 조절할 수 있는 자율성"):
 *     min·max는 숫자 또는 함수(창 크기에 따라 바뀌는 실제 한계). 끌기 시작점도 그 한계로 자른 값.
 *     useSizes(화면 접두어): 화면의 크기 값을 한곳에 등록 → resetSizes(접두어) = [기본 크기로] 버튼
 */
import { getCurrentInstance, onBeforeUnmount, ref, watch, type Ref } from 'vue'

export function storedSize(key: string, def: number, min: number, max: number): Ref<number> {
  const clamp = (n: number) => Math.round(Math.max(min, Math.min(max, n)))
  let init = def
  try {
    const raw = window.localStorage.getItem(key)
    if (raw !== null && Number.isFinite(Number(raw))) init = clamp(Number(raw))
  } catch {
    /* 저장소를 못 쓰면 기본값 */
  }
  const v = ref(init)
  watch(v, (n) => {
    const c = clamp(n)
    if (c !== n) {
      v.value = c
      return
    }
    try {
      window.localStorage.setItem(key, String(c))
    } catch {
      /* 저장 못 해도 이번 화면에서는 유지 */
    }
  })
  return v
}

type Bound = number | (() => number)
export interface DragOpts {
  axis: 'x' | 'y'
  /** 오른쪽·아래로 끌 때 값이 커지면 1, 작아지면 -1 */
  sign: 1 | -1
  min: Bound
  max: Bound
  def: number
}

export function dragHandlers(v: Ref<number>, o: DragOpts) {
  const lo = () => (typeof o.min === 'function' ? o.min() : o.min)
  const hi = () => Math.max(lo(), typeof o.max === 'function' ? o.max() : o.max)
  const clamp = (n: number) => Math.round(Math.max(lo(), Math.min(hi(), n)))
  const dragging = ref(false)
  function onPointerdown(e: PointerEvent) {
    if (e.button !== 0) return
    e.preventDefault()
    const el = e.currentTarget as HTMLElement
    const start = o.axis === 'x' ? e.clientX : e.clientY
    const base = clamp(v.value)
    dragging.value = true
    try {
      el.setPointerCapture(e.pointerId)
    } catch {
      /* jsdom */
    }
    const move = (ev: PointerEvent) => {
      const d = (o.axis === 'x' ? ev.clientX : ev.clientY) - start
      v.value = clamp(base + d * o.sign)
    }
    const up = () => {
      dragging.value = false
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', up)
      el.removeEventListener('pointercancel', up)
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
    el.addEventListener('pointercancel', up)
  }
  function onKeydown(e: KeyboardEvent) {
    const step = e.shiftKey ? 64 : 16
    const inc = o.axis === 'x' ? ['ArrowRight'] : ['ArrowDown']
    const dec = o.axis === 'x' ? ['ArrowLeft'] : ['ArrowUp']
    if (inc.includes(e.key)) v.value = clamp(clamp(v.value) + step * o.sign)
    else if (dec.includes(e.key)) v.value = clamp(clamp(v.value) - step * o.sign)
    else if (e.key === 'Home') v.value = lo()
    else if (e.key === 'End') v.value = hi()
    else return
    e.preventDefault()
  }
  function onDblclick() {
    v.value = o.def
  }
  return { dragging, onPointerdown, onKeydown, onDblclick }
}

/* ── 화면별 크기 등록(W1-P3-06 S) — [기본 크기로] 버튼이 그 화면 값을 모두 기본값으로 ── */
interface SizeItem {
  v: Ref<number>
  def: number
}
const registry = new Map<string, Set<SizeItem>>()

/** 화면 접두어(예: 'fmc-web.monitor') 아래 크기 값 만들기. 저장 키 = `${prefix}.${key}` */
export function useSizes(prefix: string) {
  const set = registry.get(prefix) ?? new Set<SizeItem>()
  registry.set(prefix, set)
  const mine: SizeItem[] = []
  function size(key: string, def: number, min = 0, max = 4000): Ref<number> {
    const v = storedSize(`${prefix}.${key}`, def, min, max)
    const it = { v, def }
    set.add(it)
    mine.push(it)
    return v
  }
  if (getCurrentInstance()) onBeforeUnmount(() => mine.forEach((it) => set.delete(it)))
  return { size, reset: () => resetSizes(prefix) }
}

/** 접두어로 시작하는 화면의 크기 값 전부 기본값으로(하위 컴포넌트가 같은 접두어로 등록한 값 포함) */
export function resetSizes(prefix: string) {
  for (const [p, set] of registry) if (p === prefix || p.startsWith(`${prefix}.`)) for (const it of set) it.v.value = it.def
}
