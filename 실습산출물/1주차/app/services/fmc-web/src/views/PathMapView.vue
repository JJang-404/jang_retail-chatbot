<!--
  SCR-02 수집 경로 지도(D안) — 시제품 D(산출물/최종/FMC/시제품_D_수집경로지도)를 Vue 목업으로 옮김.
  설비별 경로(장비 PC → 통신 → 수집기 → Bronze → Silver → Gold)를 상태 색으로 보여 주고,
  필터 · 드릴다운(가상 공장 › 라인 1 › 설비 › 구간 판정 근거) · 흐름 재생을 한다.
  구간 상태·의심 구간은 목업 JSON(= fmc-data 판정 결과)을 그대로 쓴다(시제품 D의 suspect() 규칙은 가져오지 않음).
  시제품 D의 렌더러(@eraserlabs/diagrams-cli)는 쓰지 않고 HTML 상자로 그렸다.
  W1-P3-06 L: 구간 상태 unknown = '확인 불가(상류 끊김)' — 원인 구간 뒤라 판정 불가. 중립(보조 글자·점선), 원인 구간만 네이비 점멸.
  W1-P3-06 Q: 마지막 열 = 이상 구간 전부(fmc-data 0.3.0 PathStatus.faults — 끊김·지연·확인 불가, 원인 구간 표시). 원인 구간 하나만 보이지 않는다.
  W1-P3-06 S 배치(사용자 지적: 오른쪽 상세가 표를 덮어 장비 PC·LINK 칸이 안 보임 → "박스마다 크기 조절할 수 있는 자율성"):
    표 구역 | 분할선(Splitter: 끌기·←/→·두 번 누르면 기본, 브라우저에 기억) | 상세 구역 — 상세는 표 위에 절대 겹치지 않는다.
    창 폭에 따라 배치를 바꾸지 않는다. 표 구역이 표보다 좁으면 표 상자 안에서만 가로 스크롤(설비 열 고정), 점멸 칩도 그 상자 밖으로 나오지 않는다(isolation).
    [기본 크기로] = 이 화면 칸 크기 초기화.
    범례·필터 글자는 칸째 다음 줄로 넘기고 한 글자씩 꺾지 않는다.
-->
<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { useSizes } from '@/composables/useResize'
import { useWidth } from '@/composables/useWidth'
import Splitter from '@/components/Splitter.vue'
import ResetSizes from '@/components/ResetSizes.vue'
import { useMonitorStore } from '@/stores/monitor'
import type { Hop, PathStatus } from '@/api/types'
import { apiMode } from '@/api'
import { POLL_MS } from '@/config'
import { HOP_STATE_LABEL, HOP_UNKNOWN_LEGEND, kst, unknownNote as noteOf } from '@/api/real/adapt'

const mon = useMonitorStore()
// 라인 상태 스토어(App.vue가 POLL_MS마다 조회)의 경로 8개를 그대로 쓴다. 기본은 전부 정상(W1-P3-06)
if (!mon.lastLoaded) void mon.load()

const onlyAbnormal = ref(false)
const eqFilter = ref<string>('all')
const selectedEq = ref<string>('EQP-03')
const selectedHop = ref<string>('LINK-03')
const replayIdx = ref<number>(-1)
const replayMsg = ref<string>('')
let timer: ReturnType<typeof setInterval> | undefined

const rows = computed(() =>
  mon.paths.filter(
    (p) => (eqFilter.value === 'all' || p.equipment_id === eqFilter.value) && (!onlyAbnormal.value || p.hops.some((h) => h.state !== 'ok')),
  ),
)
const sel = computed(() => mon.paths.find((p) => p.equipment_id === selectedEq.value))
const hop = computed<Hop | undefined>(() => sel.value?.hops.find((h) => h.id === selectedHop.value))
const ratio = (h: Hop) => (h.age_s / h.expected_s).toFixed(1)
const hopHeads = computed(() => mon.paths[0]?.hops.map((h) => h.label) ?? [])
const stateLabel = (s: string) => HOP_STATE_LABEL[s as Hop['state']] ?? '정상'
/** 이상 구간 전부(경로 순서) — 원인·끊김·지연 먼저, 확인 불가는 뒤 */
/** 원인 구간 상태(끊김·지연) — 서버 note 가 없을 때만 확인 불가 괄호 글자(상류 끊김·상류 지연)를 고르는 데 쓴다 */
const causeOf = (p: PathStatus | undefined) => p?.hops.find((h) => h.id === p.suspect_hop)?.state ?? null
const pathOf = (eq: string) => mon.paths.find((p) => p.equipment_id === eq)
/** 확인 불가 글자: 구간이 속한 설비 경로의 원인 상태로 기본 글자를 고른다 */
const unknownNote = (h: Pick<Hop, 'note'>, eq: string = selectedEq.value) => noteOf(h, causeOf(pathOf(eq)))
const faultsOf = (p: PathStatus) => [...(p.faults ?? [])].sort((a, b) => Number(a.state === 'unknown') - Number(b.state === 'unknown'))

/* ── 표 | 상세 구역 폭(W1-P3-06 S) ── */
const SIZES = 'fmc-web.pathmap'
const sizes = useSizes(SIZES)
const DETAIL_W = 380
/** 최소 폭: 상세 = 항목 이름·값이 읽히는 폭, 표 구역 = 설비 열 + 구간 1칸(나머지는 표 상자 안 가로 스크롤) */
const DETAIL_MIN = 220
const TABLE_MIN = 260
/** 최대 폭은 창 폭으로 깎지 않는다(좁은 창에서 분할선이 잠기지 않게) — 넓히면 .split-pad 상자가 가로 스크롤 */
const DETAIL_MAX = Math.max(DETAIL_W * 2, 600)
const detailW = sizes.size('detail-w', DETAIL_W, DETAIL_MIN, DETAIL_MAX)
const tableEl = ref<HTMLTableElement | null>(null)
const tableBox = ref<HTMLElement | null>(null)
const splitStyle = computed(() => ({
  gridTemplateColumns: `minmax(${TABLE_MIN}px, 1fr) 10px ${detailW.value}px`,
  minWidth: `${detailW.value + 10 + TABLE_MIN}px`,
}))
/** 표 상자가 표보다 좁으면(가로 스크롤) 위에 알림 글자 */
const tableBoxW = useWidth(tableBox, 1000)
const tableW = useWidth(tableEl, 900)
const tableScrolls = computed(() => tableW.value > tableBoxW.value + 1)

function choose(eq: string, h: string) {
  selectedEq.value = eq
  selectedHop.value = h
}

/** 흐름 재생: 데이터 한 건이 경로를 따라 한 칸씩 — 의심 구간에서 멈춘다 */
function replay() {
  if (!sel.value) return
  clearInterval(timer)
  const stopAt = sel.value.suspect_hop ? sel.value.hops.findIndex((h) => h.id === sel.value!.suspect_hop) : sel.value.hops.length - 1
  replayIdx.value = 0
  replayMsg.value = ''
  timer = setInterval(() => {
    if (replayIdx.value >= stopAt) {
      clearInterval(timer)
      replayMsg.value = sel.value?.suspect_hop ? `${sel.value.suspect_hop}에서 멈춤(${stateLabel(sel.value.hops[stopAt]!.state)})` : '끝까지 도착'
      return
    }
    replayIdx.value++
  }, 250)
}
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="page">
    <div class="bar">
      <label>설비
        <select v-model="eqFilter" data-testid="pathmap-equipment">
          <option value="all">전체 {{ mon.paths.length }}대</option>
          <option v-for="p in mon.paths" :key="p.equipment_id" :value="p.equipment_id">{{ p.equipment_id }}</option>
        </select>
      </label>
      <label class="chk"><input v-model="onlyAbnormal" type="checkbox" data-testid="pathmap-filter-abnormal" /> 이상 있는 설비만</label>
      <span class="small muted">갱신 {{ mon.lastLoaded ? kst(mon.lastLoaded.toISOString()) : '—' }} · {{ POLL_MS / 1000 }}초마다 조회({{ apiMode === 'real' ? 'fmc-data' : '목업 시뮬레이터' }})</span>
      <ResetSizes :prefix="SIZES" />
      <div class="legend" data-testid="pathmap-legend">
        <span class="lg">정상 ≤ 기대×2</span>
        <span class="lg" data-state="delayed">지연 &gt; 기대×2</span>
        <span class="lg" data-state="comm">끊김 &gt; 기대×5</span>
        <span class="lg" data-state="unknown">{{ HOP_UNKNOWN_LEGEND }}</span>
      </div>
    </div>

    <nav class="crumb" data-testid="pathmap-breadcrumb">
      가상 공장 › 라인 1 › <strong>{{ selectedEq }}</strong> › <strong>{{ hop?.label }} {{ hop?.id }}</strong>
    </nav>

    <div class="split-pad pane-scroll"><div class="split" :style="splitStyle" data-testid="pathmap-split">
      <section class="panel map" data-testid="pathmap-table-region">
        <p v-if="tableScrolls" class="scroll-hint small muted" data-testid="pathmap-scroll-hint">표가 칸보다 넓음 — 표를 옆으로 밀거나 가운데 분할선을 끌어 넓히기(설비 열 고정)</p>
        <div ref="tableBox" class="map-scroll" data-testid="pathmap-table-scroll">
        <table ref="tableEl" class="grid-table map-table">
          <thead>
            <tr>
              <th>설비</th>
              <th v-for="(hd, i) in hopHeads" :key="hd">{{ i > 0 ? '→ ' : '' }}{{ hd }}</th>
              <th>이상 구간 · 담당</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in rows" :key="p.equipment_id" class="row" data-testid="pathmap-row" :class="{ sel: p.equipment_id === selectedEq }">
              <td>
                <div class="eq">
                  <strong>{{ p.equipment_id }}</strong>
                  <span class="proto muted">{{ p.protocol }}</span>
                </div>
              </td>
              <td v-for="(h, i) in p.hops" :key="h.id" class="hc">
                <button
                  class="hop"
                  :class="{
                    picked: p.equipment_id === selectedEq && h.id === selectedHop,
                    flow: p.equipment_id === selectedEq && replayIdx === i,
                    passed: p.equipment_id === selectedEq && replayIdx > i,
                    blink: h.state === 'comm',
                  }"
                  :data-state="h.state === 'ok' ? undefined : h.state"
                  data-testid="pathmap-hop"
                  :title="h.state === 'unknown' ? `${h.id} ${unknownNote(h, p.equipment_id).full} — 원인 구간에 가려 이 구간 상태를 알 수 없음` : h.id"
                  @click="choose(p.equipment_id, h.id)"
                >
                  <span v-if="h.state === 'unknown'" class="hs unk" data-testid="pathmap-hop-note"><span class="hst">{{ unknownNote(h, p.equipment_id).main }}</span><span v-if="unknownNote(h, p.equipment_id).sub" class="unk-note">{{ unknownNote(h, p.equipment_id).sub }}</span></span>
                  <span v-else class="hs"><span class="hst">{{ stateLabel(h.state) }}</span><span class="num">{{ h.age_s }}초</span></span>
                </button>
              </td>
              <td>
                <div v-if="p.faults" class="faults">
                  <button
                    v-for="f in faultsOf(p)"
                    :key="f.hop_id"
                    type="button"
                    class="suspect"
                    :class="{ unk: f.state === 'unknown' }"
                    :data-state="f.state"
                    :data-testid="f.cause ? 'pathmap-suspect' : 'pathmap-fault'"
                    :title="f.state === 'unknown' ? `${f.hop_id} ${unknownNote(f, p.equipment_id).full}` : `${f.hop_id} ${stateLabel(f.state)}`"
                    @click="choose(p.equipment_id, f.hop_id)"
                  >{{ f.hop_id }} {{ f.state === 'unknown' ? '확인 불가' : stateLabel(f.state) }}{{ f.cause ? ' · 원인' : '' }} · {{ f.owner || p.owner || '—' }}</button>
                </div>
                <span v-else-if="p.suspect_hop" class="suspect" :data-state="p.hops.find((h) => h.id === p.suspect_hop)?.state" data-testid="pathmap-suspect">
                  {{ p.suspect_hop }} · {{ p.owner }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
        </div>
      </section>

      <Splitter v-model="detailW" axis="x" :sign="-1" :min="DETAIL_MIN" :max="DETAIL_MAX" :def="DETAIL_W" label="표 | 상세 폭" testid="pathmap-split-handle" />

      <aside class="panel detail box-scroll" data-testid="pathmap-detail" :data-state="hop && hop.state !== 'ok' ? hop.state : undefined">
        <h2>{{ hop?.label }} <span class="tag" :class="hop?.state" :data-state="hop?.state === 'comm' ? 'comm' : undefined">{{ hop?.state === 'unknown' ? unknownNote(hop).full : stateLabel(hop?.state ?? 'ok') }}</span></h2>
        <dl class="kv" v-if="hop">
          <dt>설비</dt><dd>{{ selectedEq }}</dd>
          <dt>구간</dt><dd>{{ hop.id }}</dd>
          <dt>마지막 수신</dt><dd>{{ hop.last_seen }}</dd>
          <dt>기대 주기</dt><dd>{{ hop.expected_s }}초</dd>
          <dt>경과</dt><dd>{{ hop.state === 'unknown' ? '—' : `${hop.age_s}초 = 기대 × ${ratio(hop)}` }}</dd>
        </dl>
        <p v-if="hop?.state === 'unknown'" class="judge" data-testid="pathmap-judge">
          판정: {{ unknownNote(hop).full }} — 원인 구간 {{ sel?.suspect_hop ?? '' }}에 가려 이 구간 상태를 알 수 없음. 원인 구간부터 확인
        </p>
        <p v-else class="judge" data-testid="pathmap-judge">
          판정: 경과 {{ hop?.age_s }}초 = 기대 주기 {{ hop?.expected_s }}초 × {{ hop ? ratio(hop) : '' }} →
          {{ hop?.state === 'comm' ? '×5 초과, 끊김' : hop?.state === 'delayed' ? '×2 초과, 지연' : '×2 이하, 정상' }}
        </p>
        <p v-if="sel?.reason" class="reason">진단: {{ sel.reason }}</p>
        <button data-testid="pathmap-replay" @click="replay">흐름 재생</button>
        <p class="replay-msg" data-testid="pathmap-replay-msg">{{ replayMsg || '흐름 재생: 데이터 1건의 도착 위치를 구간 순서로 표시, 의심 구간에서 정지' }}</p>
      </aside>
    </div></div>
  </div>
</template>

<style scoped>
.page { display: flex; flex-direction: column; }
/* 필터 줄: 칸(라벨·범례 항목)째 다음 줄로 넘긴다 — 칸 안 글자는 꺾지 않음 */
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; padding: 8px 16px; border-bottom: 1px solid var(--line); }
.bar label { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
.chk input { width: 18px; height: 18px; margin: 0; }
.legend { margin-left: auto; display: flex; flex-wrap: wrap; gap: 4px 8px; }
.lg { padding: 1px 8px; border: 1px solid var(--line); font-size: var(--fs-cell); white-space: nowrap; }
.crumb { padding: 8px 16px 0; color: var(--muted); }
.crumb strong { color: var(--ink); white-space: nowrap; }
/* 표 | 분할선 | 상세 */
.split-pad { padding: 8px 16px; }
.split { display: grid; grid-template-columns: minmax(0, 1fr) 10px 380px; gap: 0; align-items: start; }
/* 표 구역: 자기 상자 안에서만 가로 스크롤. isolation으로 점멸 칩(쌓임 맥락)이 상자 밖으로 올라오지 않게 */
.map { min-width: 0; }
.scroll-hint { margin: 0 0 4px; }
.map-scroll { overflow-x: auto; isolation: isolate; }
.map-table { min-width: 100%; }
.map-table th, .map-table td { padding: 5px 5px; vertical-align: middle; }
.map-table th { white-space: normal; } /* '→ Bronze 원본 보존'은 낱말 단위로 두 줄까지 — 칸 폭을 글자 머리가 정하지 않게 */
/* 설비 열 고정(가로 스크롤해도 어느 설비 행인지 보임) */
.map-table th:first-child, .map-table td:first-child { position: sticky; left: 0; z-index: 1; background: var(--panel); box-shadow: 1px 0 0 var(--line-soft); }
.row.sel:not([data-state]) > td { background: var(--sel); }
.row.sel > td:first-child { border-left: 3px solid var(--accent); }
.eq { display: flex; flex-direction: column; white-space: nowrap; line-height: 1.35; }
.eq strong { font-size: var(--fs-body); }
.eq .proto { font-size: var(--fs-meta); }
/* 구간 칸: 상태·경과 한 줄(구간 ID는 열 머리·오른쪽 상세에). 정상은 글자만, 비정상만 색(comm.css). 칩은 칸보다 넓어지지 않고 칸이 칩만큼 넓어진다 */
.hop { width: 100%; display: flex; flex-direction: column; align-items: stretch; padding: 5px 8px; border: 1px solid transparent; background: transparent; text-align: left; font-size: var(--fs-cell); }
.hop .hs { display: flex; justify-content: space-between; gap: 6px; white-space: nowrap; }
.hop[data-state] .hst { font-weight: 600; font-size: var(--fs-body); }
/* 확인 불가(상류 끊김): 중립 — 보조 글자 + 점선 테두리, 바탕·점멸 없음. 원인 구간만 네이비(comm.css) */
.hop[data-state="unknown"] { border: 1px dashed var(--muted); color: var(--muted); }
.hop .hs.unk { flex-direction: column; gap: 0; line-height: 1.3; }
.unk-note { font-size: var(--fs-meta); }
.lg[data-state="unknown"] { border-style: dashed; border-color: var(--muted); color: var(--muted); }
.tag.unknown { color: var(--muted); border-color: var(--muted); border-style: dashed; }
.hop.picked { outline: 2px solid var(--accent); outline-offset: -2px; }
.hop.passed { border-bottom-color: var(--accent); }
.hop.flow { outline: 2px dashed var(--accent); outline-offset: -2px; }
.suspect { padding: 1px 8px; border: 1px solid; font-weight: 600; white-space: normal; min-width: 10em; font-size: var(--fs-cell); text-align: left; line-height: 1.35; } /* 담당까지 낱말 단위로 줄을 넘김(10글자 폭 밑으로는 안 줄어듦) */
.faults { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; }
.suspect.unk { border-style: dashed; border-color: var(--muted); color: var(--muted); font-weight: 400; background: transparent; }
.detail { display: flex; flex-direction: column; gap: 8px; min-width: 0; border: 1px solid transparent; }
.detail h2 { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
.detail dl.kv { grid-template-columns: max-content minmax(0, 1fr); }
.detail p { margin: 0; }
.judge { padding: 8px 0; border-top: 1px solid var(--line-soft); border-bottom: 1px solid var(--line-soft); font-size: var(--fs-key); font-weight: 600; }
.reason, .replay-msg { font-size: var(--fs-cell); }
.detail button { align-self: flex-start; }
</style>
