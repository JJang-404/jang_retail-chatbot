<!--
  전체 ↔ 장비별 전환(W1-P3-06 T 3) — 이력(SCR-04) · 로그(SCR-06) · 전체 알람(SCR-01)이 **같은 모양**으로 쓴다.
    조절 장치는 장비 선택 상자 하나 — 첫 선택지 '전체 · 장비 8대'(= 라인 전부), 나머지는 장비 1대.
    상자의 값은 스토어(scope·selected)에서 바로 나오므로 표와 어긋날 수 없다. 고른 장비는 스토어(useMonitorStore.selected) 하나로 관리해
    화면을 옮겨 다녀도 유지된다(모니터링에서 고른 장비 = 이력·로그에서 고른 장비).
    장비 선택 상자는 **항상 8대 전부**를 보여 주고, 기록이 없는 장비는 '기록 없음'이라고 쓴다.
    장비별일 때 상위 경로(← 전체 › EQP-0n)를 두어 되돌아올 길을 남긴다.
-->
<script setup lang="ts">
import { useMonitorStore } from '@/stores/monitor'

const props = withDefaults(
  defineProps<{
    /** data-testid 접두어(예: 'history' → history-scope-all·history-equipment) */
    id: string
    /** 장비별 기록 수(없으면 '기록 없음') */
    counts: Record<string, number>
    /** 건수 단위 글자 */
    unit?: string
    /** false면 선택지에 건수를 쓰지 않는다(상한이 걸린 목록 — 보이는 수가 장비의 실제 수가 아니다). 기록 없음은 그대로 */
    showCounts?: boolean
  }>(),
  { unit: '건', showCounts: true },
)
const mon = useMonitorStore()
const count = (id: string) => props.counts[id] ?? 0
const countText = (id: string) => (!count(id) ? '기록 없음' : props.showCounts ? `${count(id)}${props.unit}` : '')
/** '전체' 선택지의 값 — 장비 ID와 겹치지 않는다 */
const ALL = 'all'
function pick(e: Event) {
  const v = (e.target as HTMLSelectElement).value
  if (v === ALL) mon.showAll()
  else mon.selectUnit(v)
}
</script>

<template>
  <div class="scope" :data-testid="`${id}-scope`" :data-scope="mon.scope">
    <label>장비
      <select :value="mon.scope === 'all' ? ALL : mon.selected" :data-testid="`${id}-equipment`" @change="pick">
        <option :value="ALL">전체 · 장비 {{ mon.equipmentIds.length }}대</option>
        <option v-for="e in mon.equipmentIds" :key="e" :value="e">{{ countText(e) ? `${e} · ${countText(e)}` : e }}</option>
      </select>
    </label>
    <span class="crumb" :data-testid="`${id}-crumb`">
      <template v-if="mon.scope === 'one'">
        <button type="button" class="up" :data-testid="`${id}-back`" @click="mon.showAll()">전체로</button>
        <span class="sep">›</span>
        <strong>{{ mon.selected }}</strong>
        <span v-if="countText(mon.selected)" class="muted small">{{ countText(mon.selected) }}</span>
      </template>
      <template v-else>전체 · 장비 {{ mon.equipmentIds.length }}대</template>
    </span>
  </div>
</template>

<style scoped>
.scope { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; }
.scope label { display: flex; align-items: center; gap: 6px; }
.crumb { display: flex; align-items: center; gap: 6px; font-size: var(--fs-cell); }
.crumb .up { padding: 2px 10px; font-size: var(--fs-cell); }
.crumb .sep { color: var(--muted); }
</style>
