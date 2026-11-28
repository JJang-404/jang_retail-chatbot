<!--
  SCR-01 모니터링 — W1-P3-06 재설계: 정상으로 시작, 그래프, 장비 8대.
  정상: 라인 현황(8/8 정상·최대 수신 지연·오늘 알람·FP%) · 장비 8대 표(색 없음) · 선택 장비 센서 추세(기준선 ±3σ 띠) · 웨이퍼 trace · 수집 경로 · 설비 비교(TTTM)
  문제: 문제 장비 행·구간만 색 · 배너(무엇이·어디서·언제부터 + 7항목) · 그래프 이탈 점과 정상 구간 겹쳐 보기 · 영향 웨이퍼 · 조치 선택(장비 정지/자동 재인증)
  문제는 시연 줄(App.vue DemoBar)로 사람이 주입할 때만 생긴다(사용자 결정 "정상 고정 + 주입", FMC-F008-AC3·AC5).
  판정은 하지 않는다 — 상태·이탈 점·7항목은 fmc-data(목업은 시뮬레이터) 값을 그린다(ADR-203). 장비 3D는 쓰지 않는다(2D만).
  W1-P3-06 L: 추세 위에 장비 그림(EquipmentDiagram) — 센서 최신값 = GET /equipment/{id}/snapshot,
    이름표 누르면 그 센서가 추세 센서가 된다. 장비 상태(행과 같은 값)가 그림 덮개를 정한다(이상 적색 이름표, 끊김·미수신 네이비).
    센서 값 표(화면설계서 D-6)는 두지 않는다 — 값은 그림 이름표에만(같은 값 두 번 보이지 않게).
  W1-P3-06 N: 1440×900에서 그림과 추세가 한 화면에 — 그림 높이 340px(가로 523px)·추세 200px, 장비 제목 줄에 값 기준 시각·[그림 접기].
    접기 상태는 브라우저에 기억(localStorage, 못 쓰면 기본 펼침). 스냅샷 추세 대체 계산은 엔드포인트가 생겨 뺐다.
  W1-P3-06 P: 크기 조절 — 그림 아래 손잡이(끌기·화살표·두 번 누르면 기본)로 그림 높이, 열 경계 2개로 장비 목록·오른쪽 패널 폭.
    값은 브라우저에 기억. 이름표는 그림 크기에 맞춰 겹치지 않는 자리로 다시 놓인다(EquipmentDiagram).
  W1-P3-06 Q 동시 다발: 배너 = 이상 1건마다 1개(장비 수·건수 제한 없음, 6건 넘으면 '나머지 n건 펼치기'), 끊김 > 지연 > 값 이상 → 시작 순.
    장비 표 상태 칸 = 함께 있는 상태 전부(예: 통신 끊김 + 장비 이상 2). 오른쪽 패널 = 선택 장비 경로 이상 구간 전부 + 값 이상 계통 전부.
    장비 그림 = 이상 계통 센서 이름표 전부 적색(스냅샷 상태 + 판정 센서 전부).
  W1-P3-06 S 배치: 화면 폭에 따라 열 수를 바꾼다(가리거나 짜부라뜨리지 않음).
    3열(목록 | 가운데 | 오른쪽, 경계 2개) → 2열(목록 | 가운데, 오른쪽 패널은 아래 전체 폭) → 1열(위에서 아래로 쌓기, 경계 없음).
    끌어 둔 열 폭이 화면보다 크면 가운데가 최소 폭을 지키도록 보이는 폭만 줄인다(저장 값은 그대로).
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useHeight } from '@/composables/useWidth'
import { api, apiMode } from '@/api'
import type { LiveEquipment, PathFaultInfo, SensorInfo, Trace, Trend, TrendPoint, TttmRow, ValueAlarm } from '@/api/types'
import { delayWafers, detectEvents, kpiRate, ruleName, sensorName } from '@/api/labels'
import { shortWafer } from '@/api/shape'
import { HOP_STATE_LABEL, kst, unknownNote } from '@/api/real/adapt'
import { fmtNum, hhmm } from '@/charts/model'
import { STATE_LABEL, statesOf, useMonitorStore, type Fault } from '@/stores/monitor'
import HopChip from '@/components/HopChip.vue'
import TrendChart from '@/components/TrendChart.vue'
import TraceChart from '@/components/TraceChart.vue'
import EquipmentDiagram from '@/components/EquipmentDiagram.vue'
import { STEP_KO, type DiagramEquipmentState, type DiagramSensor } from '@/components/diagram/layout'
import { useSizes } from '@/composables/useResize'
import Splitter from '@/components/Splitter.vue'
import ResetSizes from '@/components/ResetSizes.vue'
import ScopeBar from '@/components/ScopeBar.vue'
import type { EquipmentSnapshot } from '@/api/types'

const mon = useMonitorStore()
const s = computed(() => mon.summary)
const focus = computed(() => mon.equipment.find((e) => e.equipment_id === mon.selected))
const focusPath = computed(() => mon.paths.find((p) => p.equipment_id === mon.selected))
/** 선택 장비의 값 이상 계통 전부(심한 순) · 경로 이상 구간 전부(경로 순서) — 스토어가 서버 값을 모은다 */
const focusValuesRaw = computed(() => mon.valueFaults(mon.selected))
const vaRaw = computed(() => focusValuesRaw.value[0] ?? null)
const focusPaths = computed(() => mon.pathFaults(mon.selected))
const focusStates = computed(() => (focus.value ? statesOf(focus.value) : []))
const isPath = computed(() => focusStates.value.includes('down') || focusStates.value.includes('delayed'))

/* ── 선택 장비 데이터: 센서 목록 · 추세(100매 → 최근 50 + 정상 구간 50) · trace · TTTM ── */
const sensors = ref<SensorInfo[]>([])
const svid = ref(1001)
const trend = ref<Trend | null>(null)
const overlayOn = ref(true)
const picked = ref('')
const trace = ref<Trace | null>(null)
const tttm = ref<TttmRow[]>([])
const dataError = ref('')

const shown = computed<Trend | null>(() => (trend.value ? { ...trend.value, points: trend.value.points.slice(-50) } : null))
const overlay = computed<TrendPoint[]>(() => (overlayOn.value && trend.value ? trend.value.points.slice(0, -50).slice(-50) : []))
const sensor = computed(() => sensors.value.find((x) => x.svid === svid.value))
/** 값 이상 7항목 + 화면 보충: 단위(센서 목록), 영향 웨이퍼(서버 영향 웨이퍼 + 같은 센서 추세의 적색 점) */
function augment(v: ValueAlarm): ValueAlarm {
  const unit = v.unit || sensors.value.find((x) => x.svid === v.svid)?.unit || ''
  // 이번 이상 것만: 시작 시각 1분 전(그 웨이퍼 시작) 뒤의 적색 점. 그 전 적색 점은 지난 이상(이력)이다
  const from = Date.parse(v.since ?? '') - 60_000
  const red = trend.value && trend.value.svid === v.svid
    ? trend.value.points.filter((p) => p.flagged && !(Date.parse(p.ts) < from)).map((p) => p.wafer_id)
    : []
  return { ...v, unit, affected_wafers: [...new Set([...v.affected_wafers, ...red])] }
}
const focusValues = computed(() => focusValuesRaw.value.map(augment))
/** 가장 심한 값 이상(조치 권장 기준) */
const va = computed(() => focusValues.value[0] ?? null)
const GROUP_KO: Record<string, string> = { rf: 'RF', gas: '가스', thermal: '온도', vacuum: '진공', oes: 'OES' }
const groupName = (g: string | undefined) => (g ? GROUP_KO[g] ?? g : '')
const num = (v: number, unit = '') => (Number.isFinite(v) ? `${fmtNum(v)}${unit ? ` ${unit}` : ''}` : '—')
/* ── 장비 그림: 스냅샷(조회 주기 = 라인 상태와 같은 POLL_MS) ── */
const snap = ref<EquipmentSnapshot | null>(null)
const snapError = ref('')
/** 목업 시뮬레이터 Step 이름(S1~S3) → 그림 Step 이름(실제 fmc-live 와 같은 STABILIZE·DEP·PURGE) */
const STEP_ALIAS: Record<string, string> = { S1: 'STABILIZE', S2: 'DEP', S3: 'PURGE' }
const diagramStep = computed(() => {
  const st = snap.value?.step_id || focus.value?.step_id || ''
  return STEP_ALIAS[st] ?? st
})
/** 그림 덮개 = 장비 행과 같은 상태(스토어). 행과 그림이 다르게 보이지 않게 스냅샷 상태는 행이 없을 때만 */
const diagramState = computed<DiagramEquipmentState>(() => focus.value?.state ?? snap.value?.state ?? 'normal')
/**
 * 스냅샷 센서 → 그림 이름표. 적색 = 스냅샷 이상 센서 + 값 이상 계통 전부의 판정 센서(대표 센서·sensors[]) — 알람 1건만 덮어쓰지 않는다.
 * 끊긴 장비도 끊기기 전 시작된 이상 센서는 적색(마지막 값). 기대값 = 그 계통 판정 기대값(있을 때)
 */
const alarmExpected = computed(() => {
  const m = new Map<number, number | null>()
  for (const v of focusValues.value) {
    for (const d of v.sensors ?? []) if (!m.has(d.svid)) m.set(d.svid, Number.isFinite(d.expected) ? d.expected! : null)
    m.set(v.svid, Number.isFinite(v.expected) ? v.expected : m.get(v.svid) ?? null)
  }
  return m
})
const diagramSensors = computed<DiagramSensor[]>(() =>
  (snap.value?.sensors ?? []).map((x) => {
    const alarm = alarmExpected.value.has(x.svid)
    const exp = alarmExpected.value.get(x.svid)
    return {
      svid: x.svid,
      sensor_name: x.sensor_name,
      unit: x.unit,
      value: x.value,
      expected: alarm && exp !== null && exp !== undefined ? exp : x.expected,
      state: alarm ? 'anomaly' : x.state,
    }
  }),
)
const snapNote = computed(() => (snap.value ? `센서 값 ${kst(snap.value.as_of)} 기준` : ''))

/* ── 그림 접기(브라우저에 기억 — 저장소를 못 쓰면 기본 펼침) ── */
const FOLD_KEY = 'fmc-web.monitor.diagram-folded'
function readFold(): boolean {
  try {
    return window.localStorage.getItem(FOLD_KEY) === '1'
  } catch {
    return false
  }
}
const folded = ref(readFold())
function toggleFold() {
  folded.value = !folded.value
  try {
    window.localStorage.setItem(FOLD_KEY, folded.value ? '1' : '0')
  } catch {
    /* 저장 못 해도 이번 화면에서는 접힘 유지 */
  }
}
/* ── 칸 크기(W1-P3-06 S, 사용자 지시 "박스마다 크기 조절할 수 있는 자율성") ──
 * 모든 구역 경계에 분할선(Splitter): 배너 영역 높이 · 장비 목록 | 가운데 | 오른쪽 폭 · 그림 높이 · 추세 높이.
 * 값은 브라우저에 기억(useSizes 'fmc-web.monitor.*'), [기본 크기로]로 한 번에 되돌림. 창 폭에 따라 배치를 바꾸지 않는다 —
 * 칸 내용이 칸보다 크면 칸 안에서 스크롤하고, 칸들이 창보다 넓어지면 .grid-pad 상자가 가로 스크롤한다(페이지 가로 넘침 0). */
const SIZES = 'fmc-web.monitor'
const sizes = useSizes(SIZES)
/** 그림 최대 높이 기본값(px). 1440×900에서 그림 + 추세가 접힘선 위에 들어가는 값(W1-P3-06 N 실측) */
const DIAGRAM_H = 390
const diagramH = sizes.size('diagram-h', DIAGRAM_H, 220, 820)
/** 추세 그래프 높이 */
const TREND_H = 190
const trendH = sizes.size('trend-h', TREND_H, 120, 600)
/** 배너 영역 높이(넘치면 영역 안 스크롤). 최소 = 배너 1개 */
const BANNER_H = 330
const BANNER_MIN = 110
const bannerH = sizes.size('banner-h', BANNER_H, BANNER_MIN, 4000)
const bannerInner = ref<HTMLElement | null>(null)
const bannerContentH = useHeight(bannerInner, BANNER_H)
/** 열 폭(px): 장비 목록 | 가운데 | 오른쪽 패널 */
const COL_L = 396
const COL_R = 306
/** 최소 폭: 칸 제목·첫 열(장비 ID·상태)이 읽히는 폭. 나머지 열은 칸 안 가로 스크롤 */
const COL_L_MIN = 130
const COL_R_MIN = 130
/** 가운데(그림·추세) 최소 폭 — 추세 축 글자·그래프가 읽히는 폭 */
const CENTER_MIN = 280
/** 칸 최대 폭은 창 폭으로 깎지 않는다 — 넓히면 .grid-pad 상자가 그만큼 가로 스크롤한다.
 * (창 폭으로 깎으면 좁은 창에서 최소 = 최대가 되어 분할선이 잠긴다 — 453px 실측) */
const COL_L_MAX = Math.max(COL_L * 2, 600)
const COL_R_MAX = Math.max(COL_R * 2, 600)
const SPLITS = 20
const colL = sizes.size('col-left', COL_L, COL_L_MIN, COL_L_MAX)
const colR = sizes.size('col-right', COL_R, COL_R_MIN, COL_R_MAX)
/** 그리드 최소 폭 = 지금 두 칸 폭 + 분할선 + 가운데 최소 — 칸을 넓히면 상자 스크롤 폭도 같이 늘어난다 */
const gridStyle = computed(() => ({
  gridTemplateColumns: `${colL.value}px 10px minmax(${CENTER_MIN}px, 1fr) 10px ${colR.value}px`,
  minWidth: `${colL.value + colR.value + SPLITS + CENTER_MIN}px`,
}))
/**
 * 조회 합치기(W1-P3-06 O): 조회 주기 5초 — 앞 조회가 아직 안 끝났으면 겹쳐 부르지 않고, 끝난 뒤 1번만 더 부른다(스토어 load와 같은 방식).
 */
function coalesce(fn: () => Promise<void>): () => Promise<void> {
  let inflight: Promise<void> | null = null
  let again = false
  return () => {
    if (inflight) {
      again = true
      return inflight
    }
    inflight = (async () => {
      do {
        again = false
        await fn()
      } while (again)
    })().finally(() => {
      inflight = null
    })
    return inflight
  }
}
const loadSnapshot = coalesce(loadSnapshotOnce)
async function loadSnapshotOnce() {
  const eq = mon.selected
  try {
    const r = await api.snapshot(eq)
    if (eq !== mon.selected) return
    snap.value = r
    snapError.value = ''
  } catch (e) {
    snapError.value = e instanceof Error ? e.message : String(e)
  }
}

const lastExpected = computed(() => {
  const p = shown.value?.points.at(-1)
  return p ? `${fmtNum(p.expected)}(±3σ ${fmtNum(p.lcl)}~${fmtNum(p.ucl)})` : '—'
})
const traceSteps = computed(() => (trace.value?.steps ?? []).map((x) => x.step_id).join(' · '))

async function loadSensors() {
  try {
    sensors.value = await api.sensors(mon.selected)
    if (sensors.value.length && !sensors.value.some((x) => x.svid === svid.value)) svid.value = sensors.value[0]!.svid
  } catch (e) {
    dataError.value = String(e)
  }
}
const loadData = coalesce(loadDataOnce)
async function loadDataOnce() {
  const eq = mon.selected
  try {
    const [tr, tt] = await Promise.all([api.trend(eq, svid.value, 100, 'pre'), api.tttm(svid.value)])
    if (eq !== mon.selected) return
    trend.value = tr
    tttm.value = tt
    const pts = tr.points
    // 기본 = 마지막 이탈 웨이퍼, 없으면 값이 나온 마지막 웨이퍼(진행 중 웨이퍼는 요약값 null — trace 가 덜 찼다)
    if (!pts.some((p) => p.wafer_id === picked.value)) picked.value = (pts.filter((p) => p.flagged).at(-1) ?? pts.filter((p) => p.value !== null).at(-1) ?? pts.at(-1))?.wafer_id ?? ''
    trace.value = picked.value ? await api.trace(eq, picked.value, svid.value, 'pre') : null
    dataError.value = ''
  } catch (e) {
    dataError.value = e instanceof Error ? e.message : String(e)
  }
}
async function pick(w: string) {
  picked.value = w
  trace.value = await api.trace(mon.selected, w, svid.value, 'pre').catch(() => null)
}

// 장비가 바뀌면 센서 목록부터. 값 이상 장비면 알람 센서를 먼저 보여 준다
watch(
  // vaRaw(알람 원본)만 본다 — va 는 추세가 바뀔 때마다 새로 계산되므로 여기 넣으면 loadData → trend → va → loadData 되풀이
  () => [mon.selected, vaRaw.value?.svid] as const,
  async ([, alarmSvid], old) => {
    if (!old || old[0] !== mon.selected) {
      // 다른 장비의 그래프가 남아 보이지 않게 먼저 비운다(조회 실패 때 이전 장비 그래프가 그대로 보였음)
      picked.value = ''
      trend.value = null
      trace.value = null
      snap.value = null
      await loadSensors()
      void loadSnapshot()
    }
    if (alarmSvid && alarmSvid !== svid.value) svid.value = alarmSvid
    else await loadData()
  },
  { immediate: true },
)
watch(svid, () => {
  picked.value = ''
  void loadData()
})
watch(() => mon.lastLoaded, () => {
  void loadData()
  void loadSnapshot()
})

/* ── 표시 도우미 ── */
const stateClass = (st: LiveEquipment['state']) => (st === 'down' ? 'comm' : st === 'anomaly' ? 'alarm' : st === 'delayed' ? 'delayed' : st === 'requal' ? 'requal' : 'ok')
const rowState = (st: LiveEquipment['state']) => (st === 'down' ? 'comm' : st === 'delayed' ? 'delayed' : undefined)
/** 상태 칸 글자 전부(심한 순). 값 이상이 여러 계통이면 '장비 이상 2'처럼 건수 */
function stateTags(e: LiveEquipment) {
  const st = statesOf(e)
  if (!st.length) return [{ st: 'normal' as const, label: STATE_LABEL.normal }]
  const n = e.value_anomalies?.length ?? mon.valueFaults(e.equipment_id).length
  return st.map((x) => ({ st: x, label: x === 'anomaly' && n > 1 ? `${STATE_LABEL.anomaly} ${n}` : STATE_LABEL[x] }))
}
const sinceText = (iso: string | null | undefined) => (iso ? hhmm(iso, true) : '—')

interface BannerItem { label: string; value: string; testid: string }
interface Banner { key: string; eq: string; kind: Fault['kind'] | 'alarm'; what: string; items: BannerItem[]; meta: string }
function valueBanner(f: Fault): Banner {
  const e = mon.equipment.find((x) => x.equipment_id === f.eq)
  // 선택 장비면 화면 보충본(단위·이번 이상 적색 웨이퍼)을 쓴다
  const v = (f.eq === mon.selected ? focusValues.value.find((x) => x.group === f.value!.group && x.svid === f.value!.svid) : null) ?? f.value!
  const g = groupName(v.group)
  return {
    key: f.key,
    eq: f.eq,
    kind: 'alarm',
    what: `${f.eq} 장비 이상${g ? `(${g})` : ''} · ${v.classification} · ${sinceText(f.since)}부터`,
    items: [
      { label: '장비', value: `${f.eq} · ${e?.chamber_id ?? '—'}`, testid: 'banner-equipment' },
      { label: '원인 분류', value: v.classification, testid: 'banner-class' },
      { label: '센서', value: sensorName(v.sensor_name), testid: 'banner-sensor' },
      { label: '값', value: `${num(v.value, v.unit)}${Number.isFinite(v.z) ? `(${v.z >= 0 ? '+' : ''}${v.z.toFixed(1)}σ)` : ''}`, testid: 'banner-value' },
      { label: '기대값', value: num(v.expected, v.unit), testid: 'banner-expected' },
      { label: '판정 규칙', value: ruleName(v.rule), testid: 'banner-rule' },
      { label: '권장 조치', value: v.recommended_action || '—', testid: 'banner-action' },
    ],
    meta: `영향 웨이퍼 ${v.affected_wafers.length}매 · 조치는 오른쪽 '조치 선택'에서 결정(재개는 사람 승인)`,
  }
}
function pathBanner(f: Fault): Banner {
  const e = mon.equipment.find((x) => x.equipment_id === f.eq)
  const p = mon.paths.find((x) => x.equipment_id === f.eq)
  const pf: PathFaultInfo | undefined = f.path
  const hop = p?.hops.find((h) => h.id === (pf?.hop_id ?? p?.suspect_hop))
  const age = pf?.gap_s ?? hop?.age_s ?? null
  const exp = pf?.expected_s ?? hop?.expected_s ?? null
  const owner = pf?.owner || (pf?.cause || !pf ? p?.owner : null) || '—'
  const a = pf ? mon.pathAlert(f.eq, pf.hop_id) : mon.activeAlert(f.eq)
  const hopId = pf?.hop_id ?? p?.suspect_hop
  const down = f.kind === 'comm'
  return {
    key: f.key,
    eq: f.eq,
    kind: f.kind,
    what: `${f.eq} ${down ? STATE_LABEL.down : STATE_LABEL.delayed} · ${hopId ?? '구간 확인 중'} · ${sinceText(f.since)}부터`,
    items: [
      { label: '장비', value: f.eq, testid: 'banner-equipment' },
      { label: '구간', value: hopId ? `${hopId}(${pf?.label ?? hop?.label ?? hopId})` : '—', testid: 'banner-hop' },
      { label: '경과', value: age !== null && exp ? `${Math.round(age)}초(기대 ${exp}초 × ${(age / exp).toFixed(1)})` : `${e?.last_rx_age_s ?? '—'}초`, testid: 'banner-age' },
      { label: '마지막 수신', value: hop?.last_seen ?? '—', testid: 'banner-last' },
      { label: '미수신', value: down ? `웨이퍼 trace·heartbeat(${e?.lot_id ?? '—'} 이후)` : '늦게 도착 중', testid: 'banner-missing' },
      { label: '담당', value: owner, testid: 'banner-owner' },
      { label: '조치', value: a?.action ?? (hopId ? `${hopId} 확인` : '구간 확인'), testid: 'banner-action' },
    ],
    meta: (pf ? (pf.cause ? p?.reason : pf.note) : p?.reason) ?? '',
  }
}
const banners = computed<Banner[]>(() => mon.faults.map((f) => (f.kind === 'value' ? valueBanner(f) : pathBanner(f))))
/** 배너는 6건까지 펼쳐 두고 나머지는 접는다(이상은 전부 보이게 — 접힌 건수를 단추에 표시) */
const BANNER_MAX = 6
const bannersOpen = ref(false)
const shownBanners = computed(() => (bannersOpen.value ? banners.value : banners.value.slice(0, BANNER_MAX)))
const hiddenBanners = computed(() => Math.max(0, banners.value.length - BANNER_MAX))

/**
 * 전체 알람 패널(W1-P3-06 T 3) — 지금 살아 있는 알람을 라인 8대에 걸쳐 **한 목록**으로.
 * 배너와 같은 원천(mon.faults)을 쓴다 — 배너는 심한 몇 건의 7항목 상세, 이 패널은 빠짐없는 전체 목록(장비·구간/센서·분류·시작·경과·심각도).
 * 한 줄을 누르면 그 장비로 좁혀진다(이력·로그도 같은 장비가 된다 — 스토어 하나).
 */
function elapsedText(ms: number): string {
  const s = Math.round(ms / 1000)
  if (s < 60) return `${s}초`
  if (s < 3600) return `${Math.floor(s / 60)}분 ${s % 60}초`
  return `${Math.floor(s / 3600)}시간 ${Math.floor((s % 3600) / 60)}분`
}
const boardRows = computed(() =>
  mon.faults.filter((f) => !mon.scopeEq || f.eq === mon.scopeEq).map((f) => {
    const ms = f.since ? (mon.lastLoaded?.getTime() ?? Date.now()) - Date.parse(f.since) : NaN
    return {
      key: f.key,
      eq: f.eq,
      state: f.kind === 'value' ? undefined : (f.kind as 'comm' | 'delayed'),
      where: f.kind === 'value' ? sensorName(f.value?.sensor_name ?? '—') : f.path?.hop_id ?? '구간 확인 중',
      what: f.kind === 'value' ? f.value?.classification || '값 이상' : f.kind === 'comm' ? STATE_LABEL.down : STATE_LABEL.delayed,
      // 좁은 칸에 6칸을 넣어야 해 분까지만(초는 배너·오른쪽 패널에 있다)
      since: f.since ? hhmm(f.since) : '—',
      elapsed: Number.isFinite(ms) && ms >= 0 ? elapsedText(ms) : '—',
      sev: f.kind === 'delayed' ? '주의' : '알람',
    }
  }),
)
/** 장비별 건수(이상이 있는 장비만) */
const boardCounts = computed(() => mon.equipment.map((e) => ({ id: e.equipment_id, n: mon.faultCounts[e.equipment_id] ?? 0 })).filter((x) => x.n > 0))
/** 전체 알람 패널 높이(넘치면 패널 안 스크롤) */
const BOARD_H = 300
const BOARD_MIN = 120
const boardH = sizes.size('board-h', BOARD_H, BOARD_MIN, 2000)

/* ── 오른쪽 패널: 경로 이상 구간 ── */
const pathAlarms = computed(() => focusPaths.value.filter((f) => f.state === 'comm' || f.state === 'delayed'))
const causeFault = computed(() => focusPaths.value.find((f) => f.cause) ?? pathAlarms.value[0])
/** 원인 구간 상태 — 서버 note 가 없을 때만 확인 불가 괄호 글자(상류 끊김·상류 지연)를 고른다 */
const causeState = computed(() => causeFault.value?.state ?? focusPath.value?.hops.find((h) => h.id === focusPath.value?.suspect_hop)?.state ?? null)
const hopStateText = (f: PathFaultInfo) => (f.state === 'unknown' ? unknownNote(f, causeState.value).full : HOP_STATE_LABEL[f.state])
const sideMode = computed(() => (focusValues.value.length ? 'value' : isPath.value || focusPaths.value.length ? 'path' : 'normal'))

/** TTTM 웨이퍼 수(서버 FMC_TTTM_WAFERS — 장비별 n_wafers 최대값, 없으면 목업 20) */
const tttmN = computed(() => Math.max(0, ...tttm.value.map((r) => r.n_wafers ?? 0)) || 20)
const tttmRows = computed(() => [...tttm.value].sort((a, b) => Math.abs(b.delta_sigma) - Math.abs(a.delta_sigma)))
const chosen = ref<Record<string, string>>({})
const ACTIONS = [
  { id: 'stop', label: '장비 정지', desc: '투입 정지 → 분류별 점검표 → 재인증 또는 재개' },
  { id: 'requal', label: '자동 재인증', desc: '더미 투입·시즈닝 → 2매 연속 회복이면 재개 승인 대기' },
]
const recommended = (id: string) => (id === 'requal' ? !!va.value?.recommended_action.includes('재인증') : !va.value?.recommended_action.includes('재인증'))
const sortedActions = computed(() => [...ACTIONS].sort((x, y) => Number(recommended(y.id)) - Number(recommended(x.id))))
</script>

<template>
  <div class="page" :data-line-state="mon.lineState">
    <!-- 라인 현황 -->
    <section v-if="s" class="line" data-testid="line-summary">
      <div class="kpi" data-testid="line-normal"><span class="k">정상</span><strong class="v">{{ s.normal }}/{{ s.equipment_total }}</strong></div>
      <div v-if="s.anomaly" class="kpi bad" data-testid="line-anomaly"><span class="k">장비 이상</span><strong class="v">{{ s.anomaly }}</strong></div>
      <div v-if="s.down" class="kpi" data-state="comm" data-testid="line-down"><span class="k">통신 끊김</span><strong class="v">{{ s.down }}</strong></div>
      <div v-if="s.delayed" class="kpi" data-state="delayed" data-testid="line-delayed"><span class="k">통신 지연</span><strong class="v">{{ s.delayed }}</strong></div>
      <div class="kpi" data-testid="line-freshness"><span class="k">최대 수신 지연</span><strong class="v">{{ s.freshness_max_s }}<small>초</small></strong></div>
      <div class="kpi" data-testid="line-alarms"><span class="k">오늘 알람</span><strong class="v">{{ s.alarms_today }}<small>건</small></strong></div>
      <div class="kpi" data-testid="line-fp"><span class="k">오경보(FP)</span><strong class="v" :class="{ wait: s.kpi.fp_rate === null }">{{ kpiRate(s.kpi.fp_rate, 'fp', s.kpi.judged_wafers) }}</strong></div>
      <div class="kpi" data-testid="line-detect"><span class="k">탐지율(건)</span><strong class="v" :class="{ wait: s.kpi.detection_rate === null }">{{ kpiRate(s.kpi.detection_rate, 'detect', s.kpi.judged_wafers, 0) }}</strong><span v-if="detectEvents(s.kpi)" class="sub" data-testid="line-detect-events">{{ detectEvents(s.kpi) }}</span></div>
      <div v-if="s.kpi.detect_delay_wafers_p50 !== undefined" class="kpi" data-testid="line-delay"><span class="k">탐지 지연</span><strong class="v" :class="{ wait: s.kpi.detect_delay_wafers_p50 === null }">{{ delayWafers(s.kpi.detect_delay_wafers_p50) }}</strong></div>
      <div class="kpi" data-testid="line-judged"><span class="k">판정 웨이퍼</span><strong class="v">{{ s.kpi.judged_wafers.toLocaleString() }}<small>매</small></strong></div>
      <span class="muted small upd">{{ apiMode === 'mock' ? '목업' : 'fmc-data' }} · 갱신 {{ mon.lastLoaded ? kst(mon.lastLoaded.toISOString()) : '—' }}</span>
      <ResetSizes class="reset" :prefix="SIZES" />
    </section>

    <!-- 문제일 때만: 배너 = 이상 1건마다 1개(무엇이·어디서·언제부터 + 7항목). 끊김 > 지연 > 값 이상, 같은 종류는 먼저 시작한 것부터 -->
    <div v-if="shownBanners.length" class="banners box-scroll" data-testid="banner-area" :style="{ maxHeight: `${bannerH}px` }"><div ref="bannerInner" class="banners-in">
    <section
      v-for="b in shownBanners"
      :key="b.key"
      class="banner"
      :class="b.kind"
      :data-state="b.kind === 'comm' || b.kind === 'delayed' ? b.kind : undefined"
      :data-eq="b.eq"
      :data-fault-kind="b.kind === 'alarm' ? 'value' : b.kind"
      data-testid="alarm-banner"
    >
      <div class="what">{{ b.what }}</div>
      <div class="items">
        <span v-for="it in b.items" :key="it.testid" class="item" :data-testid="it.testid"><span class="lab">{{ it.label }}</span> {{ it.value }}</span>
      </div>
      <div v-if="b.meta" class="meta">{{ b.meta }}</div>
    </section>
    <div v-if="hiddenBanners" class="banner-more">
      <button type="button" data-testid="banner-more" :aria-expanded="bannersOpen" @click="bannersOpen = !bannersOpen">
        {{ bannersOpen ? `접기(${BANNER_MAX}건만 보기)` : `나머지 ${hiddenBanners}건 펼치기` }}
      </button>
      <span class="muted small">이상 전체 {{ banners.length }}건</span>
    </div>
    </div></div>
    <div v-if="shownBanners.length" class="banner-split"><Splitter
      v-model="bannerH"
      axis="y"
      :min="BANNER_MIN"
      :max="Math.max(BANNER_MIN, bannerContentH)"
      :def="BANNER_H"
      label="배너 영역 높이"
      testid="banner-resize"
      :text="bannerContentH > bannerH ? `배너 영역 · 끌어서 늘리면 나머지 배너 보임` : '배너 영역 높이 · 끌기'"
    /></div>

    <div class="grid-pad pane-scroll"><div class="grid" :style="gridStyle">
      <!-- 왼쪽 열: 장비 8대 + 전체 알람 패널 -->
      <div class="col-l">
      <aside class="panel list box-scroll" data-testid="box-equipment-list">
        <h2>장비 {{ mon.equipment.length }}대</h2>
        <table class="grid-table eq-table" data-testid="equipment-list">
          <thead><tr><th>장비</th><th>상태</th><th class="num">수신 경과</th><th>LOT · 웨이퍼</th><th>Step</th></tr></thead>
          <tbody>
            <tr
              v-for="e in mon.equipment"
              :key="e.equipment_id"
              class="eq-row"
              :class="{ sel: e.equipment_id === mon.selected }"
              :data-state="rowState(e.state)"
              :data-eq-state="e.state"
              data-testid="equipment-row"
              tabindex="0"
              @click="mon.selectUnit(e.equipment_id)"
              @keydown.enter="mon.selectUnit(e.equipment_id)"
            >
              <td><strong>{{ e.equipment_id }}</strong></td>
              <td class="st-cell">
                <span
                  v-for="t in stateTags(e)"
                  :key="t.st"
                  class="tag"
                  :class="[stateClass(t.st), { blink: t.st === 'down' }]"
                  :data-state="t.st === 'down' ? 'comm' : undefined"
                  :data-st="t.st"
                  data-testid="equipment-state"
                >{{ t.label }}</span>
              </td>
              <td class="num">{{ e.last_rx_age_s }}초</td>
              <td class="lot" :title="`${e.lot_id} · ${e.wafer_id}`" data-testid="equipment-wafer">{{ shortWafer(e.wafer_id, e.lot_id) }}</td>
              <td :title="e.step_id">{{ STEP_KO[STEP_ALIAS[e.step_id] ?? e.step_id] ?? e.step_id }}</td>
            </tr>
          </tbody>
        </table>
        <p class="foot muted">수신 경과 = 마지막 heartbeat 뒤 초. 30초 초과 지연 · 75초 초과 끊김</p>
      </aside>

      <!-- 전체 알람(라인 8대) — 지금 살아 있는 알람 전부. 배너는 상세, 여기는 빠짐없는 목록 -->
      <section class="panel board box-scroll" data-testid="alarm-board" :style="{ maxHeight: `${boardH}px` }">
        <h2>전체 알람 {{ boardRows.length }}건 <span class="muted small h-note">{{ mon.scopeEq ?? `라인 ${mon.equipment.length}대` }} · 줄을 누르면 그 장비</span></h2>
        <ScopeBar id="alarm" :counts="mon.faultCounts" />
        <p v-if="!boardRows.length" class="muted none" data-testid="alarm-board-none">
          {{ mon.scopeEq ? `${mon.scopeEq} 알람 없음 — 기록 없음` : `현재 알람 없음 — 장비 ${mon.equipment.length}대 정상` }}
        </p>
        <table v-else class="grid-table board-table" data-testid="alarm-board-table">
          <thead><tr><th>장비</th><th>구간 · 센서</th><th>분류</th><th>시작</th><th>경과</th><th>심각도</th></tr></thead>
          <tbody>
            <tr
              v-for="r in boardRows"
              :key="r.key"
              class="board-row"
              data-testid="alarm-board-row"
              :data-state="r.state"
              :data-eq="r.eq"
              :class="{ sel: r.eq === mon.selected }"
              tabindex="0"
              @click="mon.selectUnit(r.eq)"
              @keydown.enter="mon.selectUnit(r.eq)"
            >
              <td><strong>{{ r.eq }}</strong></td>
              <td>{{ r.where }}</td>
              <td>{{ r.what }}</td>
              <td>{{ r.since }}</td>
              <td>{{ r.elapsed }}</td>
              <td><span class="tag" :class="r.state ?? 'alarm'" :data-state="r.state === 'comm' ? 'comm' : undefined">{{ r.sev }}</span></td>
            </tr>
          </tbody>
        </table>
        <div v-if="boardCounts.length" class="counts" data-testid="alarm-board-counts">
          <span class="lab">장비별</span>
          <span v-for="c in boardCounts" :key="c.id" class="cnt" data-testid="alarm-board-count" @click="mon.selectUnit(c.id)">{{ c.id }} {{ c.n }}건</span>
        </div>
      </section>
      <Splitter v-model="boardH" axis="y" :min="BOARD_MIN" :max="2000" :def="BOARD_H" label="전체 알람 패널 높이" testid="board-resize" :text="`전체 알람 높이 ${boardH} · 끌기`" />
      </div>

      <Splitter v-model="colL" axis="x" :sign="1" :min="COL_L_MIN" :max="COL_L_MAX" :def="COL_L" label="장비 목록 폭" testid="col-split-left" />

      <!-- 선택 장비: 추세 · trace · 경로 -->
      <section class="panel center box-scroll" data-testid="box-center">
        <div class="stage-head">
          <h2 data-testid="focus-head">{{ focus?.equipment_id }} · {{ focus?.chamber_id }} · {{ focus?.recipe_id }}</h2>
          <!-- 상태 글자는 그림 머리에 있으므로 그림이 안 보일 때만 -->
          <span v-if="focus && (!snap || folded)" class="tag" :class="stateClass(focus.state)" :data-state="focus.state === 'down' ? 'comm' : undefined" data-testid="focus-state">{{ STATE_LABEL[focus.state] }}</span>
          <span v-if="snap && !folded" class="small muted snap-note" :data-source="snap.source" data-testid="diagram-source" title="이름표를 누르면 아래 추세가 그 센서로 바뀜">{{ snapNote }}</span>
          <button type="button" class="fold" data-testid="diagram-fold" :aria-expanded="!folded" @click="toggleFold">{{ folded ? '그림 펼치기' : '그림 접기' }}</button>
        </div>
        <!-- 장비 그림(EquipmentDiagram, W1-P3-06 F). 스냅샷이 오기 전·접었을 때는 자리를 차지하지 않는다 -->
        <div class="slot-diagram" data-testid="slot-equipment-diagram"><EquipmentDiagram
          v-if="snap && !folded"
          :sensors="diagramSensors"
          :step-id="diagramStep"
          :equipment-state="diagramState"
          :selected-svid="svid"
          :equipment-id="focus?.equipment_id ?? snap.equipment_id"
          :max-stage-height="diagramH"
          @select="(x) => (svid = x)"
        /><Splitter
          v-if="snap && !folded"
          v-model="diagramH"
          axis="y"
          :min="220"
          :max="820"
          :def="DIAGRAM_H"
          label="그림 크기"
          testid="diagram-resize"
          :text="`그림 크기 ${diagramH} · 끌기`"
        /><p v-if="snapError" class="err small" data-testid="snapshot-error">센서 값 조회 실패: {{ snapError }}</p></div>
        <div class="controls">
          <label>센서
            <select v-model.number="svid" data-testid="sensor-select">
              <option v-for="x in sensors" :key="x.svid" :value="x.svid">{{ sensorName(x.sensor_name) }} ({{ x.unit }})</option>
            </select>
          </label>
          <label class="chk"><input v-model="overlayOn" type="checkbox" data-testid="overlay-toggle" /> 정상 구간 겹쳐 보기</label>
          <span class="muted small">SVID {{ svid }} · {{ sensor?.sampling_hz }} Hz · 웨이퍼 {{ trend?.stat === 'mean' || !trend ? '평균' : trend.stat }}</span>
        </div>
        <p v-if="focus?.state === 'down'" class="nodata" data-state="comm" data-testid="trend-nodata">{{ shown?.points.at(-1) ? hhmm(shown.points.at(-1)!.ts, true) : '—' }} 이후 미수신 — 그래프는 마지막 수신 웨이퍼까지</p>
        <TrendChart v-if="shown" :trend="shown" :overlay="overlay" :height="trendH" :selected-wafer="picked" :rule-label="ruleName" @pick="pick" />
        <Splitter v-if="shown" v-model="trendH" axis="y" :min="120" :max="600" :def="TREND_H" label="추세 그래프 높이" testid="trend-resize" :text="`추세 높이 ${trendH} · 끌기`" />
        <div class="legend-row">
          <span><span class="sw mean" />기대값(세정 후 매수 반영) {{ lastExpected }}</span>
          <span><span class="sw band" />±3σ(σ {{ shown ? fmtNum(shown.baseline.sigma) : '—' }}, {{ shown?.baseline.learned_from_wafers }}매 학습)</span>
          <span v-if="overlayOn"><span class="sw ov" />정상 구간(직전 50매 중 띠 안 점)</span>
          <span data-testid="trend-flag-count"><span class="sw flag" />이탈 {{ shown?.points.filter((p) => p.flagged).length ?? 0 }}매</span>
          <span>점 누르면 아래 trace</span>
        </div>
        <p v-if="dataError" class="err small" data-testid="data-error">그래프 조회 실패: {{ dataError }}</p>

        <h3 class="sub">웨이퍼 <span :title="picked">{{ shortWafer(picked) }}</span> trace <span class="muted small" :title="`Step ${traceSteps}`">전처리 뒤 값 · 제외 점·사유는 '데이터 확인'</span></h3>
        <TraceChart v-if="trace" :trace="trace" :height="128" :title="picked" :markers="false" />

        <div class="strip" data-testid="path-strip">
          <h3 class="sub">수집 경로 {{ mon.selected }} <span class="muted small">경과 / 기대 주기(초) · ×2 초과 지연 · ×5 초과 끊김</span></h3>
          <div class="hops">
            <template v-for="(h, i) in focusPath?.hops ?? []" :key="h.id">
              <span v-if="i > 0" class="arrow">→</span>
              <HopChip :hop="h" :blink="true" :cause="causeState" />
            </template>
          </div>
        </div>
      </section>

      <Splitter v-model="colR" axis="x" :sign="-1" :min="COL_R_MIN" :max="COL_R_MAX" :def="COL_R" label="오른쪽 패널 폭" testid="col-split-right" />

      <!-- 오른쪽: 정상 = 판정 성능·TTTM / 문제 = 분류·근거·영향 웨이퍼·조치 선택 -->
      <aside class="panel side box-scroll" data-testid="side-panel" :data-mode="sideMode">
        <!-- 경로 이상 구간 전부(끊김·지연이 값 이상보다 먼저). 확인 불가 구간도 목록에 남긴다 -->
        <template v-if="isPath || focusPaths.length">
          <div class="comm-box" :data-state="pathAlarms.some((f) => f.state === 'comm') || focusStates.includes('down') ? 'comm' : 'delayed'" data-testid="comm-evidence">
            <h2 class="em">{{ focusStates.includes('down') ? STATE_LABEL.down : STATE_LABEL.delayed }} · 이상 구간 {{ focusPaths.length }}개</h2>
            <div v-for="f in focusPaths" :key="f.hop_id" class="pf" :data-hop-state="f.state" data-testid="side-path-fault">
              <dl class="kv">
                <dt>구간</dt><dd>{{ f.hop_id }}({{ f.label }}){{ f.cause ? ' · 원인 구간' : '' }}</dd>
                <dt>상태</dt><dd>{{ hopStateText(f) }}{{ f.state !== 'unknown' && f.gap_s !== null ? ` · ${Math.round(f.gap_s)}초` : '' }}</dd>
                <dt>담당</dt><dd>{{ f.owner || '—' }}</dd>
                <dt>시작</dt><dd>{{ sinceText(f.since) }}</dd>
              </dl>
              <p v-if="f.state === 'unknown'" class="reason">원인 구간에 가려 이 구간 상태는 판단 불가 — 원인 구간부터 확인</p>
            </div>
            <dl v-if="focusPath?.reason" class="kv"><dt>근거</dt><dd class="reason">{{ focusPath.reason }}</dd></dl>
            <h3>조치</h3>
            <ol data-testid="comm-actions">
              <li>{{ causeFault?.hop_id ?? focusPath?.suspect_hop ?? '구간' }} 상태 확인({{ causeFault?.owner || focusPath?.owner || '담당' }})</li>
              <li>앞 구간(장비 PC) heartbeat 정상 여부 확인</li>
              <li>복구 뒤 빈 구간 웨이퍼 재전송 여부 확인</li>
            </ol>
          </div>
        </template>

        <!-- 값 이상 계통 전부(심한 순) -->
        <template v-if="focusValues.length">
          <h2 class="bad-h" :class="{ gap: isPath || focusPaths.length }">값 이상 {{ focusValues.length }}건 · 분류·근거</h2>
          <div v-for="(v, i) in focusValues" :key="`${v.group}|${v.svid}`" class="va" :data-group="v.group" data-testid="side-value-anomaly">
            <h3 class="va-h">{{ i + 1 }}. {{ groupName(v.group) || '값' }} · {{ v.classification }}</h3>
            <dl class="kv" data-testid="side-classify">
              <dt>분류</dt><dd>{{ v.classification }}</dd>
              <dt>센서</dt><dd>{{ sensorName(v.sensor_name) }}</dd>
              <dt>값 / 기대</dt><dd>{{ num(v.value) }} / {{ num(v.expected, v.unit) }}</dd>
              <dt>판정</dt><dd>{{ ruleName(v.rule) }}</dd>
              <dt>시작</dt><dd>{{ sinceText(v.since) }}</dd>
            </dl>
            <h3 class="va-w">영향 웨이퍼 {{ v.affected_wafers.length }}매</h3>
            <div class="wafers" data-testid="affected-wafers"><span v-for="w in v.affected_wafers" :key="w" class="tag alarm" :title="w">{{ shortWafer(w) }}</span></div>
          </div>
          <h2 class="gap">조치 선택 <span class="muted small">권장 위 · 재개는 사람 승인</span></h2>
          <button
            v-for="a in sortedActions"
            :key="a.id"
            class="action"
            :class="{ rec: recommended(a.id), on: chosen[mon.selected] === a.id }"
            data-testid="action-option"
            @click="chosen[mon.selected] = a.id"
          >
            <strong>{{ a.label }}{{ recommended(a.id) ? ' · 권장' : '' }}</strong>
            <span class="small muted">{{ a.desc }}</span>
          </button>
          <p v-if="chosen[mon.selected]" class="small" data-testid="action-chosen">선택: {{ ACTIONS.find((a) => a.id === chosen[mon.selected])?.label }} — 화면 기록만(조치 기록 API 미구현, 화면설계서 §5 S-7)</p>
        </template>

        <template v-if="!focusValues.length && !isPath && !focusPaths.length">
          <h2>판정 성능</h2>
          <dl v-if="s" class="kv" data-testid="judge-perf">
            <dt>판정 웨이퍼</dt><dd>{{ s.kpi.judged_wafers.toLocaleString() }}매</dd>
            <dt>오경보(FP)</dt><dd>{{ kpiRate(s.kpi.fp_rate, 'fp', s.kpi.judged_wafers) }}</dd>
            <dt>탐지율(건)</dt><dd>{{ kpiRate(s.kpi.detection_rate, 'detect', s.kpi.judged_wafers, 0) }}<template v-if="detectEvents(s.kpi)"> · {{ detectEvents(s.kpi) }}</template></dd>
            <template v-if="s.kpi.detect_delay_wafers_p50 !== undefined"><dt>탐지 지연</dt><dd>{{ delayWafers(s.kpi.detect_delay_wafers_p50) }}</dd></template>
            <dt>판정 규칙</dt><dd>5σ 1매 · 3매 연속 3σ · EWMA</dd>
          </dl>
          <p class="foot muted">{{ apiMode === 'mock' ? 'FP는 목업 고정값(시제품 E 시뮬레이션 수준) · 탐지율·지연은 주입한 값 이상으로 계산' : 'fmc-data KPI' }}</p>
        </template>

        <h2 class="gap">설비 비교(TTTM) <span class="muted small">{{ sensorName(trend?.sensor_name ?? '') }} 최근 {{ tttmN }}매 평균{{ apiMode === 'real' ? '(세정 후 매수 보정, 나머지 장비 대비)' : '' }}</span></h2>
        <table class="grid-table tttm" data-testid="tttm-table">
          <thead><tr><th>장비</th><th class="num">평균</th><th class="num">라인 대비</th><th>비고</th></tr></thead>
          <tbody>
            <tr v-for="r in tttmRows" :key="r.equipment_id" :class="{ me: r.equipment_id === mon.selected }" data-testid="tttm-row">
              <td>{{ r.equipment_id }}</td>
              <td class="num">{{ fmtNum(r.mean) }}</td>
              <td class="num">{{ r.delta_sigma >= 0 ? '+' : '' }}{{ r.delta_sigma.toFixed(1) }}σ</td>
              <td>{{ (r.matching_check ?? Math.abs(r.delta_sigma) >= 3) ? '매칭 점검' : '' }}</td>
            </tr>
          </tbody>
        </table>
      </aside>
    </div></div>
  </div>
</template>

<style src="@/components/charts.css"></style>
<style scoped>
.page { display: flex; flex-direction: column; }
/* 라인 현황: 숫자 줄. 정상은 색 없음, 이상 칸만 적색·네이비 */
.line { display: flex; flex-wrap: wrap; align-items: stretch; gap: 0; padding: 0 16px; border-bottom: 1px solid var(--line); background: var(--panel); }
.kpi { display: flex; flex-direction: column; white-space: nowrap; padding: 4px 18px 4px 0; margin-right: 18px; border-right: 1px solid var(--line-soft); border-left: 0; border-top: 0; border-bottom: 0; }
.kpi .k { font-size: var(--fs-meta); color: var(--muted); }
.kpi .v { font-size: var(--fs-title); line-height: 1.25; }
.kpi .v.wait { font-size: var(--fs-body); font-weight: 600; color: var(--muted); line-height: 1.9; }
.kpi .sub { font-size: var(--fs-meta); color: var(--muted); line-height: 1.2; }
.kpi .v small { font-size: var(--fs-meta); font-weight: 400; margin-left: 2px; }
.kpi.bad .k, .kpi.bad .v { color: var(--bad); }
.kpi[data-state] { padding-left: 10px; border-style: solid; border-width: 0 0 0 4px; }
.upd { margin-left: auto; align-self: center; }
/* 배너: 왼쪽 4px 의미 색 선 + 1px 테두리. 제목 22px */
.banner { margin: 8px 16px 0; padding: 8px 16px; background: var(--panel); border: 1px solid var(--line); border-left-width: 4px; }
.banner.alarm { border-color: var(--bad); }
.banner .what { font-size: var(--fs-banner); font-weight: 600; line-height: 1.35; }
.banner.alarm .what { color: var(--bad); }
.banner .items { display: flex; flex-wrap: wrap; gap: 2px 20px; margin-top: 4px; }
.banner .lab { font-weight: 600; margin-right: 4px; }
.banner .meta { font-size: var(--fs-cell); margin-top: 2px; }
.banner-more { display: flex; align-items: center; gap: 12px; margin: 6px 16px 0; }
.st-cell { white-space: normal !important; }
.st-cell .tag + .tag { margin-left: 4px; }
.grid-pad { padding: 8px 16px; }
.grid { display: grid; grid-template-columns: 396px 10px minmax(0, 1fr) 10px 306px; gap: 0; }
/* 배너 영역: 높이는 분할선으로(넘치면 영역 안 스크롤) */
.banners { margin: 0 16px; }
.banners .banner { margin: 8px 0 0; }
.banners .banner-more { margin: 6px 0 0; }
.banner-split { padding: 2px 16px 0; }
.line .reset { align-self: center; margin-left: 12px; }
.eq-table td { padding: 6px 5px; vertical-align: middle; white-space: nowrap; }
.eq-table th { padding: 4px 5px; white-space: nowrap; }
.eq-row { cursor: pointer; }
.eq-row.sel:not([data-state]) td { background: var(--sel); }
.eq-row.sel td:first-child { border-left: 3px solid var(--accent); }
.eq-row:focus { outline: 1px solid var(--accent); }
.eq-row[data-eq-state='anomaly'] td:first-child { border-left: 3px solid var(--bad); }
.eq-row[data-eq-state='anomaly'] td strong { color: var(--bad); }
.list .foot { margin: 6px 0 0; }
.center { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.stage-head { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; border-bottom: 1px solid var(--line); padding-bottom: 4px; }
.stage-head h2 { margin: 0; padding: 0; border: 0; }
.stage-head .snap-note { margin-left: auto; }
.stage-head .fold { margin-left: auto; padding: 2px 10px; font-size: var(--fs-cell); }
.stage-head .snap-note + .fold { margin-left: 0; }
.slot-diagram:empty { display: none; }
.controls { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
.controls label { display: flex; align-items: center; gap: 6px; }
.controls select { max-width: 250px; }
.controls { gap: 4px 12px; }
.controls .small { white-space: nowrap; }
.chk input { width: 18px; height: 18px; margin: 0; }
.sub { margin: 6px 0 0; font-size: var(--fs-body); font-weight: 600; }
.sub .small { font-weight: 400; margin-left: 6px; }
.strip .hops { display: flex; flex-wrap: wrap; align-items: stretch; row-gap: 4px; margin-top: 4px; }
.arrow { align-self: center; color: var(--muted); padding: 0 2px; }
.err { color: var(--bad); margin: 0; }
.nodata { margin: 0; padding: 2px 8px; border: 1px solid; font-size: var(--fs-cell); font-weight: 600; }
.side { display: flex; flex-direction: column; gap: 4px; }
.side .gap { margin-top: 10px; }
.side dl.kv { grid-template-columns: 96px minmax(9em, 1fr); }
/* 오른쪽 칸을 좁혀도 내용은 읽히는 폭 아래로 줄지 않고 칸 안 가로 스크롤(한 글자씩 꺾이지 않게) */
.side > :not(h2) { min-width: 250px; }
.bad-h { color: var(--bad); border-bottom-color: var(--bad); }
.wafers { display: flex; flex-wrap: wrap; gap: 4px; }
.action { white-space: normal; display: flex; flex-direction: column; align-items: flex-start; text-align: left; margin-top: 6px; padding: 4px 12px; line-height: 1.4; }
.action.rec { border-color: var(--ink); border-left-width: 3px; }
.action.on { background: var(--sel); }
.comm-box { padding: 8px 10px; border: 2px solid; }
.comm-box h3 { margin-top: 8px; }
.comm-box ol { font-size: var(--fs-cell); }
.pf { padding: 4px 0; border-top: 1px solid var(--line-soft); }
.pf .reason { margin: 2px 0 0; }
.va { padding: 4px 0 6px; border-top: 1px solid var(--line-soft); }
.va-h { margin: 2px 0 4px; color: var(--bad); }
.va-w { margin: 6px 0 2px; font-weight: 600; }
.reason { font-weight: 400 !important; font-size: var(--fs-cell) !important; }
.tttm td, .tttm th { padding: 3px 6px; white-space: nowrap; }
/* 열을 좁혔을 때: 표는 줄바꿈 대신 패널 안 가로 스크롤 */
.list, .side, .board { min-width: 0; overflow-x: auto; }
/* 왼쪽 열: 장비 8대 위 · 전체 알람 아래(두 패널이 한 열) */
.col-l { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.board .h-note { font-weight: 400; margin-left: 6px; }
.board .none { margin: 0; }
/* 6칸(장비·구간/센서·분류·시작·경과·심각도)을 기본 열 폭에 넣기 위해 칸 안쪽 여백을 줄인다 */
.board-table td, .board-table th { padding: 3px 4px; white-space: nowrap; vertical-align: middle; }
.board-table .tag { padding: 0 4px; }
.board-row { cursor: pointer; }
.board-row:focus { outline: 1px solid var(--accent); }
.board-row.sel:not([data-state]) td { background: var(--sel); }
.board-row:not([data-state]) td:first-child { border-left: 3px solid var(--bad); }
.counts { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-top: 6px; font-size: var(--fs-cell); }
.counts .lab { color: var(--muted); }
.counts .cnt { padding: 0 6px; border: 1px solid var(--line); cursor: pointer; white-space: nowrap; }
.tttm tr.me td { font-weight: 600; background: var(--sel); }
</style>
