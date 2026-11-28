/**
 * 앱 설정 — 출처: 실습산출물/1주차/app/services/web/src/config.ts (리테일, J-6 복사 후 단순화)
 *
 * VITE_MOCK: 'true'(또는 값 없음)면 목업 JSON(src/mock/data)으로 동작한다. 'false'면 실제 API(W1-P4-05).
 * VITE_POLL_MS: 실제 모드에서 모니터링·이력 조회 주기(ms). 기본 5초(W1-P3-06 O — fmc-data 조회가 2~6 ms라 10 → 5초,
 *   FMC-F008-AC5 경로 장애 첫 표시 ≤ 15초), 15초를 넘기면 15초로 자른다(FMC-NFR-07 "15초 이내 반영").
 */
const mockEnv = import.meta.env.VITE_MOCK

export const USE_MOCK: boolean = mockEnv === undefined || mockEnv === '' ? true : mockEnv !== 'false'

export const POLL_MAX_MS = 15_000
const pollEnv = Number(import.meta.env.VITE_POLL_MS)
export const POLL_MS: number = Number.isFinite(pollEnv) && pollEnv > 0 ? Math.min(pollEnv, POLL_MAX_MS) : 5_000
