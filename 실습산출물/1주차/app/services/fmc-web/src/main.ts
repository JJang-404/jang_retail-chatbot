/** 앱 진입점 — Pinia(상태)와 Vue Router(화면 이동)를 붙여 마운트한다 (리테일 web/src/main.ts와 같은 구조) */
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router } from './router'
import './styles/base.css'
import './styles/comm.css'

createApp(App).use(createPinia()).use(router).mount('#app')
