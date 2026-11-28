<!--
  SCR-05 데이터 확인(신규, W1-P3-06 §4·§6) — FMC-F010-AC1~AC4.
  ① SQL 창: 회색 예시(Tab 채우기, ↓·'다른 예시'), [실행] → 결과 표 + 숫자 열 그래프, 실행한 SQL·행 수·시간. 거절이면 사유(DB 호출 0회).
  ② 전처리 설정(4항목) → [적용] PUT /fmc/preprocess/config → 같은 원본으로 다시 계산해 그래프 갱신(5초 이내, 걸린 시간 표시).
  ③ 웨이퍼 trace: 전처리/원본 전환. 원본이면 제외(×)·보정(□) 점과 사유(마우스 올림 + 아래 표).
  ④ 실무에서 쓰는 SQL(GET /fmc/sql/examples, kind=sql): 누르면 SQL 창에 넣는다.
  W1-P3-06 L: 왼쪽 스키마 브라우저(SchemaBrowser, run-id=live) — [SQL 창에 넣기] = SQL 창 내용 바꿈(insert-sql),
    열·jsonb 키 클릭 = 커서 자리에 끼움(insert-column). SQL 창이 비어 있으면 회색 예시(GhostInput)는 그대로 보인다.
    배치(1440 폭): 1줄 = 스키마 브라우저 | SQL 창 + 실무 SQL(세로로), 2줄 = 전처리 | trace.
-->
<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { api, apiMode, type Mode } from '@/api'
import type { PreprocessConfig, SensorInfo, SqlExample, SqlOutcome, SummaryStat, Trace, TrendPoint } from '@/api/types'
import { sensorName } from '@/api/labels'
import { shortWafer } from '@/api/shape'
import { hhmm, resultSeries } from '@/charts/model'
import { useMonitorStore } from '@/stores/monitor'
import GhostInput from '@/components/GhostInput.vue'
import ResultCharts from '@/components/ResultCharts.vue'
import TraceChart from '@/components/TraceChart.vue'
import SchemaBrowser from '@/components/SchemaBrowser.vue'
import Splitter from '@/components/Splitter.vue'
import ResetSizes from '@/components/ResetSizes.vue'
import { useSizes } from '@/composables/useResize'

/* 최소 폭은 사용자 칸(453px)에서 두 칸이 가로 스크롤 없이 들어가는 값으로 잡았다 — 더 좁으면 .pane-scroll 상자가 스크롤한다.
 * ── 칸 크기(W1-P3-06 S): 스키마 | SQL 폭 · SQL 결과 높이 · 실무 SQL 목록 높이 · 전처리 | trace 폭. 스키마 목록 | 본문은 SchemaBrowser 안 ── */
const SIZES = 'fmc-web.data'
const sizes = useSizes(SIZES)
const SCHEMA_W = 800
const SCHEMA_MIN = 180
const SQL_MIN = 230
/** 최대 폭은 창 폭으로 깎지 않는다(좁은 창에서 분할선이 잠기지 않게) — 넓히면 .pane-scroll 상자가 가로 스크롤 */
const SCHEMA_MAX = Math.max(SCHEMA_W * 2, 600)
const schemaW = sizes.size('schema-w', SCHEMA_W, SCHEMA_MIN, SCHEMA_MAX)
const PP_W = 420
const PP_MIN = 180
const TRACE_MIN = 230
const PP_MAX = Math.max(PP_W * 2, 600)
const ppW = sizes.size('pp-w', PP_W, PP_MIN, PP_MAX)
const RESULT_H = 230
const resultH = sizes.size('result-h', RESULT_H, 100, 1600)
const EXAMPLES_H = 300
const examplesH = sizes.size('examples-h', EXAMPLES_H, 120, 1600)

const mon = useMonitorStore()
/** 깊은 복사 — 반응형 Proxy도 되도록 JSON으로 */
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x)) as T

/* ── ① SQL 창 ── */
const examples = ref<SqlExample[]>([])
const sqlExamples = computed(() => examples.value.filter((x) => x.kind === 'sql'))
const sql = ref('')
const running = ref(false)
const outcome = ref<SqlOutcome | null>(null)
const runError = ref('')
const chart = computed(() => (outcome.value?.ok ? resultSeries(outcome.value.result) : null))

async function run() {
  if (!sql.value.trim() || running.value) return
  running.value = true
  runError.value = ''
  try {
    outcome.value = await api.runSql(sql.value)
  } catch (e) {
    outcome.value = null
    runError.value = e instanceof Error ? e.message : String(e)
  } finally {
    running.value = false
  }
}
function load(ex: SqlExample) {
  sql.value = ex.text
  outcome.value = null
}

/* ── 스키마 브라우저 → SQL 창 ── */
const editorBox = ref<HTMLElement | null>(null)
const editorEl = () => editorBox.value?.querySelector('textarea') ?? null
async function focusAt(pos: number) {
  await nextTick()
  const el = editorEl()
  if (!el) return
  el.focus()
  el.setSelectionRange(pos, pos)
}
/** [SQL 창에 넣기] — SQL 창 내용을 통째로 바꾼다(실행한 SQL 그대로, 같은 검사기·fmc_ro) */
function onInsertSql(text: string) {
  sql.value = text
  outcome.value = null
  void focusAt(text.length)
}
/** 열·jsonb 키 클릭 — 커서 자리(선택 영역이면 그 자리)에 끼운다. 앞뒤가 글자면 빈칸 하나씩(', (' 뒤·') ,' 앞은 그대로) */
function onInsertColumn(text: string) {
  const el = editorEl()
  const cur = sql.value
  const start = el ? el.selectionStart : cur.length
  const end = el ? el.selectionEnd : cur.length
  const before = cur.slice(0, start)
  const after = cur.slice(end)
  const pre = before && !/[\s(,]$/.test(before) ? ' ' : ''
  const post = after && !/^[\s),]/.test(after) ? ' ' : ''
  const piece = `${pre}${text}${post}`
  sql.value = before + piece + after
  void focusAt(before.length + piece.length)
}
/** 칸 표시: 숫자는 소수 3자리, ISO 시각은 KST 'MM-DD HH:MM:SS'(값은 그대로, 표시만) */
const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})$/
function cell(v: unknown): string {
  if (v === null || v === undefined) return 'NULL'
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : v.toFixed(3)
  if (typeof v === 'string' && ISO.test(v)) {
    const d = new Date(v)
    return `${d.toLocaleDateString('en-CA', { timeZone: 'Asia/Seoul' }).slice(5)} ${hhmm(v, true)}`
  }
  return String(v)
}

/* ── ② 전처리 설정 ── */
const cfg = ref<PreprocessConfig | null>(null)
const applied = ref<PreprocessConfig | null>(null)
const ppMsg = ref('')
const ppError = ref('')
const STEP_NAMES: Record<string, string> = { S1: '안정화', S2: '증착', S3: '퍼지', STABILIZE: '안정화', DEP: '증착', PURGE: '퍼지', PUMP: '배기' }
/** Step 선택지 = 서버가 준 설정·trace 의 Step 이름(실제 fmc-live STABILIZE·DEP·PURGE·PUMP, 목업 S1~S3) — 화면에 고정하지 않는다 */
const stepOptions = computed(() => {
  const out: string[] = []
  for (const st of [...(applied.value?.steps ?? []), ...(trace.value?.steps.map((x) => x.step_id) ?? [])]) if (!out.includes(st)) out.push(st)
  return out.length ? out : ['S1', 'S2', 'S3']
})
const STATS: { id: SummaryStat; label: string }[] = [
  { id: 'mean', label: '평균' },
  { id: 'max', label: '최대' },
  { id: 'min', label: '최소' },
  { id: 'slope', label: '기울기' },
]
const dirty = computed(() => JSON.stringify(cfg.value) !== JSON.stringify(applied.value))
function toggle<T>(arr: T[], v: T) {
  const i = arr.indexOf(v)
  if (i >= 0) arr.splice(i, 1)
  else arr.push(v)
}
async function apply() {
  if (!cfg.value) return
  ppError.value = ''
  const t0 = performance.now()
  try {
    applied.value = await api.putPreprocess(cfg.value)
    cfg.value = clone(applied.value)
    await loadTrace()
    ppMsg.value = `적용 ${hhmm(new Date().toISOString(), true)} · 다시 계산·그래프 갱신 ${Math.round(performance.now() - t0)} ms(기준 5초 이내, FMC-F010-AC3)`
  } catch (e) {
    ppError.value = e instanceof Error ? e.message : String(e)
  }
}
function resetCfg() {
  cfg.value = { steps: [...stepOptions.value], settle_s: 3, outlier: { method: 'sigma', k: 4 }, missing: 'interpolate', resample_hz: 1, summary: ['mean'] }
}

/* ── ③ 웨이퍼 trace(전처리/원본) ── */
const eq = ref('EQP-05')
const sensors = ref<SensorInfo[]>([])
const svid = ref(1010)
const wafers = ref<TrendPoint[]>([])
const wafer = ref('')
const mode = ref<Mode>('pre')
const trace = ref<Trace | null>(null)
const traceError = ref('')
const excludedRows = computed(() => (trace.value?.points ?? []).filter((p) => p.status !== 'kept'))
const reasonCounts = computed(() => {
  const m = new Map<string, number>()
  for (const p of excludedRows.value) m.set(`${p.status === 'filled' ? '보정' : '제외'} · ${p.reason ?? '—'}`, (m.get(`${p.status === 'filled' ? '보정' : '제외'} · ${p.reason ?? '—'}`) ?? 0) + 1)
  return [...m]
})

async function loadWafers() {
  const tr = await api.trend(eq.value, svid.value, 20, 'pre')
  // 요약값이 나온(끝난) 웨이퍼만 — 진행 중 웨이퍼는 trace 가 덜 찼다
  wafers.value = tr.points.filter((p) => p.value !== null).reverse()
  if (!wafers.value.some((w) => w.wafer_id === wafer.value)) wafer.value = wafers.value[0]?.wafer_id ?? ''
}
async function loadTrace() {
  try {
    if (!wafer.value) await loadWafers()
    trace.value = wafer.value ? await api.trace(eq.value, wafer.value, svid.value, mode.value) : null
    traceError.value = ''
  } catch (e) {
    traceError.value = e instanceof Error ? e.message : String(e)
  }
}
watch([eq, svid], async () => {
  wafer.value = ''
  await loadWafers().catch(() => undefined)
  await loadTrace()
})
watch([wafer, mode], () => void loadTrace())

onMounted(async () => {
  const [ex, pc, ss] = await Promise.allSettled([api.sqlExamples(), api.getPreprocess(), api.sensors(eq.value)])
  if (ex.status === 'fulfilled') examples.value = ex.value
  if (pc.status === 'fulfilled') {
    applied.value = pc.value
    cfg.value = clone(pc.value)
  } else ppError.value = String(pc.reason)
  if (ss.status === 'fulfilled') sensors.value = ss.value
  await loadTrace()
})
const eqIds = computed(() => (mon.equipment.length ? mon.equipment.map((e) => e.equipment_id) : Array.from({ length: 8 }, (_, i) => `EQP-0${i + 1}`)))
</script>

<template>
  <div class="page">
    <div class="howto-row">
      <p class="howto" data-testid="data-howto">왼쪽에서 표·열을 고르면 SQL 창에 들어감 · 빈칸이면 회색 예시를 Tab으로 채움</p>
      <ResetSizes :prefix="SIZES" />
    </div>
    <div class="pane-scroll"><div class="row1" :style="{ gridTemplateColumns: `${schemaW}px 10px minmax(${SQL_MIN}px, 1fr)`, minWidth: `${schemaW + 10 + SQL_MIN}px` }">
      <!-- 스키마 브라우저(SchemaBrowser, W1-P3-06 G): [SQL 창에 넣기] → 내용 바꿈, 열 클릭 → 커서 자리에 끼움 -->
      <aside class="slot-schema" data-testid="slot-schema-browser"><SchemaBrowser run-id="live" @insert-sql="onInsertSql" @insert-column="onInsertColumn" /></aside>
      <Splitter v-model="schemaW" axis="x" :sign="1" :min="SCHEMA_MIN" :max="SCHEMA_MAX" :def="SCHEMA_W" label="스키마 | SQL 폭" testid="data-split-schema" />
      <div class="sqlcol">
      <!-- ① SQL 창 -->
      <section class="panel sqlp" data-testid="sql-panel">
        <h2>SQL 창 <span class="muted small h-note">읽기 전용 fmc_ro · SELECT 1문장 · 스키마 bronze·silver·gold·ops · LIMIT ≤ 1,000 · 5초</span></h2>
        <div ref="editorBox" class="editor-box"><GhostInput
          v-model="sql"
          :examples="sqlExamples.map((x) => ({ id: x.id, title: x.title, text: x.text, kind: x.kind }))"
          multiline
          :rows="7"
          testid="sql-editor"
          label="SQL 입력"
          @submit="run"
        /></div>
        <div class="bar">
          <button class="primary" data-testid="sql-run" :disabled="running || !sql.trim()" @click="run">실행</button>
          <button data-testid="sql-clear" :disabled="!sql" @click="sql = ''; outcome = null">지우기</button>
          <span class="muted small">Ctrl/⌘+Enter 실행</span>
          <span v-if="outcome?.ok" class="stat" data-testid="sql-status">
            {{ outcome.result.row_count.toLocaleString() }}행{{ outcome.result.truncated ? '(상한에서 잘림)' : '' }} · {{ outcome.result.elapsed_ms }} ms
          </span>
        </div>

        <div v-if="outcome && !outcome.ok" class="reject" data-testid="sql-rejected">
          <strong>{{ outcome.error.code === 'SQL_REJECTED' ? '거절 — SQL 검사기' : `실행 오류 — ${outcome.error.code}` }}</strong>
          <span data-testid="sql-reject-reason">사유: {{ outcome.error.reason }}</span>
          <span class="small muted">{{ outcome.error.code === 'SQL_REJECTED' ? 'DB 호출 0회. 조치: SELECT 1문장으로 고쳐 다시 실행' : '조치: 표·열 이름 확인' }}</span>
        </div>
        <p v-if="runError" class="err" data-testid="sql-error">요청 실패: {{ runError }}</p>

        <template v-if="outcome?.ok">
          <details class="exec" data-testid="sql-executed">
            <summary>실행한 SQL</summary>
            <pre>{{ outcome.result.executed_sql }}</pre>
          </details>
          <p v-if="outcome.result.x_note" class="small muted note" data-testid="sql-note">{{ outcome.result.x_note }}</p>
          <div class="result" data-testid="sql-result-box" :style="{ maxHeight: `${resultH}px` }">
            <table class="grid-table" data-testid="sql-result-table">
              <caption class="small muted cap">시각 열은 KST 표시(원래 값은 마우스 올림)</caption>
              <thead><tr><th v-for="c in outcome.result.columns" :key="c">{{ c }}</th></tr></thead>
              <tbody>
                <tr v-for="(r, i) in outcome.result.rows" :key="i">
                  <td v-for="(v, j) in r" :key="j" :class="{ num: typeof v === 'number' }" :title="String(v)">{{ cell(v) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <Splitter v-model="resultH" axis="y" :min="100" :max="1600" :def="RESULT_H" label="SQL 결과 높이" testid="data-split-result" :text="`결과 높이 ${resultH} · 끌기`" />
          <ResultCharts v-if="chart" :rs="chart" />
          <p v-else class="small muted" data-testid="sql-no-chart">숫자 열 없음 → 그래프 없음</p>
        </template>
      </section>

      <!-- ④ 실무에서 쓰는 SQL -->
      <aside class="panel exs">
        <h2>실무에서 쓰는 SQL <span class="muted small h-note">누르면 SQL 창에 넣음</span></h2>
        <ul class="ex-list" data-testid="sql-examples" :style="{ maxHeight: `${examplesH}px` }">
          <li v-for="x in sqlExamples" :key="x.id">
            <button class="ex" data-testid="sql-example" :data-example-id="x.id" @click="load(x)">
              <strong>{{ x.title }}</strong>
              <span class="small">{{ x.purpose }}</span>
              <span class="small muted">실무: {{ x.practice_note }}</span>
            </button>
          </li>
        </ul>
        <Splitter v-model="examplesH" axis="y" :min="120" :max="1600" :def="EXAMPLES_H" label="실무 SQL 목록 높이" testid="data-split-examples" />
        <p v-if="!sqlExamples.length" class="small muted">예시 없음({{ apiMode === 'real' ? 'GET /api/fmc/sql/examples 실패 또는 빈 목록' : '목업' }})</p>
      </aside>
      </div>
    </div></div>

    <div class="pane-scroll"><div class="row2" :style="{ gridTemplateColumns: `${ppW}px 10px minmax(${TRACE_MIN}px, 1fr)`, minWidth: `${ppW + 10 + TRACE_MIN}px` }">
      <!-- ② 전처리 설정 -->
      <section v-if="cfg" class="panel pp" data-testid="preprocess-panel">
        <h2>전처리 설정 <span class="muted small h-note">{{ dirty ? '바꾼 값 있음 — [적용] 전' : '적용된 값' }}</span></h2>
        <fieldset data-testid="pp-steps">
          <legend>① Step·안정화 구간</legend>
          <label v-for="st in stepOptions" :key="st" class="chk"><input type="checkbox" :checked="cfg.steps.includes(st)" :data-testid="`pp-step-${st}`" @change="toggle(cfg.steps, st)" /> {{ st }} {{ STEP_NAMES[st] }}</label>
          <label>Step 시작 뒤 <input v-model.number="cfg.settle_s" type="number" min="0" max="10" step="1" class="n" data-testid="pp-settle" />초 제외</label>
        </fieldset>
        <fieldset data-testid="pp-outlier">
          <legend>② 이상치·결측</legend>
          <label>이상치
            <select v-model="cfg.outlier.method" data-testid="pp-outlier-method">
              <option value="sigma">±kσ 밖 제외</option>
              <option value="iqr">IQR×k 밖 제외</option>
              <option value="none">안 함</option>
            </select>
          </label>
          <label>k <input v-model.number="cfg.outlier.k" type="number" min="1" max="10" step="0.5" class="n" data-testid="pp-k" :disabled="cfg.outlier.method === 'none'" /></label>
          <label>결측
            <select v-model="cfg.missing" data-testid="pp-missing">
              <option value="interpolate">보간(앞뒤 선형)</option>
              <option value="drop">제외</option>
            </select>
          </label>
        </fieldset>
        <fieldset>
          <legend>③ 샘플링 맞춤</legend>
          <label>한 주기로 리샘플
            <select v-model.number="cfg.resample_hz" data-testid="pp-resample">
              <option :value="0.5">0.5 Hz</option>
              <option :value="1">1 Hz</option>
              <option :value="2">2 Hz</option>
            </select>
          </label>
          <span class="small muted">센서 주기 {{ sensors.find((x) => x.svid === svid)?.sampling_hz ?? '—' }} Hz</span>
        </fieldset>
        <fieldset data-testid="pp-summary">
          <legend>④ 웨이퍼 요약값 <span class="small muted">첫 항목 → 추세·판정 입력</span></legend>
          <label v-for="st in STATS" :key="st.id" class="chk"><input type="checkbox" :checked="cfg.summary.includes(st.id)" @change="toggle(cfg.summary, st.id)" /> {{ st.label }}</label>
        </fieldset>
        <div class="bar">
          <button class="primary" data-testid="pp-apply" :disabled="!dirty || !cfg.steps.length || !cfg.summary.length" @click="apply">적용</button>
          <button data-testid="pp-reset" @click="resetCfg">기본값</button>
        </div>
        <p v-if="ppMsg" class="small" data-testid="pp-msg">{{ ppMsg }}</p>
        <p v-if="ppError" class="err small" data-testid="pp-error">적용 실패: {{ ppError }}</p>
      </section>

      <Splitter v-model="ppW" axis="x" :sign="1" :min="PP_MIN" :max="PP_MAX" :def="PP_W" label="전처리 | trace 폭" testid="data-split-pp" />
      <!-- ③ 웨이퍼 trace -->
      <section class="panel tp" data-testid="trace-panel">
        <h2>웨이퍼 trace <span class="muted small h-note">전처리 뒤 값 / 원본(제외·보정 점과 사유)</span></h2>
        <div class="bar">
          <label>장비
            <select v-model="eq" data-testid="trace-equipment"><option v-for="id in eqIds" :key="id" :value="id">{{ id }}</option></select>
          </label>
          <label>센서
            <select v-model.number="svid" data-testid="trace-sensor"><option v-for="x in sensors" :key="x.svid" :value="x.svid">{{ sensorName(x.sensor_name) }}</option></select>
          </label>
          <label>웨이퍼
            <select v-model="wafer" data-testid="trace-wafer"><option v-for="w in wafers" :key="w.wafer_id" :value="w.wafer_id" :title="w.wafer_id">{{ shortWafer(w.wafer_id, w.lot_id) }} {{ hhmm(w.ts, true) }}</option></select>
          </label>
          <span class="seg" role="group" aria-label="전처리/원본">
            <button :class="{ on: mode === 'pre' }" data-testid="trace-mode-pre" :aria-pressed="mode === 'pre'" @click="mode = 'pre'">전처리</button>
            <button :class="{ on: mode === 'raw' }" data-testid="trace-mode-raw" :aria-pressed="mode === 'raw'" @click="mode = 'raw'">원본</button>
          </span>
        </div>
        <TraceChart v-if="trace" :trace="trace" :height="230" :title="`${eq} ${wafer}`" :markers="mode === 'raw'" />
        <p v-if="traceError" class="err small">trace 조회 실패: {{ traceError }}</p>
        <div class="legend-row">
          <span>— 남긴 값</span>
          <span><span class="sw excl" />제외</span>
          <span><span class="sw fill" />보정(보간)</span>
          <span>바탕 띠 = Step 구간</span>
          <span data-testid="trace-counts">남김 {{ trace?.points.filter((p) => p.status === 'kept').length ?? 0 }} · 제외 {{ trace?.points.filter((p) => p.status === 'excluded').length ?? 0 }} · 보정 {{ trace?.points.filter((p) => p.status === 'filled').length ?? 0 }}점</span>
        </div>
        <table v-if="mode === 'raw' && reasonCounts.length" class="grid-table reasons" data-testid="trace-reasons">
          <thead><tr><th>제외·보정 사유</th><th class="num">점</th></tr></thead>
          <tbody><tr v-for="[r, n] in reasonCounts" :key="r"><td>{{ r }}</td><td class="num">{{ n }}</td></tr></tbody>
        </table>
        <p v-else-if="mode === 'pre'" class="small muted">전처리 뒤: 리샘플된 점만. 사유는 [원본]에서</p>
      </section>
    </div></div>
  </div>
</template>

<style src="@/components/charts.css"></style>
<style scoped>
.page { display: flex; flex-direction: column; gap: 8px; padding: 8px 16px; }
.howto { margin: 0; font-size: var(--fs-body); }
/* 1줄: 스키마 브라우저(왼쪽) | SQL 창 + 실무 SQL(오른쪽 세로). 1440 폭에서 가로 스크롤 없게 둘 다 minmax(0, …) */
.row1 { display: grid; grid-template-columns: 800px 10px minmax(0, 1fr); gap: 0; align-items: start; }
.howto-row { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; justify-content: space-between; }
.slot-schema { min-width: 0; }
.slot-schema:empty { display: none; }
.sqlcol { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.editor-box { display: flex; min-width: 0; }
.row2 { display: grid; grid-template-columns: 420px 10px minmax(0, 1fr); gap: 0; align-items: start; }
.slot-schema, .pp { min-width: 0; overflow-x: auto; }
.h-note { font-weight: 400; margin-left: 6px; }
.sqlp { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.bar { display: flex; align-items: center; gap: 6px 10px; flex-wrap: wrap; }
.bar label { display: flex; align-items: center; gap: 6px; }
.stat { margin-left: auto; font-weight: 600; }
.reject { display: flex; flex-direction: column; padding: 6px 10px; border-left: 3px solid var(--bad); background: var(--bg); }
.reject strong { color: var(--bad); }
.err { color: var(--bad); margin: 0; }
.exec summary { cursor: pointer; font-size: var(--fs-cell); font-weight: 600; }
.exec pre { margin: 2px 0 0; padding: 4px 10px; background: var(--bg); border-left: 2px solid var(--line); white-space: pre-wrap; line-height: 1.3; }
.note { margin: 0; }
.result { overflow: auto; border: 1px solid var(--line-soft); }
.result th { position: sticky; top: 0; background: var(--panel); }
.result td { white-space: nowrap; }
.cap { text-align: left; caption-side: bottom; padding: 2px 8px; }
.exs { display: flex; flex-direction: column; min-width: 0; }
.ex-list { list-style: none; margin: 0; padding: 0; overflow-y: auto; }
.ex { white-space: normal; display: flex; flex-direction: column; align-items: flex-start; width: 100%; text-align: left; padding: 5px 8px; background: transparent; border: 0; border-bottom: 1px solid var(--line-soft); border-radius: 0; line-height: 1.4; }
.ex:hover { background: var(--sel); }
.pp fieldset { border: 0; border-top: 1px solid var(--line-soft); margin: 0; padding: 6px 0; display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; }
.pp legend { font-weight: 600; padding: 0 0 2px; }
.pp label { display: flex; align-items: center; gap: 6px; }
.chk input { width: 18px; height: 18px; margin: 0; }
.n { width: 64px; }
.tp { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.seg { display: flex; margin-left: auto; }
.seg button { border-radius: 0; margin-left: -1px; }
.seg button:first-child { border-radius: 2px 0 0 2px; margin-left: 0; }
.seg button:last-child { border-radius: 0 2px 2px 0; }
.reasons td, .reasons th { padding: 3px 8px; }
.stat { white-space: nowrap; }
</style>
