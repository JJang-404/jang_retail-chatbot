/**
 * 질문 창 상태 — 메시지 목록과 SSE 이벤트 기록(이벤트 5종 개수).
 * W1-P4-05: 대화 이어 가기(done.conversation_id), agent 상태 칩(노드별 진행 중/끝), 오류 재시도(retry).
 */
import { defineStore } from 'pinia'
import { reactive, ref } from 'vue'
import { api } from '@/api'
import type { CitationEvent, DoneEvent, StreamEvent } from '@/api/types'

export type Citation = Omit<CitationEvent, 'type'>
export interface AgentStep { node: string; status: 'start' | 'end'; detail?: string }
export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  text: string
  streaming: boolean
  citations: Citation[]
  steps: AgentStep[]
  /** 이 답의 질문(재시도용) */
  question?: string
  done?: DoneEvent
  error?: string
  errorCode?: string
}

/** agent 이벤트 목록 → 칩(노드 순서대로, 같은 노드가 다시 시작되면 칩을 하나 더) */
export function agentChips(steps: AgentStep[]): { node: string; state: 'running' | 'done' }[] {
  const out: { node: string; state: 'running' | 'done' }[] = []
  for (const s of steps) {
    if (s.status === 'start') out.push({ node: s.node, state: 'running' })
    else {
      const open = [...out].reverse().find((c) => c.node === s.node && c.state === 'running')
      if (open) open.state = 'done'
      else out.push({ node: s.node, state: 'done' })
    }
  }
  return out
}

export const useChatStore = defineStore('chat', () => {
  const messages = ref<ChatMessage[]>([])
  const busy = ref(false)
  const conversationId = ref<string | undefined>(undefined)
  const counts = reactive<Record<StreamEvent['type'], number>>({ agent: 0, citation: 0, token: 0, done: 0, error: 0 })
  let seq = 0

  /** 답 한 개를 스트림으로 채운다. 실제 클라이언트는 예외 대신 error 이벤트로 끝낸다(chatReal.ts) */
  async function fill(msg: ChatMessage, text: string) {
    try {
      for await (const ev of api.streamChat(text, { conversationId: conversationId.value })) {
        counts[ev.type]++
        if (ev.type === 'agent') msg.steps.push({ node: ev.node, status: ev.status, detail: ev.detail })
        else if (ev.type === 'citation') {
          const { type: _t, ...c } = ev
          msg.citations.push(c)
        } else if (ev.type === 'token') msg.text += ev.text
        else if (ev.type === 'done') {
          msg.done = ev
          if (ev.conversation_id) conversationId.value = ev.conversation_id
        } else if (ev.type === 'error') {
          msg.error = `${ev.code}: ${ev.message}${ev.request_id ? ` (요청 ${ev.request_id})` : ''}`
          msg.errorCode = ev.code
        }
      }
    } catch (e) {
      counts.error++
      msg.error = String(e)
    } finally {
      msg.streaming = false
    }
  }

  async function ask(text: string) {
    if (busy.value || !text.trim()) return
    busy.value = true
    messages.value.push({ id: ++seq, role: 'user', text, streaming: false, citations: [], steps: [] })
    messages.value.push({ id: ++seq, role: 'assistant', text: '', streaming: true, citations: [], steps: [], question: text })
    try {
      await fill(messages.value[messages.value.length - 1]!, text)
    } finally {
      busy.value = false
    }
  }

  /** 오류로 끝난 답을 같은 질문으로 다시 받는다(그 답 자리를 비우고 다시 채움) */
  async function retry(id: number) {
    const msg = messages.value.find((m) => m.id === id)
    if (busy.value || !msg?.question) return
    busy.value = true
    Object.assign(msg, { text: '', streaming: true, citations: [], steps: [], done: undefined, error: undefined, errorCode: undefined })
    try {
      await fill(msg, msg.question)
    } finally {
      busy.value = false
    }
  }

  return { messages, busy, counts, conversationId, ask, retry }
})
