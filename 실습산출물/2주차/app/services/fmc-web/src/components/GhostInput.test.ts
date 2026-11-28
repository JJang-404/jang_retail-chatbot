/**
 * 회색 예시 입력칸(FMC-F010-AC2) — 비어 있으면 예시 표시, Tab = 채움, ↓·'다른 예시' = 다음(끝이면 처음), 글자 입력 = 사라짐.
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import GhostInput, { type GhostExample } from './GhostInput.vue'

const EX: GhostExample[] = [
  { id: 'q1', kind: 'question', title: '끊긴 구간', text: '3번 설비 데이터가 안 와요' },
  { id: 's1', kind: 'sql', title: '신선도', text: 'SELECT equipment_id FROM bronze.heartbeat LIMIT 10' },
  { id: 'q2', kind: 'question', title: '알람', text: '오늘 알람 몇 건?' },
]

function host(multiline = false) {
  const v = ref('')
  const submitted = ref(0)
  const Host = defineComponent({
    setup: () => () => h(GhostInput, { modelValue: v.value, 'onUpdate:modelValue': (x: string) => (v.value = x), onSubmit: () => submitted.value++, examples: EX, multiline, testid: 'gi' }),
  })
  return { w: mount(Host), v, submitted }
}

describe('GhostInput 회색 예시', () => {
  it('비어 있으면 첫 예시를 placeholder로 보인다', () => {
    const { w } = host()
    expect(w.find('[data-testid=gi]').attributes('placeholder')).toBe(EX[0]!.text)
    expect(w.find('[data-testid=gi]').attributes('data-ghost-id')).toBe('q1')
  })
  it('Tab → 예시를 입력칸에 채운다(기본 포커스 이동은 막음)', async () => {
    const { w, v } = host()
    const ev = await w.find('[data-testid=gi]').trigger('keydown', { key: 'Tab' })
    expect(v.value).toBe(EX[0]!.text)
    expect(ev).toBeUndefined() // trigger 반환값 없음 — 아래에서 preventDefault 여부를 따로 본다
  })
  it('Tab은 preventDefault, 입력이 있으면 Tab을 가로채지 않는다', async () => {
    const { w, v } = host()
    const el = w.find('[data-testid=gi]').element as HTMLInputElement
    const e1 = new KeyboardEvent('keydown', { key: 'Tab', cancelable: true })
    el.dispatchEvent(e1)
    expect(e1.defaultPrevented).toBe(true)
    await w.vm.$nextTick()
    expect(v.value).toBe(EX[0]!.text)
    const e2 = new KeyboardEvent('keydown', { key: 'Tab', cancelable: true })
    el.dispatchEvent(e2)
    expect(e2.defaultPrevented).toBe(false)
  })
  it("↓ 와 '다른 예시' 버튼 → 다음 예시, 마지막 뒤에는 처음으로", async () => {
    const { w } = host()
    const input = w.find('[data-testid=gi]')
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(input.attributes('placeholder')).toBe(EX[1]!.text)
    await w.find('[data-testid=gi-next]').trigger('click')
    expect(input.attributes('placeholder')).toBe(EX[2]!.text)
    await w.find('[data-testid=gi-next]').trigger('click')
    expect(input.attributes('placeholder')).toBe(EX[0]!.text)
  })
  it('다른 예시로 바꾼 뒤 Tab → 그 예시를 채운다', async () => {
    const { w, v } = host(true)
    const ta = w.find('textarea[data-testid=gi]')
    await ta.trigger('keydown', { key: 'ArrowDown' })
    await ta.trigger('keydown', { key: 'Tab' })
    expect(v.value).toBe(EX[1]!.text)
  })
  it('글자를 치면 예시가 사라지고(placeholder 빈 값) 다른 예시 버튼은 잠긴다', async () => {
    const { w } = host()
    await w.find('[data-testid=gi]').setValue('E')
    expect(w.find('[data-testid=gi]').attributes('placeholder')).toBe('')
    expect(w.find('[data-testid=gi]').attributes('data-ghost-id')).toBeUndefined()
    expect(w.find('[data-testid=gi-next]').attributes('disabled')).toBeDefined()
  })
  it('여러 줄이면 Ctrl+Enter → submit', async () => {
    const { w, submitted } = host(true)
    await w.find('textarea').setValue('SELECT 1')
    await w.find('textarea').trigger('keydown', { key: 'Enter', ctrlKey: true })
    expect(submitted.value).toBe(1)
  })
})
