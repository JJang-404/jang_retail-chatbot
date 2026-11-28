<!--
  공용 분할선(W1-P3-06 S) — 사용자 지시 "박스마다 크기 조절할 수 있는 자율성". 모든 화면의 구역 경계에 같은 손잡이.
    axis 'x' = 세로 선(좌우 폭 조절), 'y' = 가로 선(높이 조절). v-model = 저장 값(useSizes/storedSize — localStorage 기억).
    끌기 · 키보드(세로 선 ←/→, 가로 선 ↑/↓, Shift = 4배, Home = 최소, End = 최대) · 두 번 누름 = 기본값.
    min·max = 지금 창에서 실제로 가능한 범위(부모가 계산) — 끌어도 거기서 멈춘다. 보이는 값은 그 범위로 자른 값.
    sign: 오른쪽·아래로 끌 때 값이 커지면 1(왼쪽 칸 폭·위 칸 높이), 작아지면 -1(오른쪽 칸 폭).
  모양: 평소에도 옅은 선 + 가운데 손잡이 표시(끌 수 있다는 것이 보이게), 가리키거나 끌면 진하게. 색은 회색만(ISA-101).
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { dragHandlers } from '@/composables/useResize'

const props = withDefaults(
  defineProps<{
    modelValue: number
    axis: 'x' | 'y'
    sign?: 1 | -1
    min: number
    max: number
    def: number
    label: string
    testid?: string
    /** 가로 선 가운데 보조 글자(예: '그림 크기 390 · 끌기') */
    text?: string
  }>(),
  { sign: 1, testid: undefined, text: '' },
)
const emit = defineEmits<{ 'update:modelValue': [v: number] }>()

const hi = computed(() => Math.max(props.min, props.max))
const shown = computed(() => Math.round(Math.max(props.min, Math.min(hi.value, props.modelValue))))
const v = computed({
  get: () => shown.value,
  set: (n: number) => emit('update:modelValue', n),
})
const h = dragHandlers(v, { axis: props.axis, sign: props.sign, min: () => props.min, max: () => hi.value, def: props.def })
const keys = computed(() => (props.axis === 'x' ? '←/→' : '↑/↓'))

// 끄는 동안 화면 전체 글자 선택 막기·커서 유지
watch(h.dragging, (d) => document.body.classList.toggle('resizing', d))
onBeforeUnmount(() => document.body.classList.remove('resizing'))
</script>

<template>
  <div
    class="splitter"
    :class="[axis, { dragging: h.dragging.value }]"
    role="separator"
    :aria-orientation="axis === 'x' ? 'vertical' : 'horizontal'"
    :aria-label="label"
    :aria-valuenow="shown"
    :aria-valuemin="min"
    :aria-valuemax="hi"
    :aria-valuetext="`${label} ${shown}px`"
    tabindex="0"
    :title="`끌어서 ${label} 조절(${keys} 키도 됨) · 두 번 누르면 기본`"
    :data-testid="testid"
    :data-def="def"
    :data-sign="sign"
    :data-axis="axis"
    @pointerdown="h.onPointerdown"
    @keydown="h.onKeydown"
    @dblclick="h.onDblclick"
  >
    <span class="bar" />
    <span v-if="text && axis === 'y'" class="txt">{{ text }}</span>
    <span v-else class="knob" />
    <span v-if="text && axis === 'y'" class="bar" />
  </div>
</template>

<style scoped>
.splitter { position: relative; display: flex; align-items: center; justify-content: center; flex: none; touch-action: none; user-select: none; color: var(--muted); }
.splitter:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
/* 세로 선(좌우 폭) */
.splitter.x { width: 10px; align-self: stretch; min-height: 40px; cursor: col-resize; flex-direction: column; }
.splitter.x .bar { position: absolute; top: 0; bottom: 0; left: 4px; width: 2px; background: var(--line-soft); }
.splitter.x .knob { position: sticky; top: 45vh; width: 6px; height: 28px; margin: 12px 0; border-left: 2px dotted var(--muted); border-right: 2px dotted var(--muted); background: var(--panel); }
/* 가로 선(높이) */
.splitter.y { height: 20px; width: 100%; cursor: row-resize; gap: 8px; font-size: var(--fs-foot); line-height: 1; white-space: nowrap; }
.splitter.y .bar { flex: 1 1 auto; height: 0; border-top: 1px dashed var(--line); }
.splitter.y .knob { position: absolute; left: 50%; top: 7px; width: 28px; height: 6px; margin-left: -14px; border-top: 2px dotted var(--muted); border-bottom: 2px dotted var(--muted); }
.splitter.y:not(:has(.txt))::before { content: ''; position: absolute; left: 0; right: 0; top: 9px; border-top: 1px dashed var(--line); }
.splitter.y .txt { flex: none; }
.splitter:hover .bar, .splitter.dragging .bar, .splitter:focus-visible .bar { background: var(--muted); border-top-color: var(--muted); }
.splitter.y:hover .bar, .splitter.y.dragging .bar { border-top: 2px solid var(--muted); }
.splitter:hover, .splitter.dragging { color: var(--ink); }
</style>
