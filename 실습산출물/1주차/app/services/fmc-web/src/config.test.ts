/**
 * 조회 주기(W1-P3-06 O) — 실제 모드 기본 5초(fmc-data 조회 2~6 ms, FMC-F008-AC5 경로 장애 첫 표시 ≤ 15초), 최대 15초.
 */
import { describe, expect, it } from 'vitest'
import { POLL_MAX_MS, POLL_MS } from './config'

describe('조회 주기', () => {
  it('VITE_POLL_MS 없으면 5초, 상한 15초', () => {
    expect(import.meta.env.VITE_POLL_MS ?? '').toBe('')
    expect(POLL_MS).toBe(5_000)
    expect(POLL_MAX_MS).toBe(15_000)
  })
})
