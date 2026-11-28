<!--
  SCR-04 알람·상태 전이 이력 — ops.alert(W1-P3-02 §2.1) 행을 보여 준다.
  상태 전이 1건 = 설비·구간·이전 상태·이후 상태·시각 5항목(FMC-F001-AC4). 값 이상 알람 칼럼은 W1-P3-02 G-6(미정)이라 message로 보인다.
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { apiMode } from '@/api'
import { POLL_MS } from '@/config'
import type { AlertRow, LiveAlert } from '@/api/types'
import { useMonitorStore } from '@/stores/monitor'
import Splitter from '@/components/Splitter.vue'
import ResetSizes from '@/components/ResetSizes.vue'
import ScopeBar from '@/components/ScopeBar.vue'
import { useSizes } from '@/composables/useResize'
import { useWidth } from '@/composables/useWidth'

/* 칸 크기(W1-P3-06 S): 이력 표 | 상세 폭 — 분할선, 'fmc-web.history.*'에 기억 */
const SIZES = 'fmc-web.history'
const sizes = useSizes(SIZES)
const DETAIL_W = 330
const DETAIL_MIN = 170
const TABLE_MIN = 240
/** 최대 폭은 창 폭으로 깎지 않는다(좁은 창에서 분할선이 잠기지 않게) — 넓히면 .grid-pad 상자가 가로 스크롤 */
const DETAIL_MAX = Math.max(DETAIL_W * 2, 600)
const detailW = sizes.size('detail-w', DETAIL_W, DETAIL_MIN, DETAIL_MAX)
/** 표가 칸보다 넓으면(칸 안 가로 스크롤) 알림 글자 */
const tblBox = ref<HTMLElement | null>(null)
const tblEl = ref<HTMLElement | null>(null)
const tblBoxW = useWidth(tblBox, 1000)
const tblW = useWidth(tblEl, 900)
const tblScrolls = computed(() => tblW.value > tblBoxW.value + 1)

// 알람은 라인 상태 스토어(App.vue가 POLL_MS마다 조회)의 것을 쓴다(W1-P3-06 — 화면마다 따로 조회하지 않음)
const mon = useMonitorStore()
const toRow = (a: LiveAlert): AlertRow => ({
  alert_id: a.alert_id, at_ts: a.at_ts, equipment_id: a.equipment_id, hop_id: a.hop_id, kind: a.kind,
  from_state: a.from_state, to_state: a.to_state, message: a.message, action: a.action ?? '—', owner: a.owner ?? '—',
})
const rows = computed<AlertRow[]>(() => mon.alerts.map(toRow))
const kind = ref<'all' | AlertRow['kind']>('all')
const selectedId = ref<number>(0)
const loadError = computed(() => mon.loadError)
if (!mon.lastLoaded) void mon.load()

const KINDS = [
  { id: 'all', label: '전체' },
  { id: 'path', label: '경로(통신)' },
  { id: 'value', label: '값 이상' },
  { id: 'requal', label: '재인증' },
] as const

/**
 * 전체 ↔ 장비별(W1-P3-06 T 3): 장비 필터는 스토어 하나(mon.scopeEq) — 모니터링·로그와 같은 장비를 본다.
 * 장비별 기록 수는 종류 거르기까지 반영해 센다(그 조건에서 볼 것이 없으면 선택 상자에도 '기록 없음').
 */
const byKind = computed(() => rows.value.filter((r) => kind.value === 'all' || r.kind === kind.value))
const shown = computed(() => byKind.value.filter((r) => !mon.scopeEq || r.equipment_id === mon.scopeEq))
const counts = computed<Record<string, number>>(() => {
  const m: Record<string, number> = {}
  for (const r of byKind.value) m[r.equipment_id] = (m[r.equipment_id] ?? 0) + 1
  return m
})
/** 전체 보기에서 한 줄을 누르면 그 장비로 좁힌다(되돌아오는 길은 ScopeBar 상위 경로) */
function openRow(r: AlertRow) {
  selectedId.value = r.alert_id
  if (!mon.scopeEq) mon.selectUnit(r.equipment_id)
}
// 고른 행이 보이는 목록에 없으면 그 목록의 가장 최근 행(장비를 바꾸면 상세도 그 장비 것으로)
watch(shown, (rs) => { if (!rs.some((r) => r.alert_id === selectedId.value)) selectedId.value = rs[0]?.alert_id ?? 0 }, { immediate: true })
const sel = computed(() => shown.value.find((r) => r.alert_id === selectedId.value))
const timeline = computed(() =>
  sel.value
    ? rows.value
        .filter((r) => r.equipment_id === sel.value!.equipment_id && r.hop_id === sel.value!.hop_id)
        .sort((a, b) => a.at_ts.localeCompare(b.at_ts))
    : [],
)
const summary = computed(() => ({
  total: rows.value.length,
  path: rows.value.filter((r) => r.kind === 'path').length,
  value: rows.value.filter((r) => r.kind === 'value').length,
  requal: rows.value.filter((r) => r.kind === 'requal').length,
}))

const fmt = (ts: string) => ts.slice(5, 10).replace('-', '/') + ' ' + ts.slice(11, 19)
const STATE_KO: Record<string, string> = { ok: '정상', normal: '정상', delayed: '지연', down: '끊김', unknown: '확인 불가', alarm: '이상', anomaly: '이상', requal: '재인증' }
const ko = (s: string) => STATE_KO[s] ?? s
/** 행 색: 끊김·지연으로 바뀐 경로 전이는 네이비(FMC-F008-AC1과 같은 색, comm.css) */
function rowState(r: AlertRow) {
  if (r.kind !== 'path') return undefined
  if (r.to_state === 'down') return 'comm'
  if (r.to_state === 'delayed') return 'delayed'
  return undefined
}
function tagClass(s: string) {
  return s === 'down' ? 'comm' : s === 'alarm' || s === 'anomaly' ? 'alarm' : s === 'requal' ? 'requal' : s === 'delayed' ? 'delayed' : 'ok'
}
</script>

<template>
  <div class="page">
    <div class="bar">
      <div class="seg" data-testid="history-filter">
        <button v-for="k in KINDS" :key="k.id" :class="{ on: kind === k.id }" @click="kind = k.id">{{ k.label }}</button>
      </div>
      <ScopeBar id="history" :counts="counts" />
      <ResetSizes :prefix="SIZES" />
      <div class="summary" data-testid="history-summary">
        전체 {{ summary.total }}건 · 경로 {{ summary.path }} · 값 이상 {{ summary.value }} · 재인증 {{ summary.requal }}
        <span class="muted small">{{ apiMode === 'real' ? `최근 50건` : '목업 시뮬레이터(오늘)' }} · {{ POLL_MS / 1000 }}초마다 조회</span>
        <span v-if="loadError" class="err small" data-testid="history-error">조회 실패: {{ loadError }}</span>
      </div>
    </div>

    <div class="grid-pad pane-scroll"><div class="grid" :style="{ gridTemplateColumns: `minmax(${TABLE_MIN}px, 1fr) 10px ${detailW}px`, minWidth: `${detailW + 10 + TABLE_MIN}px` }">
      <section class="panel box-scroll">
        <h2>상태 전이 이력 <span class="muted small h-note">{{ mon.scopeEq ? `${mon.scopeEq} · ${shown.length}건` : `전체 8대 · ${shown.length}건` }} · 최근 순 · 행 선택 → 오른쪽 상세{{ mon.scopeEq ? '' : '(그 장비로 좁힘)' }}</span></h2>
        <p v-if="tblScrolls" class="small muted scroll-hint" data-testid="history-scroll-hint">표가 칸보다 넓음 — 표를 옆으로 밀거나 가운데 분할선을 끌어 넓히기</p>
        <div ref="tblBox" class="tbl-scroll">
        <table ref="tblEl" class="grid-table" data-testid="history-table">
          <thead>
            <tr><th>시각</th><th>설비</th><th>구간</th><th>이전 → 이후</th><th>내용</th><th>조치</th><th>담당</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="r in shown"
              :key="r.alert_id"
              data-testid="history-row"
              :data-state="rowState(r)"
              :class="{ sel: r.alert_id === selectedId }"
              @click="openRow(r)"
            >
              <td class="t">{{ fmt(r.at_ts) }}</td>
              <td><strong>{{ r.equipment_id }}</strong></td>
              <td>{{ r.hop_id ?? '—' }}</td>
              <td data-testid="history-transition">
                <span class="tag" :class="tagClass(r.from_state)" :data-state="tagClass(r.from_state) === 'comm' ? 'comm' : undefined">{{ ko(r.from_state) }}</span> →
                <span class="tag" :class="tagClass(r.to_state)" :data-state="tagClass(r.to_state) === 'comm' ? 'comm' : undefined">{{ ko(r.to_state) }}</span>
              </td>
              <td class="msg">{{ r.message }}</td>
              <td class="act">{{ r.action }}</td>
              <td class="act own">{{ r.owner }}</td>
            </tr>
            <!-- 기록이 없는 장비도 선택 상자에 나온다(T 3) → 고르면 빈 표가 아니라 '기록 없음' -->
            <tr v-if="!shown.length"><td colspan="7" class="none" data-testid="history-none">기록 없음 — {{ mon.scopeEq ? `${mon.scopeEq}는` : '이 조건에서는' }} 오늘 상태 전이가 없습니다{{ kind === 'all' ? '' : '(종류 거르기 적용 중)' }}</td></tr>
          </tbody>
        </table>
        </div>
      </section>

      <Splitter v-model="detailW" axis="x" :sign="-1" :min="DETAIL_MIN" :max="DETAIL_MAX" :def="DETAIL_W" label="이력 표 | 상세 폭" testid="history-split" />
      <aside class="panel detail box-scroll" data-testid="history-detail" :data-state="sel ? rowState(sel) : undefined">
        <h2>{{ sel ? `상태 전이 #${sel.alert_id}` : '상태 전이 상세' }}</h2>
        <p v-if="!sel" class="muted" data-testid="history-detail-none">기록 없음 — 왼쪽에서 행을 고르면 상세가 나옵니다</p>
        <dl v-if="sel" class="kv">
          <dt>설비</dt><dd>{{ sel.equipment_id }}</dd>
          <dt>구간</dt><dd>{{ sel.hop_id ?? '— (값 이상)' }}</dd>
          <dt>이전 상태</dt><dd>{{ ko(sel.from_state) }}</dd>
          <dt>이후 상태</dt><dd>{{ ko(sel.to_state) }}</dd>
          <dt>시각</dt><dd>{{ sel.at_ts.replace('T', ' ').slice(0, 19) }}</dd>
          <dt>내용</dt><dd>{{ sel.message }}</dd>
          <dt>담당</dt><dd>{{ sel.owner }}</dd>
        </dl>
        <h2 class="gap">같은 구간 흐름</h2>
        <ol class="tl" data-testid="history-timeline">
          <li v-for="t in timeline" :key="t.alert_id">{{ fmt(t.at_ts) }} {{ ko(t.from_state) }} → {{ ko(t.to_state) }}</li>
        </ol>
        <p class="foot muted">ops.alert 1행 = 상태 전이 1건(5항목, FMC-F001-AC4)</p>
      </aside>
    </div></div>
  </div>
</template>

<style scoped>
.err { color: var(--bad); }
.page { display: flex; flex-direction: column; }
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; padding: 8px 16px; border-bottom: 1px solid var(--line); }
.bar label { display: flex; align-items: center; gap: 6px; }
.seg { display: flex; }
.seg button { padding: 4px 14px; border-radius: 0; margin-left: -1px; }
.seg button:first-child { border-radius: 2px 0 0 2px; margin-left: 0; }
.seg button:last-child { border-radius: 0 2px 2px 0; }
.summary { margin-left: auto; font-weight: 600; }
.summary .muted { font-weight: 400; margin-left: 6px; white-space: nowrap; }
.grid-pad { padding: 8px 16px; }
.grid { display: grid; grid-template-columns: minmax(0, 1fr) 10px 330px; gap: 0; align-items: start; }
.h-note { font-weight: 400; margin-left: 6px; }
tr[data-testid='history-row'] { cursor: pointer; }
tr[data-testid='history-row'] td { vertical-align: middle; }
tr.sel:not([data-state]) td { background: var(--sel); }
tr.sel td:first-child { border-left: 3px solid var(--accent); }
.t { white-space: nowrap; }
td[data-testid='history-transition'] { white-space: nowrap; }
td.act { white-space: normal; min-width: 6.5em; }
td.act.own { white-space: nowrap; min-width: 0; } /* 조치·담당은 낱말 단위로 줄을 넘김 — 상세와 나란히 있을 때 표가 가로로 잘리지 않게 */
.detail { display: flex; flex-direction: column; gap: 4px; align-self: start; border: 1px solid transparent; }
/* 상세 칸을 좁혀도 항목 값이 한 글자씩 꺾이지 않게: 값 칸 최소 폭을 두고, 모자라면 칸 안에서 가로 스크롤(W1-P3-06 S) */
.detail dl.kv { grid-template-columns: max-content minmax(8em, 1fr); }
.detail .gap { margin-top: 12px; }
.detail p { margin: 8px 0 0; }
.tl { margin: 0; font-size: var(--fs-cell); }
/* W1-P3-06 S: 표는 자기 상자 안에서만 가로 스크롤. 내용 칸은 낱말 단위로 꺾고 너무 좁아지지 않게 */
.tbl-scroll { overflow-x: auto; }
.scroll-hint { margin: 0 0 4px; }
td.msg { min-width: 14em; }
td.none { color: var(--muted); white-space: normal; }
tr[data-testid='history-row'] td:not(.msg):not(.act) { white-space: nowrap; }
</style>
