/** 요소 실제 너비(px) — 그래프를 화면 픽셀 그대로 그리려고(글자 크기 고정). ResizeObserver 없는 환경(jsdom)은 기본값 */
import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

export function useWidth(el: Ref<HTMLElement | null>, fallback = 640) {
  const width = ref(fallback)
  let ro: ResizeObserver | undefined
  onMounted(() => {
    if (!el.value) return
    if (el.value.clientWidth > 0) width.value = el.value.clientWidth
    if (typeof ResizeObserver === 'undefined') return
    ro = new ResizeObserver((es) => {
      const w = Math.floor(es[0]?.contentRect.width ?? 0)
      if (w > 0) width.value = w
    })
    ro.observe(el.value)
  })
  onBeforeUnmount(() => ro?.disconnect())
  return width
}

/** 요소 내용 높이(px, scrollHeight) — 분할선 최대값을 내용 높이로 맞출 때(W1-P3-06 S). 내용이 바뀌면 다시 잰다 */
export function useHeight(el: Ref<HTMLElement | null>, fallback = 0) {
  const height = ref(fallback)
  let ro: ResizeObserver | undefined
  const read = () => {
    if (el.value && el.value.scrollHeight > 0) height.value = el.value.scrollHeight
  }
  onMounted(() => {
    read()
    if (typeof ResizeObserver === 'undefined' || !el.value) return
    ro = new ResizeObserver(read)
    ro.observe(el.value)
  })
  onBeforeUnmount(() => ro?.disconnect())
  return height
}
