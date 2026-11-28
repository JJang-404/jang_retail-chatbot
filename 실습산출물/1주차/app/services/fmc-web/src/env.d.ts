/// <reference types="vite/client" />

// .env.* 에서 읽는 환경 변수 타입
interface ImportMetaEnv {
  readonly VITE_MOCK?: string
  readonly VITE_POLL_MS?: string
}
interface ImportMeta {
  readonly env: ImportMetaEnv
}

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<object, object, unknown>
  export default component
}
