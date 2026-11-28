// 출처: 실습산출물/1주차/app/services/web/src/api/real/http.ts (리테일, J-6 복사 — 내용 그대로)
/**
 * real 클라이언트 공용 HTTP 도우미 — JSON 조회와 오류 변환.
 * 서버 오류 본문은 계약(chat.yaml·catalog.yaml)의 Error `{code, message, request_id}`다.
 */

/** HTTP 오류를 화면에 보여 주기 좋은 형태로 담는다 */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly requestId: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

/** fetch → JSON. 2xx가 아니면 ApiError, 네트워크 실패는 fetch의 TypeError가 그대로 올라간다. */
export async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { headers: { Accept: 'application/json' }, ...init })
  if (!res.ok) {
    const requestId = res.headers.get('X-Request-Id') ?? ''
    let code = `HTTP_${res.status}`
    let detail = ''
    try {
      const body = (await res.json()) as { code?: string; message?: string; request_id?: string }
      code = body.code ?? code
      detail = body.message ? `: ${body.message}` : ''
    } catch {
      // JSON 본문이 아니면 상태 코드만 쓴다
    }
    throw new ApiError(`${init?.method ?? 'GET'} ${url} → HTTP ${res.status}${detail}`, res.status, code, requestId)
  }
  return (await res.json()) as T
}

/** { a: 1, b: undefined } → "?a=1" (빈 값은 뺀다) */
export function query(params: object): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

/** 본문 있는 요청(POST·PUT) — 상태 코드와 JSON 본문을 그대로 돌려준다(400 거절 사유를 화면에 보이기 위해 예외로 바꾸지 않음) */
export async function sendJson<T>(method: 'POST' | 'PUT', url: string, body: unknown): Promise<{ ok: boolean; status: number; body: T }> {
  const res = await fetch(url, { method, headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  let parsed: unknown = null
  try {
    parsed = await res.json()
  } catch {
    parsed = { code: `HTTP_${res.status}`, reason: `${method} ${url} → HTTP ${res.status}(JSON 본문 없음)` }
  }
  return { ok: res.ok, status: res.status, body: parsed as T }
}
