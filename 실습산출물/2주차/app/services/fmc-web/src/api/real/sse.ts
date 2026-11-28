/**
 * 출처: 실습산출물/1주차/app/services/web/src/api/real/sse.ts (리테일, J-6 복사 — 출처 종류 집합만 FMC 계약으로 바꿈)
 *
 * SSE(text/event-stream) 파서 — fetch 응답 본문을 읽어 이벤트 단위로 나눈다(W1-P4-05).
 *
 * EventSource는 GET만 지원하므로 POST /api/chat/stream 은 fetch + ReadableStream으로 직접 읽는다.
 * 줄 형식(아키텍처 설계서 §5, agent.yaml·chat.yaml StreamEvent):
 *   event: <이름>\n          ← agent | token | citation | done | error
 *   data: <JSON 한 줄>\n
 *   \n                      ← 빈 줄이 이벤트 경계
 *   : keep-alive            ← ':'로 시작하는 줄은 주석(chat-service가 15초마다 보냄), 무시한다
 *
 * 네트워크는 바이트를 아무 데서나 끊어 보낸다. 그래서
 *   - 한 이벤트가 여러 청크로 나뉘어 와도(줄 중간, 심지어 UTF-8 한 글자 중간) 이어 붙여 재조립하고
 *   - 한 청크에 이벤트 여러 개가 들어 있으면 모두 꺼내고
 *   - 줄 끝은 LF·CRLF·CR 모두 허용한다(CRLF의 \r 과 \n 이 서로 다른 청크로 갈라져도 빈 줄로 착각하지 않는다)
 * 위 처리는 문자열 단위 증분 파서 SseParser가 맡고, readSse는 바이트 → 문자열 디코딩만 한다.
 * 단위 테스트: src/api/real/sse.test.ts
 *
 * FMC 실측(W1-P4-E2E): chat-service 는 `event:agent` / `data:{...}` 처럼 콜론 뒤 공백 없이 보낸다 — 표준대로 둘 다 받는다.
 */
import type { CitationEvent, StreamEvent } from '../types'

type SourceType = CitationEvent['source_type']

export interface RawSseEvent {
  event: string
  data: string
}

/**
 * 증분 SSE 파서. push(텍스트 조각)마다 완성된 이벤트만 돌려주고, 덜 온 부분은 버퍼에 남긴다.
 * (SSE 표준: https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation)
 */
export class SseParser {
  /** 아직 줄 끝을 못 만난 문자열 */
  private buffer = ''
  /** 직전 조각이 '\r'로 끝났는지 — 다음 조각 첫 글자가 '\n'이면 CRLF 한 쌍이므로 건너뛴다 */
  private pendingCR = false
  private first = true
  private eventName = ''
  private dataLines: string[] = []

  push(chunk: string): RawSseEvent[] {
    let text = chunk
    if (this.first && text.length > 0) {
      // 스트림 맨 앞 BOM 제거(표준)
      if (text.charCodeAt(0) === 0xfeff) text = text.slice(1)
      this.first = false
    }
    if (text.length === 0) return [] // 잘린 UTF-8 글자만 온 경우 디코더가 빈 문자열을 준다 — 상태 유지
    if (this.pendingCR && text.startsWith('\n')) text = text.slice(1)
    this.pendingCR = false

    this.buffer += text
    const out: RawSseEvent[] = []
    // 줄 끝(\r\n | \n | \r)을 찾을 때마다 한 줄씩 처리한다
    let start = 0
    for (let i = 0; i < this.buffer.length; i++) {
      const ch = this.buffer[i]
      if (ch !== '\n' && ch !== '\r') continue
      const line = this.buffer.slice(start, i)
      if (ch === '\r') {
        if (i + 1 < this.buffer.length) {
          if (this.buffer[i + 1] === '\n') i++ // CRLF
        } else {
          this.pendingCR = true // 조각 끝의 \r — 짝 \n 은 다음 조각에 올 수 있다
        }
      }
      start = i + 1
      const ev = this.processLine(line)
      if (ev) out.push(ev)
    }
    this.buffer = this.buffer.slice(start)
    return out
  }

  /** 스트림이 끝났을 때 호출. 빈 줄 없이 끝난 마지막 이벤트도 내보낸다(관대한 처리). */
  flush(): RawSseEvent[] {
    const out: RawSseEvent[] = []
    if (this.buffer) {
      const ev = this.processLine(this.buffer)
      if (ev) out.push(ev)
      this.buffer = ''
    }
    const last = this.dispatch()
    if (last) out.push(last)
    return out
  }

  /** 줄 하나를 해석한다. 빈 줄이면 지금까지 모은 필드로 이벤트 하나를 만든다. */
  private processLine(line: string): RawSseEvent | null {
    if (line === '') return this.dispatch()
    if (line.startsWith(':')) return null // 주석(keep-alive)
    const idx = line.indexOf(':')
    const field = idx < 0 ? line : line.slice(0, idx)
    let value = idx < 0 ? '' : line.slice(idx + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') this.eventName = value
    else if (field === 'data') this.dataLines.push(value)
    // id·retry 및 모르는 필드는 쓰지 않으므로 무시한다
    return null
  }

  private dispatch(): RawSseEvent | null {
    const ev = this.dataLines.length ? { event: this.eventName || 'message', data: this.dataLines.join('\n') } : null
    this.eventName = ''
    this.dataLines = []
    return ev
  }
}

/** 바이트 스트림 → { event, data } 원시 이벤트. TextDecoder(stream:true)가 잘린 UTF-8 글자를 이어 준다. */
export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<RawSseEvent> {
  const reader = body.getReader()
  const decoder = new TextDecoder('utf-8')
  const parser = new SseParser()
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      for (const ev of parser.push(decoder.decode(value, { stream: true }))) yield ev
    }
    for (const ev of parser.push(decoder.decode())) yield ev
    for (const ev of parser.flush()) yield ev
  } finally {
    // 소비자가 중간에 멈추면(break·return) 연결도 끊는다
    reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}

const EVENT_TYPES = new Set(['agent', 'token', 'citation', 'done', 'error'])
// FMC 계약(chat.yaml CitationEvent.source_type)
const SOURCE_TYPES = new Set<SourceType>(['path_status', 'alert', 'query', 'protocol', 'guide'])

/**
 * 원시 이벤트 → 타입이 있는 StreamEvent. 해석할 수 없으면 null(호출자는 건너뛴다).
 *
 * - data가 JSON이 아니거나 객체가 아니면 null(잘못된 이벤트 하나 때문에 답변 전체를 잃지 않게).
 * - 이벤트 종류는 SSE event 이름을 우선하고, 없으면 data.type을 본다.
 * - citation 호환: 계약(chat.yaml)은 type="citation" + source_type="protocol" 형태지만,
 *   아키텍처 설계서 §5 표 형식(type="protocol")처럼 출처 종류를 type에 적었다. 후자가 오면 source_type으로 옮긴다.
 * - 필수 필드(token.text, citation.id, agent.node)가 없으면 null.
 */
export function toStreamEvent(raw: RawSseEvent): StreamEvent | null {
  let obj: unknown
  try {
    obj = JSON.parse(raw.data)
  } catch {
    console.warn(`[sse] JSON이 아닌 data를 건너뜀 (event=${raw.event})`)
    return null
  }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null
  const o = obj as Record<string, unknown>
  const declared = typeof o.type === 'string' ? o.type : undefined
  const type = EVENT_TYPES.has(raw.event) ? raw.event : declared && EVENT_TYPES.has(declared) ? declared : undefined
  if (!type) return null

  if (type === 'citation') {
    if (typeof o.source_type !== 'string' && declared && SOURCE_TYPES.has(declared as SourceType)) o.source_type = declared
    if (typeof o.id !== 'string' || !o.id) return null
    if (typeof o.title !== 'string') o.title = o.id
  }
  if (type === 'token' && typeof o.text !== 'string') return null
  if (type === 'agent' && typeof o.node !== 'string') return null
  if (type === 'done' && !Array.isArray(o.route)) o.route = []
  o.type = type
  return o as unknown as StreamEvent
}
