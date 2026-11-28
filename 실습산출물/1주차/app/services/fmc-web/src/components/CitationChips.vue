<!--
  출처 칩 — citation 이벤트(chat.yaml CitationEvent)마다 칩 1개. 누르면 인용 문장(snippet)과 출처 주소를 펼친다.
  구성 참고: 리테일 web/src/components/CitationChips.vue(J-6) — FMC 화면 스타일(ISA-101 회색)에 맞춰 새로 씀.
  source_type: path_status(경로 상태) · alert(알람) · query(실행한 SQL 결과) · protocol(프로토콜 문서) · guide
-->
<script setup lang="ts">
import { ref } from 'vue'
import type { Citation } from '@/stores/chat'

defineProps<{ citations: Citation[] }>()
const open = ref('')

const KIND: Record<string, string> = { path_status: '경로', alert: '알람', query: 'SQL', protocol: '문서', guide: '안내' }
function host(u?: string) {
  if (!u) return ''
  try {
    return new URL(u).hostname
  } catch {
    return u
  }
}
</script>

<template>
  <div v-if="citations.length" class="cites" data-testid="citation-list">
    <span class="muted">출처</span>
    <button
      v-for="c in citations"
      :key="c.id"
      type="button"
      class="chip"
      :class="[c.source_type, { open: open === c.id }]"
      :data-source-type="c.source_type"
      data-testid="citation-chip"
      @click="open = open === c.id ? '' : c.id"
    ><span class="kind">{{ KIND[c.source_type] ?? c.source_type }}</span> [{{ c.id }}] {{ c.title }}</button>
  </div>
  <template v-for="c in citations" :key="`s-${c.id}`">
    <div v-if="open === c.id" class="snippet" data-testid="citation-snippet">
      <strong v-if="c.url" :title="c.url">{{ host(c.url) }}</strong> {{ c.snippet ?? c.title }}
    </div>
  </template>
</template>

<style scoped>
.cites { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 4px; font-size: var(--fs-cell); }
.chip { padding: 0 8px; background: transparent; }
.chip .kind { font-weight: 600; }
.chip.open { border-color: var(--ink); font-weight: 600; }
.snippet { margin-top: 4px; padding: 2px 0 2px 10px; border-left: 2px solid var(--ink); font-size: var(--fs-cell); }
</style>
