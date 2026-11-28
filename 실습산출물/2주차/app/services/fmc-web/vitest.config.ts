// Vitest 설정(W1-P4-05) — 출처: 실습산출물/1주차/app/services/web/vitest.config.ts (리테일, J-6 복사 — env 값만 바꿈)
//   - environment: jsdom — @vue/test-utils로 컴포넌트를 DOM에 마운트
//   - include: src/**/*.test.ts — 단위 테스트는 대상 파일 옆에 둔다
//   - env.VITE_MOCK: 기본은 목업으로 고정(실제 클라이언트 테스트는 fetch 를 가짜로 바꿔 직접 부른다)
// 실행: npm run test (= vitest run)
import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      include: ['src/**/*.test.ts'],
      env: { VITE_MOCK: 'true' },
    },
  }),
)
