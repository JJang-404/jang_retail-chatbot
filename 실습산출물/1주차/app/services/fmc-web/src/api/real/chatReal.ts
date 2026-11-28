/**
 * chat-service 실제 스트림 클라이언트 — api-gateway `POST /api/chat/stream`(W1-P4-05).
 * 출처: 실습산출물/1주차/app/services/web/src/api/real/chatReal.ts (리테일, J-6 복사 후 stream()만 남기고 FMC 계약으로 바꿈)
 *
 * stream()의 약속: **어떤 실패도 예외로 던지지 않고 error 이벤트 하나로 바꿔서 끝낸다.**
 * 그래서 화면(스토어)은 mock/real 구분 없이 이벤트만 보고 오류 문구·재시도 버튼을 그린다.
 *
 *   상황                                           → 내보내는 이벤트
 *   HTTP 4xx/5xx(본문 {code,message,request_id})   → error{code, message, request_id}
 *   HTTP 오류인데 본문이 JSON이 아님                → error{code:"HTTP_<상태>"}
 *   fetch 실패·읽는 중 연결 끊김                    → error{code:"NETWORK_ERROR"}
 *   STREAM_TIMEOUT_MS 안에 끝나지 않음              → error{code:"CLIENT_TIMEOUT"}
 *   done/error 없이 스트림이 끝남                   → error{code:"STREAM_INCOMPLETE"}
 *   호출자가 취소(signal.abort)                     → 아무것도 내보내지 않고 조용히 끝
 *
 * 요청 본문은 계약 ChatRequest(chat.yaml): { message, mode: "operator", conversation_id? }.
 */
import type { ErrorEvent, StreamEvent } from '../types'
import { readSse, toStreamEvent } from './sse'

/**
 * 브라우저 쪽 전체 마감. 한 턴 마감은 fmc-agent 150초·chat-service 170초(W1-P3-01 §3.3)라 그보다 조금 길게 둔다 —
 * 서버가 먼저 error 이벤트로 끝내야 사용자에게 원인(UPSTREAM_TIMEOUT)이 보인다.
 */
export const STREAM_TIMEOUT_MS = 180_000

export interface ChatRequest {
  message: string
  mode: 'operator'
  conversation_id?: string
}

/** HTTP 오류 응답 → error 이벤트. 본문이 계약의 Error JSON이면 그 값을 그대로 쓴다. */
async function httpErrorEvent(res: Response): Promise<ErrorEvent> {
  const requestId = res.headers.get('X-Request-Id') ?? ''
  try {
    const body = (await res.json()) as Partial<ErrorEvent>
    if (body && typeof body.message === 'string') {
      return {
        type: 'error',
        code: body.code ?? `HTTP_${res.status}`,
        message: `${body.message} (HTTP ${res.status})`,
        request_id: body.request_id ?? requestId,
      }
    }
  } catch {
    // 본문이 JSON이 아니면 아래 기본 문구
  }
  return { type: 'error', code: `HTTP_${res.status}`, message: `서버가 HTTP ${res.status}로 응답했습니다`, request_id: requestId }
}

export async function* streamChatReal(req: ChatRequest, signal?: AbortSignal): AsyncGenerator<StreamEvent> {
  const timeout = AbortSignal.timeout(STREAM_TIMEOUT_MS)
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout
  let requestId = ''
  let finished = false

  try {
    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(req),
      signal: combined,
    })
    requestId = res.headers.get('X-Request-Id') ?? ''
    if (!res.ok) {
      yield await httpErrorEvent(res)
      return
    }
    if (!res.body) {
      yield { type: 'error', code: 'STREAM_INCOMPLETE', message: '응답 본문이 비어 있습니다', request_id: requestId }
      return
    }
    for await (const raw of readSse(res.body)) {
      const ev = toStreamEvent(raw)
      if (!ev) continue
      yield ev
      if (ev.type === 'done' || ev.type === 'error') {
        finished = true
        return
      }
    }
  } catch (e) {
    if (signal?.aborted) return
    if (timeout.aborted) {
      yield { type: 'error', code: 'CLIENT_TIMEOUT', message: `${STREAM_TIMEOUT_MS / 1000}초 안에 답변이 끝나지 않았습니다`, request_id: requestId }
    } else {
      const why = e instanceof Error ? e.message : String(e)
      yield { type: 'error', code: 'NETWORK_ERROR', message: `서버 연결이 끊겼습니다 (${why})`, request_id: requestId }
    }
    return
  }
  if (!finished && !signal?.aborted) {
    yield { type: 'error', code: 'STREAM_INCOMPLETE', message: '답변이 끝나기 전에 연결이 닫혔습니다', request_id: requestId }
  }
}
