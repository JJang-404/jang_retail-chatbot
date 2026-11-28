/**
 * SSE 파서·실제 스트림 클라이언트 단위 테스트(W1-P4-05).
 * 출처: 실습산출물/1주차/app/services/web/src/api/real/sse.test.ts (리테일, J-6 복사 후 FMC 계약·실측 원문으로 바꿈)
 *
 * 확인하는 것
 *   1) 한 이벤트가 여러 청크로 나뉘어 와도 재조립(줄 중간·UTF-8 한 글자 중간에서 잘림 포함)
 *   2) 한 청크에 이벤트 여러 개 / ': keep-alive' 주석 무시 / CRLF 혼용
 *   3) 실측 원문(fixtures/*.sse.txt — W1-P4-E2E 에서 게이트웨이로 받은 S1·F2·S4 스트림, `event:x`·`data:{…}` 공백 없음)을
 *      1~7바이트씩 아무 데서나 잘라 넣어도 한 번에 넣은 결과와 같다(이벤트 분할·재조립)
 *   4) streamChatReal: 계약 ChatRequest(mode=operator·conversation_id) POST, HTTP 오류·연결 끊김·done 없는 종료 → error 이벤트
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { StreamEvent } from '../types'
import { streamChatReal } from './chatReal'
import { SseParser, readSse, toStreamEvent, type RawSseEvent } from './sse'
import s1Live from './fixtures/s1_live.sse.txt?raw'
import f2Live from './fixtures/f2_live.sse.txt?raw'
import s4Live from './fixtures/s4_live.sse.txt?raw'

function parseChunks(chunks: string[]): RawSseEvent[] {
  const p = new SseParser()
  const out = chunks.flatMap((c) => p.push(c))
  return [...out, ...p.flush()]
}

function streamOf(parts: (string | Uint8Array)[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder()
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const p of parts) controller.enqueue(typeof p === 'string' ? enc.encode(p) : p)
      controller.close()
    },
  })
}

/** 바이트 배열을 결정적인 크기(1~7바이트)로 자른다 — UTF-8 글자 중간 절단이 반드시 생긴다 */
function byteChunks(text: string): Uint8Array[] {
  const b = new TextEncoder().encode(text)
  const out: Uint8Array[] = []
  for (let i = 0, k = 0; i < b.length; k++) {
    const n = (k % 7) + 1
    out.push(b.slice(i, i + n))
    i += n
  }
  return out
}

async function collect<T>(it: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = []
  for await (const x of it) out.push(x)
  return out
}

const AGENT = 'event:agent\ndata:{"type": "agent", "node": "router", "status": "start"}\n\n'
const TOKEN = 'event:token\ndata:{"type": "token", "text": "설비 "}\n\n'
const DONE = 'event:done\ndata:{"type": "done", "route": ["router", "responder"], "simulated": true, "conversation_id": "c-1"}\n\n'

describe('SseParser', () => {
  it('한 이벤트가 여러 청크로 나뉘어도 재조립한다(콜론 뒤 공백 없는 FMC 형식)', () => {
    const evs = parseChunks(['eve', 'nt:tok', 'en\ndata:{"type": "tok', 'en", "text": "설', '비 "}\n', '\n'])
    expect(evs).toEqual([{ event: 'token', data: '{"type": "token", "text": "설비 "}' }])
  })

  it('한 청크에 들어 있는 여러 이벤트를 모두 꺼낸다', () => {
    expect(parseChunks([AGENT + TOKEN + DONE]).map((e) => e.event)).toEqual(['agent', 'token', 'done'])
  })

  it("': keep-alive' 주석 줄은 무시한다", () => {
    const evs = parseChunks([': keep-alive\n\n', 'event:token\n: keep-alive\ndata:{"text":"a"}\n\n'])
    expect(evs).toEqual([{ event: 'token', data: '{"text":"a"}' }])
  })

  it('CRLF·LF 혼용, \\r 과 \\n 이 다른 청크로 갈라져도 빈 줄로 착각하지 않는다', () => {
    const evs = parseChunks(['event: token\r\ndata: {"text":"가"}\r\n\r\n', 'event: token\r', '\ndata: {"text":"나"}\r', '\n\r', '\n'])
    expect(evs.map((e) => JSON.parse(e.data).text)).toEqual(['가', '나'])
  })
})

describe('실측 스트림 분할·재조립(fixtures, W1-P4-E2E)', () => {
  const cases = [
    { name: 'S1 진단', text: s1Live, route: ['router', 'diag_agent', 'critic', 'responder'] },
    { name: 'F2 NL2SQL', text: f2Live, route: ['router', 'nl2sql_agent', 'critic', 'responder'] },
    { name: 'S4 차단', text: s4Live, route: ['router', 'nl2sql_agent', 'responder'] },
  ]
  for (const c of cases) {
    it(`${c.name}: 1~7바이트 조각으로 받아도 한 번에 받은 것과 같다`, async () => {
      const whole = await collect(readSse(streamOf([c.text])))
      const split = await collect(readSse(streamOf(byteChunks(c.text))))
      expect(split).toEqual(whole)
      const evs = split.map(toStreamEvent).filter((e): e is StreamEvent => e !== null)
      expect(evs).toHaveLength(whole.length) // 모든 이벤트가 해석됨
      const done = evs.find((e) => e.type === 'done')
      expect(done).toMatchObject({ type: 'done', route: c.route })
      // 토큰을 이어 붙이면 문장이 된다(조각 경계에서 글자가 깨지지 않음)
      const text = evs.filter((e) => e.type === 'token').map((e) => (e as { text: string }).text).join('')
      expect(text).not.toContain('�')
      expect(text.length).toBeGreaterThan(10)
    })
  }

  it('S1 원문: citation 이 첫 token 보다 먼저 오고, 출처 종류는 path_status·alert', async () => {
    const evs = (await collect(readSse(streamOf([s1Live])))).map(toStreamEvent).filter((e): e is StreamEvent => e !== null)
    const firstCite = evs.findIndex((e) => e.type === 'citation')
    const firstToken = evs.findIndex((e) => e.type === 'token')
    expect(firstCite).toBeGreaterThanOrEqual(0)
    expect(firstCite).toBeLessThan(firstToken)
    const kinds = new Set(evs.filter((e) => e.type === 'citation').map((e) => (e as { source_type: string }).source_type))
    expect([...kinds].sort()).toEqual(['alert', 'path_status'])
  })

  it('S4 원문: done.refusal.kind = sql_rejected, sql 없음', async () => {
    const evs = (await collect(readSse(streamOf([s4Live])))).map(toStreamEvent)
    expect(evs.find((e) => e?.type === 'done')).toMatchObject({ refusal: { kind: 'sql_rejected' }, sql: null })
  })
})

describe('toStreamEvent', () => {
  it('잘못된 JSON·모르는 이벤트·필수 필드 없음 → null', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => undefined)
    expect(toStreamEvent({ event: 'token', data: '{"text": 깨진' })).toBeNull()
    expect(toStreamEvent({ event: 'ping', data: '{"type":"ping"}' })).toBeNull()
    expect(toStreamEvent({ event: 'token', data: '{}' })).toBeNull()
  })

  it('citation 의 type="protocol" 표기는 source_type 으로 옮긴다', () => {
    expect(toStreamEvent({ event: 'citation', data: '{"id":"PUB-PDF-CE#c3","type":"protocol","title":"GEM"}' })).toMatchObject({
      type: 'citation',
      source_type: 'protocol',
    })
  })
})

describe('streamChatReal', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  function stubFetch(impl: () => Promise<Response>) {
    const fn = vi.fn(impl)
    vi.stubGlobal('fetch', fn)
    return fn
  }

  it('계약대로 POST(mode=operator, conversation_id)하고 done 에서 끝낸다', async () => {
    const fetchFn = stubFetch(async () => new Response(streamOf([AGENT, ': keep-alive\n\n', TOKEN.slice(0, 15), TOKEN.slice(15), DONE]), { status: 200 }))
    const evs = await collect(streamChatReal({ message: '3번 설비 데이터가 안 와요', mode: 'operator', conversation_id: 'c-0' }))
    expect(evs.map((e) => e.type)).toEqual(['agent', 'token', 'done'])
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/chat/stream')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ message: '3번 설비 데이터가 안 와요', mode: 'operator', conversation_id: 'c-0' })
  })

  it('HTTP 400 + Error JSON → error 이벤트(code·request_id 유지)', async () => {
    stubFetch(async () => new Response(JSON.stringify({ code: 'BAD_REQUEST', message: 'mode는 operator', request_id: 'req-9' }), { status: 400 }))
    const evs = await collect(streamChatReal({ message: 'a', mode: 'operator' }))
    expect(evs).toEqual([expect.objectContaining({ type: 'error', code: 'BAD_REQUEST', request_id: 'req-9' })])
  })

  it('게이트웨이 503(본문 JSON 아님) → HTTP_503', async () => {
    stubFetch(async () => new Response('down', { status: 503 }))
    const evs = await collect(streamChatReal({ message: 'a', mode: 'operator' }))
    expect(evs).toEqual([expect.objectContaining({ type: 'error', code: 'HTTP_503' })])
  })

  it('fetch 실패 → NETWORK_ERROR', async () => {
    stubFetch(async () => {
      throw new TypeError('Failed to fetch')
    })
    expect(await collect(streamChatReal({ message: 'a', mode: 'operator' }))).toEqual([
      expect.objectContaining({ type: 'error', code: 'NETWORK_ERROR' }),
    ])
  })

  it('done 없이 닫힘 → 받은 token 뒤에 STREAM_INCOMPLETE', async () => {
    stubFetch(async () => new Response(streamOf([TOKEN]), { status: 200 }))
    const evs = await collect(streamChatReal({ message: 'a', mode: 'operator' }))
    expect(evs.map((e) => e.type)).toEqual(['token', 'error'])
    expect(evs[1]).toMatchObject({ code: 'STREAM_INCOMPLETE' })
  })

  it('호출자가 취소하면 아무것도 내보내지 않는다', async () => {
    stubFetch(async () => {
      throw new DOMException('aborted', 'AbortError')
    })
    const ac = new AbortController()
    ac.abort()
    expect(await collect(streamChatReal({ message: 'a', mode: 'operator' }, ac.signal))).toEqual([])
  })
})
