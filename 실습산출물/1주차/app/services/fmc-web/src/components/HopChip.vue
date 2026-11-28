<!--
  수집 경로 구간 칩(SCR-01 경로 띠) — 끊김(comm)이면 data-state="comm"(네이비, comm.css), 지연이면 data-state="delayed"(네이비 점선).
  blink=true 이면 끊김일 때 .blink(점멸)도 단다. 정상은 글자만(회색 바탕·흰 글자 금지 — FMC-F008-AC1).
  W1-P3-06 S: 줄이 모자라면 칩째 다음 줄로(flex: 1 0 auto — 글자보다 좁아지지 않음).
  W1-P4-05: MonitorView 경로 띠에서 분리(색 클래스 단위 테스트용). 스타일은 MonitorView 의 .hop 규칙을 옮김.
  W1-P3-06 L: unknown = 확인 불가(상류 끊김·상류 지연, 서버 note) — 원인 구간에 가려 판정 불가. data-state="unknown", 중립 점선 테두리·보조 글자(네이비·적색 아님, 점멸 없음).
-->
<script setup lang="ts">
import type { Hop, HopState } from '@/api/types'
import { computed } from 'vue'
import { unknownNote } from '@/api/real/adapt'

const props = withDefaults(defineProps<{ hop: Hop; blink?: boolean; cause?: HopState | null }>(), { blink: false, cause: null })
/** 확인 불가 글자 = 서버 note(W1-P3-06 N). note 가 없을 때만 원인 구간 상태(cause)로 상류 끊김·지연을 고른다 */
const unk = computed(() => unknownNote(props.hop, props.cause))
</script>

<template>
  <span
    class="hop"
    :class="{ blink: blink && hop.state === 'comm' }"
    :data-state="hop.state === 'ok' ? undefined : hop.state"
    data-testid="path-hop"
    :title="hop.state === 'unknown' ? `${hop.label} — ${unk.full}: 원인 구간에 가려 이 구간 상태를 알 수 없음` : hop.label"
  >
    <strong>{{ hop.id }}</strong>
    <template v-if="hop.state === 'unknown'">
      <span class="unk">{{ unk.main }}</span>
      <span v-if="unk.sub" class="unk-note">{{ unk.sub }}</span>
    </template>
    <span v-else :class="{ muted: hop.state === 'ok' }">{{ hop.age_s }} / {{ hop.expected_s }}</span>
  </span>
</template>

<style scoped>
.hop { flex: 1 0 auto; display: flex; flex-direction: column; padding: 4px 8px; border: 1px solid transparent; border-left-color: var(--line-soft); min-width: 0; font-size: var(--fs-cell); white-space: nowrap; }
.hop strong { font-size: var(--fs-body); }
/* 확인 불가(상류 끊김·지연): 중립 — 보조 글자 + 점선 테두리. 원인 구간(네이비 점멸)과 헷갈리지 않게 색·바탕 없음 */
.hop[data-state="unknown"] { border: 1px dashed var(--muted); color: var(--muted); }
.hop[data-state="unknown"] strong { color: var(--ink); }
.unk { font-weight: 600; }
.unk-note { font-size: var(--fs-meta); }
</style>
