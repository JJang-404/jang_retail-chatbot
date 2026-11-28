<!--
  agent 상태 칩 — agent 이벤트(router·diag_agent·nl2sql_agent·faq_agent·critic·clarify·responder)를 순서대로 칩으로.
  진행 중(start만 옴)은 굵은 테두리 + '…', 끝(end)은 보통 글자. 색은 쓰지 않는다(ISA-101: 색은 이상 상태에만).
-->
<script setup lang="ts">
import { computed } from 'vue'
import { agentChips, type AgentStep } from '@/stores/chat'

const props = defineProps<{ steps: AgentStep[] }>()
const chips = computed(() => agentChips(props.steps))
const KO: Record<string, string> = {
  router: '분류', diag_agent: '경로 진단', nl2sql_agent: 'SQL 조회', faq_agent: '문서 검색', critic: '검수', clarify: '되묻기', responder: '답 정리',
}
</script>

<template>
  <div v-if="chips.length" class="agents" data-testid="agent-chips">
    <span
      v-for="(c, i) in chips"
      :key="i"
      class="ag"
      :class="c.state"
      :data-agent-state="c.state"
      :title="c.node"
      data-testid="agent-chip"
    >{{ KO[c.node] ?? c.node }}{{ c.state === 'running' ? ' …' : '' }}</span>
  </div>
</template>

<style scoped>
.agents { display: flex; flex-wrap: wrap; gap: 4px; margin: 2px 0 4px; font-size: var(--fs-meta); }
.ag { padding: 0 6px; border: 1px solid var(--line); color: var(--muted); }
.ag.running { border: 2px solid var(--ink); color: var(--ink); font-weight: 600; }
</style>
