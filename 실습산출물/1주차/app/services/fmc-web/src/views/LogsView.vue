<!--
  SCR-06 로그 내역(W1-P3-06 T 2) — 사용자 지적 "모니터링이라면 이력 말고도 로그 내역에서 로그들이 싹 정리되어야 하는데".
    `GET /api/fmc/logs`(계약 0.3.0 listLogs)로 trace(웨이퍼 수집) · heartbeat(구간 생존) · alert(상태 전이)를
    **시간 역순 한 줄씩** 합쳐 보여 준다. 판정은 하지 않는다 — 심각도·내용은 서버 값을 그대로 옮긴다(ADR-203).
    · 최대 300줄. 더 있으면 "최근 300줄만 — 범위를 좁히세요".
    · 거르기: 장비(전체 ↔ 장비별, ScopeBar — 모니터링·이력과 같은 장비) · 종류 · 심각도 · 글자 검색.
    · 한 줄을 누르면 펼쳐져 원본 보조 값(detail: svid·wafer·from_state·to_state 등)이 나온다.
    · 새로 고침은 화면 조회 주기(POLL_MS)와 같게. [멈춤]을 누르면 읽는 동안 줄이 밀리지 않는다.
    · 색은 기존 규칙 그대로(이상만 색): 끊김·늦게 도착은 네이비, 값 이상은 적색, 나머지는 색 없음.
    · 실연동에서 엔드포인트가 아직 없으면 "로그 조회 실패"만 보이고 나머지 화면은 그대로 쓴다.
  크기 조절(W1-P3-06 S): 로그 칸 높이(가로 분할선) · 로그 | 요약 폭(세로 분할선), [기본 크기로]로 되돌림.
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, apiMode } from '@/api'
import { kst } from '@/api/real/adapt'
import { POLL_MS } from '@/config'
import type { LogLevel, LogLine, LogSource } from '@/api/types'
import { useMonitorStore } from '@/stores/monitor'
import ScopeBar from '@/components/ScopeBar.vue'
import Splitter from '@/components/Splitter.vue'
import ResetSizes from '@/components/ResetSizes.vue'
import { useSizes } from '@/composables/useResize'

/** 화면 요구 상한(사용자 "너무 길면 300줄까지만") = 계약 limit 최대값 */
const LIMIT = 300

const mon = useMonitorStore()
const lines = ref<LogLine[]>([])
const truncated = ref(false)
const counts = ref<Record<string, number>>({})
const loadErr = ref('')
const loadedAt = ref<Date | null>(null)
/** 읽는 중에 줄이 밀리지 않게 — 멈춤이면 주기 조회를 건너뛴다(거르기를 바꾸면 그때는 조회한다) */
const paused = ref(false)

const source = ref<'all' | LogSource>('all')
const level = ref<'all' | LogLevel>('all')
const q = ref('')
const open = ref('')

const SOURCES = [
  { id: 'all', label: '전체' },
  { id: 'trace', label: '수집(trace)' },
  { id: 'heartbeat', label: '생존(heartbeat)' },
  { id: 'alert', label: '전이(alert)' },
] as const
const LEVELS = [
  { id: 'all', label: '전체' },
  { id: 'alarm', label: '알람' },
  { id: 'warn', label: '주의' },
  { id: 'info', label: '정보' },
] as const
const SOURCE_KO: Record<LogSource, string> = { trace: '수집', heartbeat: '생존', alert: '전이' }
const LEVEL_KO: Record<LogLevel, string> = { alarm: '알람', warn: '주의', info: '정보' }

const filters = computed(() => ({
  ...(source.value === 'all' ? {} : { source: source.value }),
  ...(level.value === 'all' ? {} : { level: level.value }),
  ...(q.value.trim() ? { q: q.value.trim() } : {}),
}))

const countBy = (items: LogLine[]) => {
  const m: Record<string, number> = {}
  for (const l of items) m[l.equipment_id] = (m[l.equipment_id] ?? 0) + 1
  return m
}

/**
 * 조회 1회. 장비별 보기에서는 그 장비만 받고, 선택 상자의 장비별 건수는 같은 조건의 전체 조회로 따로 센다
 * (기록 없는 장비도 상자에 나와야 하므로 — T 3).
 */
let seq = 0
async function load() {
  const mine = ++seq
  const eq = mon.scopeEq
  try {
    const [res, board] = await Promise.all([
      api.logs({ limit: LIMIT, ...(eq ? { equipment_id: eq } : {}), ...filters.value }),
      eq ? api.logs({ limit: LIMIT, ...filters.value }) : Promise.resolve(null),
    ])
    if (mine !== seq) return
    lines.value = res.items
    truncated.value = res.truncated
    counts.value = countBy((board ?? res).items)
    loadErr.value = ''
    loadedAt.value = new Date()
  } catch (e) {
    if (mine !== seq) return
    loadErr.value = e instanceof Error ? e.message : String(e)
  }
}
void load()
// 조회 주기는 라인 상태와 같게(App.vue가 POLL_MS마다 조회 → lastLoaded 가 바뀐다). 멈춤이면 건너뛴다
watch(() => mon.lastLoaded, () => { if (!paused.value) void load() })
// 거르기·장비를 바꾸면 멈춤이어도 바로 다시 조회한다(사람이 한 일이라 밀릴 것이 없다)
watch([source, level, q, () => mon.scopeEq], () => { open.value = ''; void load() })

const keyOf = (l: LogLine) => `${l.ts}|${l.source}|${l.equipment_id}|${l.wafer_id ?? l.hop_id ?? ''}`
const toggle = (l: LogLine) => (open.value = open.value === keyOf(l) ? '' : keyOf(l))
/** 전체 보기에서 장비 칸을 누르면 그 장비로 좁힌다(되돌아오는 길은 상위 경로) */
const drill = (l: LogLine) => mon.selectUnit(l.equipment_id)

/** 색 규칙(이상만 색): 끊김 전이 = 네이비, 지연 전이·늦게 도착 = 네이비(점선), 값 이상 전이 = 적색, 나머지 없음 */
function rowState(l: LogLine): 'comm' | 'delayed' | undefined {
  const to = String(l.detail?.to_state ?? '')
  if (to === 'down') return 'comm'
  if (to === 'delayed') return 'delayed'
  if (l.level === 'warn' && l.source !== 'alert') return 'delayed'
  return undefined
}
const levelClass = (l: LogLine) => rowState(l) ?? (l.level === 'alarm' ? 'alarm' : l.level === 'warn' ? 'delayed' : 'ok')

const fmt = (iso: string) => {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.toLocaleDateString('en-CA', { timeZone: 'Asia/Seoul' }).slice(5).replace('-', '/')} ${kst(iso)}`
}
const detailRows = (l: LogLine) =>
  Object.entries(l.detail ?? {}).map(([k, v]) => [k, Array.isArray(v) ? v.join(' · ') : v === null || v === undefined ? '—' : String(v)] as const)

const summary = computed(() => ({
  total: lines.value.length,
  trace: lines.value.filter((l) => l.source === 'trace').length,
  heartbeat: lines.value.filter((l) => l.source === 'heartbeat').length,
  alert: lines.value.filter((l) => l.source === 'alert').length,
  alarm: lines.value.filter((l) => l.level === 'alarm').length,
  warn: lines.value.filter((l) => l.level === 'warn').length,
}))
/** 요약 패널: 장비별 줄 수(전체 보기면 8대 전부, 기록 없는 장비도 0으로 보인다) */
const perEq = computed(() => mon.equipmentIds.map((id) => ({ id, n: counts.value[id] ?? 0 })))

/* ── 칸 크기(W1-P3-06 S) ── */
const SIZES = 'fmc-web.logs'
const sizes = useSizes(SIZES)
const TABLE_H = 520
const tableH = sizes.size('table-h', TABLE_H, 160, 2400)
const SIDE_W = 300
const SIDE_MIN = 150
const SIDE_MAX = Math.max(SIDE_W * 2, 600)
const sideW = sizes.size('side-w', SIDE_W, SIDE_MIN, SIDE_MAX)
const LIST_MIN = 260
</script>

<template>
  <div class="page">
    <div class="bar">
      <ScopeBar id="logs" :counts="counts" unit="줄" :show-counts="false" />
      <label>종류
        <select v-model="source" data-testid="logs-source">
          <option v-for="o in SOURCES" :key="o.id" :value="o.id">{{ o.label }}</option>
        </select>
      </label>
      <label>심각도
        <select v-model="level" data-testid="logs-level">
          <option v-for="o in LEVELS" :key="o.id" :value="o.id">{{ o.label }}</option>
        </select>
      </label>
      <label>글자 검색
        <input v-model="q" type="search" placeholder="예: LINK-03" data-testid="logs-search" />
      </label>
      <button type="button" :class="{ on: paused }" :aria-pressed="paused" data-testid="logs-pause" @click="paused = !paused">
        {{ paused ? '이어보기' : '멈춤' }}
      </button>
      <ResetSizes :prefix="SIZES" />
      <div class="summary" data-testid="logs-summary">
        {{ summary.total }}줄 · 수집 {{ summary.trace }} · 생존 {{ summary.heartbeat }} · 전이 {{ summary.alert }}
        <span class="muted small">{{ apiMode === 'mock' ? '목업' : 'fmc-data' }} · {{ paused ? '멈춤(갱신 안 함)' : `${POLL_MS / 1000}초마다 조회` }} · 갱신 {{ loadedAt ? kst(loadedAt.toISOString()) : '—' }}</span>
      </div>
    </div>

    <p v-if="truncated" class="cap" data-testid="logs-truncated">최근 {{ LIMIT }}줄만 — 범위를 좁히세요(장비·종류·심각도·글자 검색)</p>
    <p v-if="loadErr" class="err" data-testid="logs-error">로그 조회 실패: {{ loadErr }} — 다음 주기에 다시 조회합니다(다른 화면은 그대로 쓸 수 있음)</p>

    <div class="grid-pad pane-scroll"><div class="grid" :style="{ gridTemplateColumns: `minmax(${LIST_MIN}px, 1fr) 10px ${sideW}px`, minWidth: `${sideW + 10 + LIST_MIN}px` }">
      <section class="panel left">
        <h2>수집 로그 <span class="muted small h-note">{{ mon.scopeEq ?? '전체 8대' }} · 최근 순 · 줄을 누르면 원본 값 · 칸이 좁으면 표를 옆으로 밀기</span></h2>
        <div class="tbl box-scroll" data-testid="logs-table-box" :style="{ maxHeight: `${tableH}px` }">
          <table class="grid-table" data-testid="logs-table">
            <thead><tr><th>시각</th><th>장비</th><th>구간</th><th>종류</th><th>심각도</th><th>내용</th></tr></thead>
            <tbody>
              <template v-for="l in lines" :key="keyOf(l)">
                <tr
                  class="log-row"
                  data-testid="logs-row"
                  :data-state="rowState(l)"
                  :data-level="l.level"
                  :data-source="l.source"
                  :data-eq="l.equipment_id"
                  :class="{ sel: open === keyOf(l) }"
                  tabindex="0"
                  @click="toggle(l)"
                  @keydown.enter="toggle(l)"
                >
                  <td class="t">{{ fmt(l.ts) }}</td>
                  <td><button type="button" class="eq" data-testid="logs-drill" @click.stop="drill(l)">{{ l.equipment_id }}</button></td>
                  <td>{{ l.hop_id ?? '—' }}</td>
                  <td>{{ SOURCE_KO[l.source] }}</td>
                  <td><span class="tag" :class="levelClass(l)" :data-state="rowState(l) === 'comm' ? 'comm' : undefined" data-testid="logs-level-tag">{{ LEVEL_KO[l.level] }}</span></td>
                  <td class="msg">{{ l.text }}</td>
                </tr>
                <tr v-if="open === keyOf(l)" class="det" data-testid="logs-detail">
                  <td colspan="6">
                    <dl v-if="detailRows(l).length" class="kv">
                      <template v-for="[k, v] in detailRows(l)" :key="k"><dt>{{ k }}</dt><dd>{{ v }}</dd></template>
                    </dl>
                    <span v-else class="muted">원본 보조 값 없음</span>
                  </td>
                </tr>
              </template>
              <tr v-if="!lines.length"><td colspan="6" class="none" data-testid="logs-none">기록 없음 — {{ mon.scopeEq ? `${mon.scopeEq}는` : '이 조건에서는' }} 받은 로그가 없습니다(거르기를 넓혀 보세요)</td></tr>
            </tbody>
          </table>
        </div>
        <Splitter v-model="tableH" axis="y" :min="160" :max="2400" :def="TABLE_H" label="로그 칸 높이" testid="logs-table-resize" :text="`로그 칸 높이 ${tableH} · 끌기`" />
        <p class="foot muted">trace = 웨이퍼 수집 · heartbeat = 구간 생존 · alert = 상태 전이(이력 화면과 같은 행). 한 번에 최대 {{ LIMIT }}줄(계약 0.3.0 listLogs)</p>
      </section>

      <Splitter v-model="sideW" axis="x" :sign="-1" :min="SIDE_MIN" :max="SIDE_MAX" :def="SIDE_W" label="로그 | 요약 폭" testid="logs-split" />

      <aside class="panel side box-scroll" data-testid="logs-side">
        <h2>심각도</h2>
        <dl class="kv" data-testid="logs-level-counts">
          <dt>알람</dt><dd>{{ summary.alarm }}줄</dd>
          <dt>주의</dt><dd>{{ summary.warn }}줄</dd>
          <dt>정보</dt><dd>{{ summary.total - summary.alarm - summary.warn }}줄</dd>
        </dl>
        <h2 class="gap">장비별 줄 수 <span class="muted small">같은 거르기 기준</span></h2>
        <table class="grid-table eqn" data-testid="logs-eq-counts">
          <thead><tr><th>장비</th><th class="num">줄</th></tr></thead>
          <tbody>
            <tr
              v-for="r in perEq"
              :key="r.id"
              class="eqn-row"
              :class="{ me: r.id === mon.scopeEq }"
              data-testid="logs-eq-row"
              tabindex="0"
              @click="mon.selectUnit(r.id)"
              @keydown.enter="mon.selectUnit(r.id)"
            >
              <td>{{ r.id }}</td>
              <td class="num">{{ r.n ? r.n : '기록 없음' }}</td>
            </tr>
          </tbody>
        </table>
        <p class="foot muted">심각도: 알람 = 끊김·값 이상 전이 · 주의 = 지연 전이·늦게 도착 · 그 밖 정보</p>
      </aside>
    </div></div>
  </div>
</template>

<style scoped>
.page { display: flex; flex-direction: column; }
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; padding: 8px 16px; border-bottom: 1px solid var(--line); }
.bar label { display: flex; align-items: center; gap: 6px; }
.bar input[type='search'] { width: 11em; min-width: 0; }
.summary { margin-left: auto; font-weight: 600; }
.summary .muted { font-weight: 400; margin-left: 6px; }
.cap { margin: 6px 16px 0; padding: 4px 10px; border: 1px solid var(--line); background: var(--panel); font-weight: 600; font-size: var(--fs-cell); }
.err { margin: 6px 16px 0; color: var(--bad); font-weight: 600; font-size: var(--fs-cell); }
.grid-pad { padding: 8px 16px; }
.grid { display: grid; grid-template-columns: minmax(0, 1fr) 10px 300px; gap: 0; align-items: start; }
.left { display: flex; flex-direction: column; min-width: 0; }
.h-note { font-weight: 400; margin-left: 6px; }
.tbl { overflow: auto; }
/* 좁은 칸에서 표를 짜부라뜨리지 않는다 — 읽을 수 있는 최소 폭을 지키고 칸 안에서 가로 스크롤(W1-P3-06 S) */
.tbl table { min-width: 44em; }
.log-row { cursor: pointer; }
.log-row td { vertical-align: middle; }
.log-row:focus { outline: 1px solid var(--accent); }
.log-row.sel:not([data-state]) td { background: var(--sel); }
.log-row.sel td:first-child { border-left: 3px solid var(--accent); }
.log-row[data-level='alarm']:not([data-state]) td:first-child { border-left: 3px solid var(--bad); }
.t { white-space: nowrap; }
td.msg { white-space: normal; min-width: 16em; }
.log-row td:not(.msg) { white-space: nowrap; }
.eq { padding: 0 6px; font-size: var(--fs-cell); font-weight: 600; background: transparent; border-color: transparent; }
.eq:hover, .eq:focus-visible { border-color: var(--line); background: var(--panel); }
.det td { background: var(--bg); }
.det dl.kv { grid-template-columns: max-content minmax(8em, 1fr); }
td.none { color: var(--muted); white-space: normal; }
.side { align-self: start; }
.side .gap { margin-top: 12px; }
.side dl.kv { grid-template-columns: 72px 1fr; }
.eqn td, .eqn th { padding: 3px 6px; white-space: nowrap; }
.eqn-row { cursor: pointer; }
.eqn-row.me td { font-weight: 600; background: var(--sel); }
.eqn-row:focus { outline: 1px solid var(--accent); }
.left .foot { margin: 6px 0 0; }
.side .foot { margin: 8px 0 0; }
</style>
