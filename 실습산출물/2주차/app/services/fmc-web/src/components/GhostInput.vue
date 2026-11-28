<!--
  회색 예시 입력칸(FMC-F010-AC2) — 질문 창(SCR-03)·SQL 창(SCR-05) 공용.
  입력칸이 비어 있으면 예시 1개를 회색(placeholder, --ghost #666 — 패널 위 4.8:1)으로 보인다.
    Tab        = 그 예시를 입력칸에 채움
    ↓ · '다른 예시' = 다음 예시(끝이면 처음으로)
    글자 입력   = 예시 사라짐(placeholder 기본 동작)
  여러 줄(multiline)이면 textarea(고정폭 글꼴, Ctrl/⌘+Enter = submit), 한 줄이면 input(Enter = 바깥 form submit).
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'

export interface GhostExample { id: string; title: string; text: string; kind?: string; purpose?: string }

const props = withDefaults(
  defineProps<{ modelValue: string; examples: GhostExample[]; multiline?: boolean; testid?: string; disabled?: boolean; rows?: number; label?: string; maxlength?: number }>(),
  { multiline: false, testid: 'ghost-input', disabled: false, rows: 6, label: '입력', maxlength: 4000 },
)
const emit = defineEmits<{ 'update:modelValue': [v: string]; submit: []; accept: [ex: GhostExample] }>()

const idx = ref(0)
watch(() => props.examples.length, () => { if (idx.value >= props.examples.length) idx.value = 0 })
const current = computed<GhostExample | undefined>(() => props.examples[idx.value])
const empty = computed(() => props.modelValue === '')
const ghost = computed(() => (empty.value ? current.value?.text ?? '' : ''))

function next() {
  if (!props.examples.length) return
  idx.value = (idx.value + 1) % props.examples.length
}
function accept() {
  const ex = current.value
  if (!ex) return
  emit('update:modelValue', ex.text)
  emit('accept', ex)
}
function onKey(e: KeyboardEvent) {
  if (empty.value && e.key === 'Tab' && !e.shiftKey && current.value) {
    e.preventDefault()
    accept()
  } else if (empty.value && e.key === 'ArrowDown') {
    e.preventDefault()
    next()
  } else if (props.multiline && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    e.preventDefault()
    emit('submit')
  }
}
const onInput = (e: Event) => emit('update:modelValue', (e.target as HTMLInputElement | HTMLTextAreaElement).value)
defineExpose({ next, accept, idx })
</script>

<template>
  <div class="ghost" :class="{ multi: multiline }">
    <textarea
      v-if="multiline"
      :value="modelValue"
      :placeholder="ghost"
      :rows="rows"
      :disabled="disabled"
      :maxlength="maxlength"
      :aria-label="label"
      spellcheck="false"
      class="field mono"
      :data-testid="testid"
      :data-ghost-id="empty ? current?.id : undefined"
      @input="onInput"
      @keydown="onKey"
    />
    <input
      v-else
      :value="modelValue"
      :placeholder="ghost"
      :disabled="disabled"
      :maxlength="maxlength"
      :aria-label="label"
      class="field"
      :data-testid="testid"
      :data-ghost-id="empty ? current?.id : undefined"
      @input="onInput"
      @keydown="onKey"
    />
    <div class="hint small">
      <template v-if="empty && current">
        <span class="muted">예시 {{ idx + 1 }}/{{ examples.length }}<template v-if="current.kind"> · {{ current.kind === 'sql' ? 'SQL' : '질문' }}</template> · {{ current.title }}</span>
        <span class="keys"><kbd>Tab</kbd> 채우기 · <kbd>↓</kbd> 다른 예시</span>
      </template>
      <span v-else class="muted">입력칸을 비우면 예시가 다시 보임</span>
      <button type="button" class="next" :data-testid="`${testid}-next`" :disabled="!empty || examples.length < 2" @click="next">다른 예시</button>
    </div>
  </div>
</template>

<style scoped>
.ghost { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 0; }
.field { width: 100%; padding: 6px 10px; }
.field.mono { font-family: Menlo, Consolas, monospace; font-size: var(--fs-cell); line-height: 1.45; resize: vertical; }
/* 회색 예시는 기울임으로도 구분한다 — 패널(#ebebeb) 위 4.5:1을 지키려면 더 옅게 못 해서, 빈 칸인데 SQL이 채워진 것처럼 보이지 않게(W1-P3-06 E) */
.field::placeholder { color: var(--ghost); opacity: 1; font-style: italic; }
.hint { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; min-height: 30px; }
/* 줄이 모자라면 칸째 다음 줄로(한 글자씩 꺾지 않게 — W1-P3-06 S) */
.hint > .muted { min-width: 12em; }
.keys { white-space: nowrap; }
.keys { color: var(--muted); }
kbd { font: inherit; border: 1px solid var(--line); padding: 0 4px; }
.next { margin-left: auto; padding: 2px 10px; }
</style>
