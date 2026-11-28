<!--
  SCR-03 질문 창 — 질문 4가지(README §2): ① 끊긴 구간 진단 ② 알람 건수 조회(NL2SQL) ③ 프로토콜 설명(RAG) ④ 쓰기 요청 차단.
  목업 SSE(src/api/mock.ts streamChat)가 이벤트 5종(agent·citation·token·done·error, FMC-F006-AC1)을 흘려보낸다.
  W1-P3-06: 입력칸이 비면 회색 예시(질문·SQL 번갈아, Tab 채우기·↓/'다른 예시' 순환, FMC-F010-AC2).
  W1-P4-05 실제 모드: POST /api/chat/stream(SSE) → 토큰 이어 붙이기, agent 상태 칩, 출처 칩, 실행한 SQL 접이식, 차단 메시지, 오류 재시도.
  구성 참고: 리테일 SCR-01 고객 채팅의 구성요소(말풍선·출처 칩·처리 과정·대표 질문, 실습산출물/1주차/app/tools/gen_screen_spec_pptx.py SCREENS) — 코드는 새로 씀.
-->
<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { api, apiMode, QUESTIONS } from '@/api'
import type { SqlExample } from '@/api/types'
import GhostInput from '@/components/GhostInput.vue'
import { useChatStore } from '@/stores/chat'
import AgentChips from '@/components/AgentChips.vue'
import CitationChips from '@/components/CitationChips.vue'
import SqlBlock from '@/components/SqlBlock.vue'
import Splitter from '@/components/Splitter.vue'
import ResetSizes from '@/components/ResetSizes.vue'
import { useSizes } from '@/composables/useResize'

/* 칸 크기(W1-P3-06 S): 대화 | 대표 질문·처리 과정 폭 — 분할선, 'fmc-web.chat.*'에 기억 */
const SIZES = 'fmc-web.chat'
const sizes = useSizes(SIZES)
const SIDE_W = 380
const SIDE_MIN = 170
const CHAT_MIN = 240
/** 최대 폭은 창 폭으로 깎지 않는다(좁은 창에서 분할선이 잠기지 않게) — 넓히면 .chat-pad 상자가 가로 스크롤 */
const SIDE_MAX = Math.max(SIDE_W * 2, 600)
const sideW = sizes.size('side-w', SIDE_W, SIDE_MIN, SIDE_MAX)

const chat = useChatStore()
const input = ref('')
const logEl = ref<HTMLElement | null>(null)

// 회색 예시(FMC-F010-AC2): 질문·SQL을 번갈아(질문 창은 두 종류 모두, W1-P3-06 §5)
const examples = ref<SqlExample[]>([])
onMounted(async () => {
  try {
    examples.value = await api.sqlExamples()
  } catch {
    examples.value = []
  }
})
const ghostList = computed(() => {
  const q = examples.value.filter((x) => x.kind === 'question')
  const s = examples.value.filter((x) => x.kind === 'sql')
  const out: SqlExample[] = []
  for (let i = 0; i < Math.max(q.length, s.length); i++) {
    if (q[i]) out.push(q[i]!)
    if (s[i]) out.push(s[i]!)
  }
  return out.map((x) => ({ id: x.id, title: x.title, text: x.text, kind: x.kind }))
})

const last = computed(() => [...chat.messages].reverse().find((m) => m.role === 'assistant'))

async function send(text = input.value) {
  input.value = ''
  await chat.ask(text)
}
const hopState = (s: string) => (s === '끊김' ? 'comm' : s === '지연' ? 'delayed' : undefined)

watch(
  () => chat.messages.map((m) => m.text.length).join(','),
  async () => {
    await nextTick()
    if (logEl.value) logEl.value.scrollTop = logEl.value.scrollHeight // scrollTo 대신(jsdom 에 없음) — 동작 같음
  },
)
</script>

<template>
  <div class="chat-pad pane-scroll">
  <div class="grid" :style="{ gridTemplateColumns: `minmax(${CHAT_MIN}px, 1fr) 10px ${sideW}px`, minWidth: `${sideW + 10 + CHAT_MIN}px` }">
    <section class="panel chat">
      <div ref="logEl" class="log" data-testid="chat-log">
        <p v-if="!chat.messages.length" class="muted empty">대표 질문 선택 또는 직접 입력.{{ apiMode === 'mock' ? ' 목업은 대표 질문 4가지만 답함.' : '' }}</p>
        <template v-for="m in chat.messages" :key="m.id">
          <div v-if="m.role === 'user'" class="msg user" data-testid="msg-user">
            <span class="who-col muted">질문</span>
            <span class="body">{{ m.text }}</span>
          </div>
          <div v-else class="msg bot" data-testid="msg-assistant" :class="{ blocked: !!m.done?.refusal }">
            <span class="who-col muted">답</span>
            <div class="body">
              <div class="who small">
                <strong>FMC 답변</strong>
                <span class="virtual-tag" data-testid="msg-virtual-badge">가상 데이터</span>
                <span v-if="m.done" class="muted">경로 {{ m.done.route.join(' → ') }} · 첫 글자 {{ m.done.latency_ms?.ttft }} ms · 전체 {{ m.done.latency_ms?.total }} ms</span>
                <span v-if="m.done?.needs_review" class="review" data-testid="needs-review">확인 필요</span>
              </div>
              <AgentChips :steps="m.steps" />
              <div class="text">{{ m.text }}<span v-if="m.streaming" class="cursor" data-testid="stream-cursor">▍</span></div>

              <!-- ① 진단: 구간 상태 -->
              <div v-if="m.done?.x_path_table" class="hops" data-testid="diag-hops">
                <span v-for="r in m.done.x_path_table.rows" :key="r[0]" class="dh" :data-state="hopState(r[3] ?? '')">
                  {{ r[0] }} · {{ r[1] }} · {{ r[3] }}
                </span>
              </div>

              <!-- ② NL2SQL: 실행한 SQL과 결과 -->
              <SqlBlock v-if="m.done?.sql && !m.done.refusal" :sql="m.done.sql" :result="m.done.x_sql_result" />

              <!-- ④ 차단 -->
              <div v-if="m.done?.refusal" class="block" data-testid="block-message">
                <strong>차단 — {{ m.done.refusal.kind === 'sql_rejected' ? 'SQL 검사기' : '근거 없음' }}</strong>
                <span class="why" data-testid="block-reason">거절 사유: {{ m.done.refusal.reason }}<template v-if="m.done.sql"> · 요청 SQL <code>{{ m.done.sql }}</code></template></span>
                <span class="small muted">차단 주체: 검사기·읽기 전용 계정(ADR-204), 프롬프트 아님</span>
              </div>

              <!-- 출처 -->
              <CitationChips :citations="m.citations" />
              <div v-if="m.error" class="err" data-testid="chat-error">
                오류: {{ m.error }}
                <button type="button" class="retry" data-testid="chat-retry" :disabled="chat.busy" @click="chat.retry(m.id)">다시 시도</button>
              </div>
            </div>
          </div>
        </template>
      </div>
      <form class="input" @submit.prevent="send()">
        <GhostInput v-model="input" :examples="ghostList" testid="chat-input" label="질문 입력" :maxlength="2000" :disabled="chat.busy" />
        <button class="primary" type="submit" data-testid="chat-send" :disabled="chat.busy || !input.trim()">보내기</button>
      </form>
    </section>

    <Splitter v-model="sideW" axis="x" :sign="-1" :min="SIDE_MIN" :max="SIDE_MAX" :def="SIDE_W" label="대화 | 대표 질문 폭" testid="chat-split" />
    <aside class="panel side box-scroll">
      <div class="side-head"><h2>대표 질문 4가지</h2><ResetSizes :prefix="SIZES" /></div>
      <div class="suggs">
        <button
          v-for="q in QUESTIONS"
          :key="q.id"
          class="sugg"
          data-testid="suggestion-chip"
          :disabled="chat.busy"
          @click="send(q.text)"
        >
          <span class="small muted">{{ q.label }}</span>
          <span>{{ q.text }}</span>
        </button>
      </div>
      <h2 class="gap">처리 과정 (마지막 답)</h2>
      <ol class="steps" data-testid="agent-steps">
        <li v-for="(s, i) in last?.steps ?? []" :key="i" :class="s.status">
          <code>{{ s.node }}</code> {{ s.status === 'start' ? '시작' : '끝' }} — {{ s.detail }}
        </li>
      </ol>
      <h2 class="gap">SSE 이벤트 수 (누적)</h2>
      <table class="grid-table counts" data-testid="sse-counts">
        <tbody>
          <tr v-for="(n, k) in chat.counts" :key="k"><td><code>{{ k }}</code></td><td class="num">{{ n }}</td></tr>
        </tbody>
      </table>
      <p class="small muted" data-testid="chat-route">POST /api/chat/stream (SSE) · {{ apiMode === 'mock' ? '목업: 브라우저 안에서 같은 순서로 재현' : '실제: api-gateway → chat-service → fmc-agent' }}</p>
    </aside>
  </div>
  </div>
</template>

<style scoped>
/* 높이 = 창 높이 - 상단 바·시연 줄(--chrome-h, App.vue가 잼 — 좁은 창에서 줄 수가 늘어도 맞음) */
.chat-pad { padding: 8px 16px; height: calc(100dvh - var(--chrome-h, 106px)); min-height: 420px; }
.grid { display: grid; grid-template-columns: minmax(0, 1fr) 10px 380px; gap: 0; height: 100%; }
/* 좁은 칸에서는 [기본 크기로]가 제목 아래 줄로(제목이 한 글자씩 꺾이지 않게) */
.side-head { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 4px 8px; }
.side-head h2 { flex: 1 1 auto; min-width: 9em; }
.chat { display: flex; flex-direction: column; min-height: 0; }
.log { flex: 1; overflow-y: auto; display: flex; flex-direction: column; padding-right: 4px; }
.empty { margin: auto; }
/* 대화: 말풍선 대신 기록 행(왼쪽 구분 칸 + 1px 구분선). 본문 16px */
.msg { display: grid; grid-template-columns: 40px minmax(0, 1fr); gap: 8px; padding: 3px 0; border-bottom: 1px solid var(--line-soft); line-height: 1.45; }
.msg.user .body { font-weight: 600; }
.msg.bot.blocked .body { border-left: 3px solid var(--bad); padding-left: 10px; }
.who { display: flex; flex-wrap: wrap; gap: 2px 10px; align-items: center; font-size: var(--fs-meta); }
.who strong { white-space: nowrap; }
.who strong { font-size: var(--fs-cell); }
/* 답은 개조식(줄마다 '- 항목') — 줄바꿈을 살린다(W1-P3-06 N) */
.msg .text { white-space: pre-line; }
.cursor { color: var(--ink); }
.hops { display: flex; flex-wrap: wrap; gap: 4px 6px; margin-top: 4px; font-size: var(--fs-cell); }
.dh { padding: 0 8px; border: 1px solid var(--line); }
.block { display: flex; flex-direction: column; margin-top: 4px; color: var(--bad); }
.block .why { color: var(--ink); font-size: var(--fs-cell); }
.err { color: var(--bad); display: flex; align-items: center; gap: 8px; }
.retry { padding: 0 10px; }
.review { padding: 0 6px; border: 1px solid var(--hold); color: var(--hold); }
.input { display: flex; gap: 8px; margin-top: 6px; align-items: flex-start; }
.input > button { margin-top: 1px; padding: 6px 16px; }
.side { display: flex; flex-direction: column; gap: 4px; min-height: 0; }
.side .gap { margin-top: 12px; }
.suggs { display: flex; flex-direction: column; }
.sugg { white-space: normal; display: flex; flex-direction: column; align-items: flex-start; width: 100%; text-align: left; padding: 5px 8px; background: transparent; border: 0; border-bottom: 1px solid var(--line-soft); border-radius: 0; }
.sugg:hover:not(:disabled) { background: var(--sel); }
.steps { margin: 0; padding-left: 22px; font-size: var(--fs-cell); }
.counts td { padding: 2px 8px; }
</style>
