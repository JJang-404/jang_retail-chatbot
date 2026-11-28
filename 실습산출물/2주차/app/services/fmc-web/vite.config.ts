// Vite 설정 — 출처: 실습산출물/1주차/app/services/web/vite.config.ts (리테일, J-6 복사 후 포트·설명만 바꿈)
// Vue 플러그인, '@' 경로 별칭, real 모드용 dev 프록시(/api → api-gateway)
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// VITE_MOCK=false 일 때 /api/** 를 넘길 api-gateway 주소(B-7: 코드에 고정하지 않고 환경 변수로).
// 기본 18080 = 로컬 실행 게이트웨이(W1-P4-E2E, 호스트 8080 은 리테일 k3d 로드밸런서가 쓴다). 배포는 Ingress 같은 출처 /api.
const apiTarget = process.env.FMC_API_TARGET ?? 'http://localhost:18080'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5183,
    proxy: {
      // SSE(POST /api/chat/stream)도 그대로 흘려보낸다(http-proxy 는 응답을 버퍼링하지 않음 — W1-P4-05 실측)
      '/api': { target: apiTarget, changeOrigin: true },
    },
  },
})
