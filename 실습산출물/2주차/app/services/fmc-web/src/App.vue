<!-- 앱 껍데기: 상단 바(제목·가상 데이터 표시·화면 탭·라인 상태·시각·API 모드·화면 ID) + 시연 줄(모든 화면) + 현재 화면
  W1-P3-06 S: 좁은 창(1240px 미만)에서는 상단 바가 2줄 — 1줄 이름·상태·시각, 2줄 화면 탭(넘치면 탭 줄만 가로 스크롤).
    화면 ID(SCR-nn)는 화면 위에 떠 있던 고정 글자(아래 글자를 가림)를 빼고 상단 바 끝에 둔다.
    상단 바 + 시연 줄 높이를 --chrome-h로 내보낸다(질문 화면이 남은 높이를 채우는 데 씀). -->
<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { apiMode } from '@/api'
import { kst } from '@/api/real/adapt'
import { useMonitorStore } from '@/stores/monitor'
import DemoBar from '@/components/DemoBar.vue'

const route = useRoute()
const mon = useMonitorStore()

const links = [
  // 탭 글자는 화면 이름만(가독성 개정: 화면 ID는 오른쪽 아래 scr-id와 title에)
  { to: '/monitor', label: '모니터링', scr: 'SCR-01', testid: 'nav-monitor' },
  { to: '/path-map', label: '수집 경로', scr: 'SCR-02', testid: 'nav-pathmap' },
  { to: '/data', label: '데이터 확인', scr: 'SCR-05', testid: 'nav-data' },
  { to: '/chat', label: '질문', scr: 'SCR-03', testid: 'nav-chat' },
  { to: '/history', label: '이력', scr: 'SCR-04', testid: 'nav-history' },
  { to: '/logs', label: '로그', scr: 'SCR-06', testid: 'nav-logs' },
]
// 시각: 벽시계(KST). W1-P3-06 — 시뮬레이터·fmc-data 모두 벽시계(FMC_CLOCK=wall)
const now = ref(new Date())
let tick: ReturnType<typeof setInterval> | undefined
// 상단 바 + 시연 줄 높이 → CSS 변수(--chrome-h). 줄 수가 창 폭에 따라 바뀐다
const chrome = ref<HTMLElement | null>(null)
let ro: ResizeObserver | undefined
const setChrome = () => {
  if (chrome.value) document.documentElement.style.setProperty('--chrome-h', `${Math.ceil(chrome.value.getBoundingClientRect().height)}px`)
}
onMounted(() => {
  tick = setInterval(() => (now.value = new Date()), 1000)
  setChrome()
  if (typeof ResizeObserver !== 'undefined' && chrome.value) {
    ro = new ResizeObserver(setChrome)
    ro.observe(chrome.value)
  }
  void mon.load()
  mon.startPolling() // 목업·실제 모두 POLL_MS(≤ 15초)마다 — 화면이 바뀌어도 하나
})
onUnmounted(() => {
  clearInterval(tick)
  ro?.disconnect()
  mon.stopPolling()
})
const md = (d: Date) => d.toLocaleDateString('en-CA', { timeZone: 'Asia/Seoul' }).slice(5).replace('-', '/')
</script>

<template>
  <div ref="chrome" class="chrome">
  <header class="top">
    <!-- 중립 표시(2026-11-28): PECVD 챔버 단면 — 샤워헤드·플라즈마·웨이퍼. 타사 상표를 쓰지 않는다(공개 저장소) -->
    <svg class="logo" viewBox="0 0 30 28" role="img" aria-label="FMC" data-testid="logo">
      <title>FMC</title>
      <rect class="lg-wall" x="3.5" y="3.5" width="23" height="21" rx="2.5" />
      <line class="lg-head" x1="8.5" y1="10" x2="21.5" y2="10" />
      <line class="lg-wafer" x1="10.5" y1="18" x2="19.5" y2="18" />
    </svg>
    <strong class="name" title="FMC 모니터링 · 라인 1 · PECVD SiN">FMC 모니터링</strong>
    <span class="muted line-name">라인 1 · PECVD SiN</span>
    <span class="virtual-tag" data-testid="virtual-badge" title="FMC-F007-AC3">가상 데이터 · 시뮬레이터</span>
    <nav class="tabs">
      <RouterLink v-for="l in links" :key="l.to" :to="l.to" :data-testid="l.testid" class="tab" :title="l.scr" exact-active-class="on">{{ l.label }}</RouterLink>
    </nav>
    <span class="st-label muted small">라인 상태</span>
    <span
      class="st"
      :class="[mon.lineState, { blink: mon.lineState === 'comm' }]"
      :data-state="mon.lineState === 'comm' || mon.lineState === 'delayed' ? mon.lineState : undefined"
      data-testid="status-pill"
    >{{ mon.lineLabel }}</span>
    <span class="clock" data-testid="clock" title="현재 시각(KST)"><span class="small">KST</span> {{ md(now) }} {{ kst(now.toISOString()) }}</span>
    <span class="label-box" data-testid="api-mode">{{ apiMode === 'mock' ? '목업 API' : '실제 API' }}</span>
    <span class="scr-id" data-testid="scr-id" title="화면 ID">{{ route.meta.scr }}</span>
  </header>
  <DemoBar />
  <p v-if="mon.loadError" class="poll-err small" data-testid="poll-error">갱신 실패(이전 값 표시 중, 다음 주기에 다시 조회): {{ mon.loadError }}</p>
  </div>
  <main>
    <RouterView />
  </main>
</template>

<style scoped>
.top { display: flex; flex-wrap: wrap; align-items: center; column-gap: 14px; row-gap: 0; min-height: 56px; padding: 0 16px; background: var(--panel); border-bottom: 1px solid var(--line); white-space: nowrap; }
.name { font-size: var(--fs-title); }
/* 중립 표시: 단색 선만(ISA-101) — 상태 색은 쓰지 않는다 */
.logo { height: 26px; width: auto; flex: none; display: block; }
.logo .lg-wall { fill: none; stroke: var(--ink); stroke-width: 1.6; }
.logo .lg-head { stroke: var(--ink); stroke-width: 2.6; stroke-linecap: round; }
.logo .lg-wafer { stroke: var(--muted); stroke-width: 2.6; stroke-linecap: round; }
.top > * { flex: none; }
.tabs { display: flex; align-self: stretch; min-height: 56px; margin-left: 8px; }
.tab { display: flex; align-items: center; padding: 0 18px; color: var(--ink); text-decoration: none; font-size: var(--fs-body); border-left: 1px solid var(--line-soft); }
.tab:last-child { border-right: 1px solid var(--line-soft); }
.tab.on { background: var(--accent); color: var(--on-solid); font-weight: 600; }
/* 라인 상태: 정상은 글자만. 장비 이상은 적색 채움, 재인증은 적색 테두리(보통 굵기), 끊김·지연은 comm.css(네이비) */
.st { padding: 2px 12px; font-size: var(--fs-key); font-weight: 600; border: 1px solid transparent; }
.poll-err { margin: 0; padding: 4px 16px; color: var(--bad); }
.st.alarm { background: var(--bad); border-color: var(--bad); color: var(--on-solid); }
.st.requal { background: transparent; border-color: var(--hold); color: var(--hold); font-weight: 400; }
.st-label { margin-left: 4px; }
.clock { margin-left: auto; font-weight: 600; }
.clock .small { color: var(--muted); font-weight: 400; }
/* 좁은 화면(1500px 미만): 보조 글자(라인 이름·'라인 상태')를 빼서 상단 바가 한 줄에 들어가게. 라인 이름은 제목에 마우스를 올리면 보임 */
@media (max-width: 1499px) {
  .line-name, .st-label { display: none; }
}
@media (max-width: 1379px) {
  .top { column-gap: 10px; }
  .tab { padding: 0 12px; }
}
/* 1240px 미만: 화면 탭을 둘째 줄로(가리거나 줄이지 않음). 탭 줄이 창보다 넓으면 그 줄만 가로 스크롤 */
@media (max-width: 1239px) {
  .top { row-gap: 4px; padding-top: 6px; }
  .tabs { order: 10; flex: 1 0 calc(100% + 32px); margin: 0 -16px; min-height: 44px; overflow-x: auto; border-top: 1px solid var(--line-soft); }
  .tab { flex: none; }
  .tab:first-child { border-left: 0; }
  .line-name { display: inline; } /* 두 줄 배치에서는 자리가 있어 라인 이름을 다시 보인다 */
}
.scr-id { font-size: var(--fs-foot); color: var(--muted); }
</style>
