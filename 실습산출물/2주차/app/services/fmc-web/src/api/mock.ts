/**
 * 목업 질문 창 스트림 — src/mock/data/chat.json(질문 4가지 SSE 스크립트).
 * 모니터링·데이터 확인 목업은 src/api/sim/(W1-P3-06 §3 모양, 브라우저 안 시뮬레이터)로 옮겼다.
 */
import chatJson from '@/mock/data/chat.json'
import type { StreamEvent } from './types'

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export const QUESTIONS = chatJson.questions.map((q) => ({ id: q.id, label: q.label, text: q.text }))

/** 목업 SSE — 질문 글자가 대표 질문과 같으면 그 스크립트, 아니면 되묻기(FMC-F006-AC2 흉내) */
export async function* streamChat(text: string): AsyncGenerator<StreamEvent> {
  const q = chatJson.questions.find((x) => x.text === text.trim())
  if (!q) {
    yield { type: 'agent', node: 'router', status: 'end', detail: '의도 점수 0.6 미만 → 되묻기' }
    yield { type: 'token', text: '어느 쪽을 원하시나요? (목업은 대표 질문 4가지만 답합니다)' }
    yield { type: 'done', route: ['router', 'clarify'], simulated: true, clarify: { options: ['수집 끊김 진단', '알람·지표 조회'] }, latency_ms: { ttft: 300, total: 300 } }
    return
  }
  for (const ev of q.events as StreamEvent[]) {
    if (ev.type === 'token') {
      // 글자를 몇 개씩 잘라 흘려보내 스트리밍처럼 보이게 한다
      for (let i = 0; i < ev.text.length; i += 6) {
        await sleep(12)
        yield { type: 'token', text: ev.text.slice(i, i + 6) }
      }
    } else {
      await sleep(ev.type === 'agent' ? 60 : 30)
      yield ev
    }
  }
}
