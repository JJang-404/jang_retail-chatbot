/** 화면 라우팅 — SCR-01~06 (W1-P3-03 화면설계서, SCR-05 데이터 확인·SCR-06 로그 내역은 W1-P3-06) */
import { createRouter, createWebHistory } from 'vue-router'
import MonitorView from '@/views/MonitorView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/monitor' },
    { path: '/monitor', name: 'monitor', component: MonitorView, meta: { scr: 'SCR-01', title: '모니터링' } },
    { path: '/path-map', name: 'path-map', component: () => import('@/views/PathMapView.vue'), meta: { scr: 'SCR-02', title: '수집 경로 지도' } },
    { path: '/data', name: 'data', component: () => import('@/views/DataView.vue'), meta: { scr: 'SCR-05', title: '데이터 확인' } },
    { path: '/chat', name: 'chat', component: () => import('@/views/ChatView.vue'), meta: { scr: 'SCR-03', title: '질문 창' } },
    { path: '/history', name: 'history', component: () => import('@/views/HistoryView.vue'), meta: { scr: 'SCR-04', title: '알람·상태 이력' } },
    { path: '/logs', name: 'logs', component: () => import('@/views/LogsView.vue'), meta: { scr: 'SCR-06', title: '로그 내역' } },
    { path: '/:pathMatch(.*)*', redirect: '/monitor' },
  ],
})

router.afterEach((to) => {
  document.title = `${(to.meta.title as string) ?? ''} · FMC 모니터링`
})
