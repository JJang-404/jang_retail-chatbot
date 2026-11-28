<!--
  스키마 브라우저(SCR-05 데이터 확인, W1-P3-06 G) — SQL을 치기 전에 표·열·값을 pandas처럼 본다.
  왼쪽: 표 → 열(타입·설명), jsonb record 키는 record 아래에. 오른쪽: [head] [info] [describe] [value_counts] 결과 표 +
  실행한 SQL(복사·SQL 창에 넣기) + 같은 pandas 코드 + MSSQL·Oracle 차이.
  부모(SQL 창)에 붙이는 방법:
    <SchemaBrowser run-id="live" @insert-sql="(t) => (sql = t)" @insert-column="(c) => insertAtCursor(c)" />
    insert-sql(text)   : 실행한 SQL 전체(SQL 창에 그대로 실행 가능 — 같은 검사기·fmc_ro)
    insert-column(text): 일반 열 = 이름(value), jsonb 키 = SQL 식(record ->> 'sensor_name')
  데이터: src/api/schemaApi.ts(VITE_MOCK이면 목업, 아니면 GET /api/fmc/schema/**). 디자인: 화면설계서 §7(회색·16px·tabular-nums, 색은 비정상에만).
-->
<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  createSchemaApi, DEFAULT_RUN_ID,
  type Cell, type PandasView, type SchemaApi, type SchemaCatalog, type SchemaTable,
} from '@/api/schemaApi'
import Splitter from '@/components/Splitter.vue'
import { useSizes } from '@/composables/useResize'

type Tab = 'head' | 'info' | 'describe' | 'value_counts'

/* 표 목록 | 본문 폭(W1-P3-06 S) — 분할선으로 조절, 'fmc-web.data.schema.*'에 기억(데이터 확인 화면 [기본 크기로]가 같이 되돌림).
 * 본문 칸이 최소 폭보다 좁아지면 이 상자 안 가로 스크롤 */
const sizes = useSizes('fmc-web.data.schema')
const TREE_W = 300
const TREE_MIN = 180
const MAIN_MIN = 220
/** 최대 폭은 칸 폭으로 깎지 않는다(좁은 칸에서 분할선이 잠기지 않게) — 넓히면 .sb 상자가 가로 스크롤 */
const TREE_MAX = Math.max(TREE_W * 2, 600)
const treeW = sizes.size('tree-w', TREE_W, TREE_MIN, TREE_MAX)
const props = withDefaults(defineProps<{ runId?: string; api?: SchemaApi; initialTable?: string }>(), {
  runId: DEFAULT_RUN_ID, api: undefined, initialTable: 'bronze.trace',
})
const emit = defineEmits<{ 'insert-sql': [text: string]; 'insert-column': [text: string] }>()

const api = props.api ?? createSchemaApi()
const catalog = ref<SchemaCatalog | null>(null)
const loadErr = ref('')
const selected = ref<string>('')
const open = ref<Record<string, boolean>>({})
const tab = ref<Tab>('head')
const headN = ref(10)
const descCol = ref<string>('')     // '' = 숫자 열 전부(df.describe())
const vcCol = ref<string>('')
const vcTop = ref(20)
const view = ref<PandasView | null>(null)
const busy = ref(false)
const viewErr = ref('')
const copied = ref('')

const table = computed<SchemaTable | undefined>(() => catalog.value?.tables.find((t) => t.name === selected.value))
/** 열 고르기 목록: 일반 열(jsonb 제외) + jsonb 스칼라 키 */
const columnChoices = computed(() => {
  const t = table.value
  if (!t) return []
  const cols = t.columns.filter((c) => c.kind !== 'json').map((c) => ({ path: c.name, kind: c.kind }))
  const keys = Object.values(t.jsonb_keys).flat().filter((k) => k.kind !== 'json' && !t.columns.some((c) => c.name === k.key))
    .map((k) => ({ path: k.path, kind: k.kind as string }))
  return [...cols, ...keys]
})

const fmtInt = new Intl.NumberFormat('ko-KR')
function fmt(v: Cell): string {
  if (v === null || v === undefined) return 'NULL'
  // 결과 표 숫자는 천 단위 쉼표 없이(svid 1001 같은 ID가 섞임 — pandas 출력과 같게). 쉼표는 왼쪽 행 수에만
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : String(Math.round(v * 1e4) / 1e4)
  if (typeof v === 'boolean') return v ? 'true' : 'false'
  return String(v)
}
const isNum = (v: Cell) => typeof v === 'number'
function rowsLabel(t: SchemaTable) {
  if (t.run_rows !== null && t.run_rows !== undefined) return fmtInt.format(t.run_rows)
  return t.approx_rows !== null && t.approx_rows !== undefined ? `약 ${fmtInt.format(t.approx_rows)}` : '-'
}

async function loadCatalog() {
  loadErr.value = ''
  try {
    catalog.value = await api.schema(props.runId)
    const first = catalog.value.tables.find((t) => t.name === props.initialTable) ?? catalog.value.tables[0]
    if (first) selectTable(first.name)
  } catch (e) {
    loadErr.value = e instanceof Error ? e.message : String(e)
  }
}

function selectTable(name: string) {
  if (selected.value !== name) {
    selected.value = name
    descCol.value = ''
    const t = catalog.value?.tables.find((x) => x.name === name)
    const firstText = columnChoices.value.find((c) => c.kind === 'text' && c.path.includes('.'))
      ?? columnChoices.value.find((c) => c.kind === 'text' && c.path !== 'run_id' && !(t?.primary_key ?? []).includes(c.path))
    vcCol.value = firstText?.path ?? columnChoices.value[0]?.path ?? ''
  }
  open.value[name] = true
  void run()
}

/** 열의 분포 보기: 숫자 → describe, 그 밖 → value_counts */
function showColumn(path: string, kind: string) {
  if (kind === 'numeric' || kind === 'datetime') {
    descCol.value = path
    tab.value = 'describe'
  } else {
    vcCol.value = path
    tab.value = 'value_counts'
  }
  void run()
}

let seq = 0
async function run() {
  const t = table.value
  if (!t) return
  const my = ++seq
  busy.value = true
  viewErr.value = ''
  try {
    let v: PandasView
    if (tab.value === 'head') v = await api.head(t.name, headN.value, props.runId)
    else if (tab.value === 'info') v = await api.info(t.name, props.runId)
    else if (tab.value === 'describe') v = await api.describe(t.name, descCol.value || null, props.runId)
    else v = await api.valueCounts(t.name, vcCol.value, vcTop.value, props.runId)
    if (my === seq) view.value = v
  } catch (e) {
    if (my === seq) {
      view.value = null
      viewErr.value = e instanceof Error ? e.message : String(e)
    }
  } finally {
    if (my === seq) busy.value = false
  }
}

function setTab(t: Tab) {
  tab.value = t
  void run()
}

async function copy(what: 'sql' | 'pandas', text: string) {
  try {
    await navigator.clipboard?.writeText(text)
    copied.value = what
  } catch {
    copied.value = ''
  }
  setTimeout(() => (copied.value = ''), 1500)
}

watch(() => props.runId, () => void loadCatalog())
onMounted(loadCatalog)
defineExpose({ selectTable, setTab, run })
</script>

<template>
  <section class="sb" data-testid="schema-browser" :style="{ gridTemplateColumns: `${treeW}px 10px minmax(${MAIN_MIN}px, 1fr)`, minWidth: `${treeW + 10 + MAIN_MIN}px` }">
    <aside class="tree" data-testid="sb-tree" aria-label="표·열 목록">
      <div class="tree-head">
        <h3>표 · 열</h3>
        <span class="small muted">run_id = <code>{{ runId }}</code> · fmc_ro 읽기 전용</span>
      </div>
      <p v-if="loadErr" class="err" data-testid="sb-load-error">목록을 못 읽음: {{ loadErr }}</p>
      <p v-else-if="!catalog" class="small muted">목록 읽는 중</p>
      <ul v-else class="tables">
        <li v-for="t in catalog.tables" :key="t.name" :data-testid="`sb-table-${t.name}`">
          <div class="trow" :class="{ sel: t.name === selected }">
            <button class="caret" :aria-expanded="!!open[t.name]" :title="open[t.name] ? '열 접기' : '열 펼치기'"
                    @click="open[t.name] = !open[t.name]">{{ open[t.name] ? '−' : '+' }}</button>
            <button class="tname" :data-testid="`sb-open-${t.name}`" :title="t.description" @click="selectTable(t.name)">
              <code>{{ t.name }}</code>
            </button>
            <span class="rows num" :title="`run_id 필터 행 수(전체 추정 ${t.approx_rows ?? '-'})`">{{ rowsLabel(t) }}</span>
          </div>
          <ul v-if="open[t.name]" class="cols">
            <template v-for="c in t.columns" :key="c.name">
              <li class="crow" :title="c.description || ''">
                <button class="cname" :data-testid="`sb-col-${t.name}-${c.name}`" title="SQL 창에 열 이름 넣기"
                        @click="emit('insert-column', c.name)"><code>{{ c.name }}</code></button>
                <span class="ctype">{{ c.type }}{{ c.nullable ? '' : ' · NOT NULL' }}</span>
                <button v-if="c.kind !== 'json'" class="link small" :data-testid="`sb-dist-${t.name}-${c.name}`"
                        @click="selectTable(t.name); showColumn(c.name, c.kind)">분포</button>
                <div v-if="c.description" class="cdesc small muted">{{ c.description }}</div>
              </li>
              <li v-if="c.kind === 'json' && t.jsonb_keys[c.name]?.length" class="keys">
                <ul>
                  <li v-for="k in t.jsonb_keys[c.name]" :key="k.key" class="crow key" :title="k.description || ''">
                    <button class="cname" :data-testid="`sb-key-${t.name}-${k.path}`" :title="`SQL 창에 ${k.sql} 넣기`"
                            @click="emit('insert-column', k.sql)"><code>{{ k.key }}</code></button>
                    <span class="ctype">jsonb {{ k.type }}</span>
                    <button v-if="k.kind !== 'json'" class="link small" @click="selectTable(t.name); showColumn(k.path, k.kind)">분포</button>
                    <div v-if="k.example !== undefined && k.example !== null" class="cdesc small muted">예) <code>{{ k.example }}</code></div>
                  </li>
                </ul>
              </li>
            </template>
          </ul>
        </li>
      </ul>
      <p v-if="catalog?.empty_schemas.length" class="small muted" data-testid="sb-empty-schemas">
        {{ catalog.empty_schemas.join(' · ') }}: 표 없음(스키마만 있음)
      </p>
    </aside>

    <Splitter v-model="treeW" axis="x" :sign="1" :min="TREE_MIN" :max="TREE_MAX" :def="TREE_W" label="표 목록 | 본문 폭" testid="sb-split" />
    <div class="main" data-testid="sb-main">
      <template v-if="table">
        <div class="thead">
          <h3><code>{{ table.name }}</code></h3>
          <span class="num small">행 {{ rowsLabel(table) }}</span>
        </div>
        <p v-if="table.description" class="small desc">{{ table.description }}</p>
        <div class="tabs" role="tablist">
          <button v-for="t in (['head', 'info', 'describe', 'value_counts'] as Tab[])" :key="t" role="tab"
                  :class="{ on: tab === t }" :aria-selected="tab === t" :data-testid="`sb-tab-${t}`" @click="setTab(t)">{{ t }}</button>
          <span class="opts">
            <label v-if="tab === 'head'">행
              <select v-model.number="headN" data-testid="sb-head-n" @change="run()">
                <option v-for="n in [5, 10, 20, 50]" :key="n" :value="n">{{ n }}</option>
              </select>
            </label>
            <label v-if="tab === 'describe'">열
              <select v-model="descCol" data-testid="sb-desc-col" @change="run()">
                <option value="">숫자 열 전부</option>
                <option v-for="c in columnChoices" :key="c.path" :value="c.path">{{ c.path }}</option>
              </select>
            </label>
            <template v-if="tab === 'value_counts'">
              <label>열
                <select v-model="vcCol" data-testid="sb-vc-col" @change="run()">
                  <option v-for="c in columnChoices.filter((x) => x.kind !== 'json')" :key="c.path" :value="c.path">{{ c.path }}</option>
                </select>
              </label>
              <label>상위
                <select v-model.number="vcTop" @change="run()">
                  <option v-for="n in [10, 20, 50]" :key="n" :value="n">{{ n }}</option>
                </select>
              </label>
            </template>
          </span>
        </div>

        <p v-if="viewErr" class="err" data-testid="sb-error">{{ viewErr }}</p>
        <template v-if="view">
          <div class="meta small muted" data-testid="sb-meta">
            {{ view.row_count }}행 · {{ view.elapsed_ms }} ms · fmc_ro · 5초·1,000행 상한{{ view.truncated ? ' · 1,000행에서 잘림' : '' }}{{ busy ? ' · 다시 읽는 중' : '' }}
          </div>
          <div class="grid-wrap" data-testid="sb-grid">
            <table class="grid-table">
              <thead>
                <tr><th v-for="(c, i) in view.result.columns" :key="i" :class="{ num: view.result.rows.some((r) => isNum(r[i] ?? null)) }">{{ c }}</th></tr>
              </thead>
              <tbody>
                <tr v-for="(r, ri) in view.result.rows" :key="ri">
                  <td v-for="(v, ci) in r" :key="ci" :class="{ num: isNum(v), nul: v === null }">{{ fmt(v) }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="code">
            <div class="code-head">
              <strong>실행한 SQL</strong>
              <button class="small" data-testid="sb-copy-sql" @click="copy('sql', view.executed_sql)">{{ copied === 'sql' ? '복사됨' : '복사' }}</button>
              <button class="small primary" data-testid="sb-insert-sql" @click="emit('insert-sql', view.executed_sql)">SQL 창에 넣기</button>
            </div>
            <pre data-testid="sb-sql">{{ view.executed_sql }}</pre>
          </div>
          <div class="code">
            <div class="code-head">
              <strong>pandas로 하면</strong>
              <button class="small" data-testid="sb-copy-pandas" @click="copy('pandas', view.pandas)">{{ copied === 'pandas' ? '복사됨' : '복사' }}</button>
            </div>
            <pre data-testid="sb-pandas">{{ view.pandas }}</pre>
          </div>
          <p v-if="view.mssql_oracle_note" class="small note" data-testid="sb-note"><strong>MSSQL·Oracle:</strong> {{ view.mssql_oracle_note }}</p>
        </template>
        <p v-else-if="busy" class="small muted">읽는 중</p>
      </template>
      <p v-else-if="catalog" class="small muted">왼쪽에서 표를 고른다</p>
    </div>
  </section>
</template>

<style scoped>
.sb { display: grid; grid-template-columns: 300px 10px minmax(0, 1fr); gap: 0; align-items: start; overflow-x: auto; }
.tree, .main { background: var(--panel); padding: 10px 12px; min-width: 0; }
.tree { max-height: 80vh; overflow: auto; }
.tree-head { display: flex; flex-direction: column; gap: 2px; border-bottom: 1px solid var(--line); padding-bottom: 6px; margin-bottom: 6px; }
.tree-head h3, .thead h3 { margin: 0; }
ul.tables, ul.cols, .keys ul { list-style: none; margin: 0; padding: 0; }
.trow { display: grid; grid-template-columns: 24px 1fr auto; align-items: center; gap: 4px; padding: 3px 0; border-bottom: 1px solid var(--line-soft); }
.trow.sel { background: var(--sel); }
.trow .rows { font-size: var(--fs-cell); padding-right: 4px; }
button.caret, button.tname, button.cname, button.link { border: 0; background: transparent; padding: 0 2px; text-align: left; }
button.caret { font-weight: 600; width: 24px; text-align: center; }
button.tname code { font-size: var(--fs-body); font-weight: 600; }
button.link { text-decoration: underline; color: var(--muted); }
ul.cols { padding-left: 28px; }
.crow { display: grid; grid-template-columns: auto 1fr auto; gap: 2px 8px; align-items: baseline; padding: 2px 0; font-size: var(--fs-cell); }
.crow .ctype { color: var(--muted); font-size: var(--fs-meta); white-space: nowrap; }
.crow .cdesc { grid-column: 1 / -1; line-height: 1.35; }
.keys ul { padding-left: 16px; border-left: 1px solid var(--line); margin: 0 0 4px 6px; }
.thead { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 12px; }
.thead .num { white-space: nowrap; }
.thead code { font-size: var(--fs-h2); font-weight: 600; }
.desc { margin: 2px 0 8px; }
.tabs { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; border-bottom: 1px solid var(--line); padding-bottom: 6px; }
.tabs button[role=tab] { font-family: Menlo, Consolas, monospace; font-size: var(--fs-cell); }
.tabs button[role=tab].on { background: var(--accent); border-color: var(--accent); color: var(--on-solid); }
.opts { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-left: auto; font-size: var(--fs-cell); }
.opts select { margin-left: 4px; }
.meta { margin: 6px 0 4px; }
.grid-wrap { overflow: auto; max-height: 46vh; border: 1px solid var(--line); background: var(--bg); }
.grid-wrap table.grid-table { width: max-content; min-width: 100%; }
.grid-wrap th { position: sticky; top: 0; background: var(--panel); white-space: nowrap; font-family: Menlo, Consolas, monospace; }
.grid-wrap td { white-space: nowrap; max-width: 360px; overflow: hidden; text-overflow: ellipsis; }
.grid-wrap td.nul { color: var(--muted); }
.code { margin-top: 8px; }
.code-head { display: flex; gap: 6px; align-items: center; font-size: var(--fs-cell); }
.code-head strong { margin-right: auto; white-space: nowrap; }
.code-head button { padding: 2px 10px; }
.code pre { margin: 2px 0 0; padding: 6px 10px; background: var(--bg); border-left: 2px solid var(--line); line-height: 1.3; white-space: pre-wrap; word-break: break-word; }
.note { margin: 8px 0 0; line-height: 1.4; }
.err { border: 1px solid var(--ink); padding: 4px 8px; font-size: var(--fs-cell); }
</style>
