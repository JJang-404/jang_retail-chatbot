/**
 * 라인 상태 스토어(W1-P3-06) — 라인 현황·장비 8대·수집 경로 8개·알람·시연 상태를 POLL_MS(≤ 15초, FMC-NFR-07)마다 다시 받는다.
 * 목업·실제 모두 같은 주기(목업은 브라우저 안 시뮬레이터가 15초마다 웨이퍼 1매를 만든다).
 * 초점 장비: 사용자가 직접 고르지 않았으면 문제 장비(끊김 > 값 이상 > 지연)로 옮기고, 문제가 없으면 그대로 둔다.
 * 시연 주입·해제 뒤에는 바로 다시 조회한다(15초 기다리지 않음).
 * 동시 다발(W1-P3-06 Q): 장비마다 이상이 여러 건 — 값 이상 계통 전부(judgement anomalies[])·경로 이상 구간 전부(path faults[])를
 *   faults 한 목록으로 모은다(배너 1건 = 이상 1건). 이전 서버(필드 없음)면 장비 state 하나 + 진행 중 알람으로 1건.
 */
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/api'
import { POLL_MS } from '@/config'
import type { DemoState, InjectKind, LineSummary, LiveAlert, LiveEquipment, LiveState, PathFaultInfo, PathStatus, ValueAlarm } from '@/api/types'

export const STATE_LABEL: Record<LiveState, string> = {
  normal: '정상',
  delayed: '통신 지연',
  down: '통신 끊김',
  anomaly: '장비 이상',
  requal: '재인증',
}
const SEVERITY: Record<LiveState, number> = { down: 4, anomaly: 3, requal: 2, delayed: 1, normal: 0 }
/** 함께 있는 상태 전부(정상 뺌). 0.3.0 states 가 없으면 state 하나 */
export function statesOf(e: LiveEquipment): LiveState[] {
  const st = e.states?.length ? e.states : [e.state]
  return st.filter((x) => x !== 'normal').sort((a, b) => SEVERITY[b] - SEVERITY[a])
}
const hasValue = (e: LiveEquipment) => (e.value_anomalies?.length ?? 0) > 0 || statesOf(e).includes('anomaly')

/** 이상 1건 = 배너 1개. kind: comm = 끊김, delayed = 지연, value = 값 이상(계통 1개) */
export interface Fault {
  key: string
  eq: string
  kind: 'comm' | 'delayed' | 'value'
  since: string | null
  value?: ValueAlarm
  path?: PathFaultInfo
}
/** 배너 순서: 끊김 > 지연 > 값 이상(W1-P3-06 Q), 같은 종류면 먼저 시작한 것부터 */
const FAULT_RANK: Record<Fault['kind'], number> = { comm: 0, delayed: 1, value: 2 }
export function sortFaults(fs: Fault[]): Fault[] {
  const ts = (x: string | null) => (x ? Date.parse(x) : Number.POSITIVE_INFINITY)
  return [...fs].sort((a, b) => FAULT_RANK[a.kind] - FAULT_RANK[b.kind] || ts(a.since) - ts(b.since) || a.key.localeCompare(b.key))
}

/** 첫 조회 전 장비 선택 상자에 쓸 기본 8대(PECVD EQP-01~08) */
export const FALLBACK_IDS = Array.from({ length: 8 }, (_, i) => `EQP-0${i + 1}`)

export const INJECT_KINDS: { id: InjectKind; label: string; group: '값 이상' | '경로' }[] = [
  { id: 'A05', label: 'A05 Sliding·드리프트', group: '값 이상' },
  { id: 'A06', label: 'A06 OES 창 오염', group: '값 이상' },
  { id: 'A07', label: 'A07 MFC 이상', group: '값 이상' },
  { id: 'A08', label: 'A08 온도 이상', group: '값 이상' },
  { id: 'path:LINK', label: 'LINK 끊김', group: '경로' },
  { id: 'path:PC', label: '장비 PC 끊김', group: '경로' },
  { id: 'path:COL', label: '수집기 끊김', group: '경로' },
  { id: 'path:delay', label: '통신 지연', group: '경로' },
]

export const useMonitorStore = defineStore('monitor', () => {
  const summary = ref<LineSummary | null>(null)
  const equipment = ref<LiveEquipment[]>([])
  const paths = ref<PathStatus[]>([])
  const alerts = ref<LiveAlert[]>([])
  const demo = ref<DemoState | null>(null)
  /** 장비별 값 이상 계통 전부(judgement). 값 이상 없는 장비는 조회하지 않는다 */
  const judgements = ref<Record<string, ValueAlarm[]>>({})
  const selected = ref('EQP-01')
  /**
   * 보기 범위(W1-P3-06 T 3) — 'all' = 라인 8대 전부, 'one' = selected 장비 1대.
   * 이력·로그·알람 목록이 **같은 값**을 쓴다(모니터링에서 고른 장비 = 이력·로그에서 고른 장비). 화면마다 따로 두지 않는다.
   */
  const scope = ref<'all' | 'one'>('all')
  /** 사용자가 장비를 직접 골랐으면 조회가 초점을 옮기지 않는다 */
  const pinned = ref(false)
  const loadError = ref('')
  const demoError = ref('')
  const busy = ref(false)
  const lastLoaded = ref<Date | null>(null)
  let timer: ReturnType<typeof setInterval> | undefined

  /**
   * 한 번 조회. 라인 현황·장비 행을 먼저 넣는다 → 상단 라인 상태는 경로 8개를 기다리지 않고 어느 화면에서든 첫 응답에 바로 보인다.
   * 경로 8개까지 받으면 lastLoaded 를 바꾼다(SCR-01 그래프·그림이 이 시각에 맞춰 다시 조회).
   */
  async function loadOnce() {
    try {
      const [s, eqs, al, d] = await Promise.all([api.lineSummary(), api.equipment(), api.alerts(), api.demoState().catch(() => null)])
      summary.value = s
      equipment.value = eqs
      alerts.value = al
      demo.value = d
      const worst = [...eqs].sort((a, b) => SEVERITY[b.state] - SEVERITY[a.state])[0]
      if (!eqs.some((e) => e.equipment_id === selected.value)) selected.value = eqs[0]?.equipment_id ?? selected.value
      if (!pinned.value && worst && worst.state !== 'normal') selected.value = worst.equipment_id
      const valueEqs = eqs.filter(hasValue).map((e) => e.equipment_id)
      const [ps, js] = await Promise.all([
        Promise.all(eqs.map((e) => api.path(e.equipment_id))),
        // 판정 조회가 실패해도(이전 서버 등) 화면은 진행 중 알람 7항목으로 보인다 → 장비별로 실패를 삼킨다
        Promise.all(valueEqs.map((id) => api.judgement(id).catch(() => null))),
      ])
      paths.value = ps
      judgements.value = Object.fromEntries(valueEqs.flatMap((id, i) => (js[i] ? [[id, js[i]!]] : [])))
      loadError.value = ''
      lastLoaded.value = new Date()
    } catch (e) {
      // 이전 화면은 그대로 두고 실패만 알린다(다음 주기에 다시 시도)
      loadError.value = e instanceof Error ? e.message : String(e)
    }
  }
  /**
   * 조회는 한 번에 하나. 조회 중에 다시 부르면(주입·해제 직후 등) 지금 조회가 끝난 뒤 한 번 더 조회한다 —
   * 겹쳐 부르지 않으면서 주입 뒤 상태를 다음 주기(5초)까지 기다리지 않게.
   */
  let inflight: Promise<void> | null = null
  let again = false
  function load(): Promise<void> {
    if (inflight) {
      again = true
      return inflight
    }
    inflight = (async () => {
      do {
        again = false
        await loadOnce()
      } while (again)
    })().finally(() => {
      inflight = null
    })
    return inflight
  }

  function select(id: string) {
    selected.value = id
    pinned.value = true
  }
  /** 전체 목록에서 한 줄을 눌러 그 장비로 좁히기(화면을 옮겨도 유지) */
  function selectUnit(id: string) {
    select(id)
    scope.value = 'one'
  }
  /** 되돌아오는 길 — 라인 8대 전부 보기 */
  function showAll() {
    scope.value = 'all'
  }
  /** 지금 목록에 걸 장비 필터. 전체 보기면 null */
  const scopeEq = computed(() => (scope.value === 'one' ? selected.value : null))
  /**
   * 장비 선택 상자용 — **항상 8대 전부**(W1-P3-06 T 3). 기록이 있는 장비만 넣으면 장비가 하나뿐인 것처럼 보인다.
   * 첫 조회 전에는 EQP-01~08 로 채운다.
   */
  const equipmentIds = computed(() => (equipment.value.length ? equipment.value.map((e) => e.equipment_id) : FALLBACK_IDS))

  function startPolling() {
    if (timer) return
    timer = setInterval(() => void load(), POLL_MS)
  }
  function stopPolling() {
    clearInterval(timer)
    timer = undefined
  }

  async function inject(equipmentId: string, kind: InjectKind) {
    busy.value = true
    try {
      demo.value = await api.inject(equipmentId, kind)
      demoError.value = ''
      selected.value = equipmentId
      pinned.value = false
      await load()
    } catch (e) {
      demoError.value = e instanceof Error ? e.message : String(e)
    } finally {
      busy.value = false
    }
  }
  /** kind 를 주면 그 주입 하나만 해제 */
  async function clear(equipmentId?: string, kind?: InjectKind) {
    busy.value = true
    try {
      demo.value = kind ? await api.clear(equipmentId, kind) : await api.clear(equipmentId)
      demoError.value = ''
      await load()
    } catch (e) {
      demoError.value = e instanceof Error ? e.message : String(e)
    } finally {
      busy.value = false
    }
  }

  const problems = computed(() => equipment.value.filter((e) => e.state !== 'normal').sort((a, b) => SEVERITY[b.state] - SEVERITY[a.state]))
  /** 상단 라인 상태: 끊김(네이비 점멸) > 장비 이상(적색) > 재인증 > 지연(네이비 점선) > 정상(색 없음) */
  const lineState = computed<'ok' | 'comm' | 'alarm' | 'requal' | 'delayed'>(() => {
    const s = problems.value[0]?.state
    return s === 'down' ? 'comm' : s === 'anomaly' ? 'alarm' : s === 'requal' ? 'requal' : s === 'delayed' ? 'delayed' : 'ok'
  })
  const lineLabel = computed(() => {
    const p = problems.value
    // 첫 응답 전: '조회 중', 첫 조회가 실패했으면 '조회 실패'(빈 '—' 대신 이유를 보인다)
    if (!p.length) return equipment.value.length ? `${equipment.value.length}대 정상` : loadError.value ? '조회 실패' : '조회 중'
    return `${STATE_LABEL[p[0]!.state]} ${p.filter((x) => x.state === p[0]!.state).length}대`
  })

  /** 장비의 진행 중 알람(가장 최근). 값 이상이면 value_alarm 7항목, 경로면 hop_id */
  function activeAlert(eqId: string): LiveAlert | undefined {
    const eq = equipment.value.find((e) => e.equipment_id === eqId)
    if (!eq || eq.state === 'normal') return undefined
    return activeAlertOf(eqId, eq.state === 'anomaly' ? 'value' : 'path')
  }
  /** 그 장비·종류의 가장 최근 알람이 '회복'이면 진행 중 알람 없음(이미 끝난 옛 끊김 시각을 '…부터'로 보이지 않게) */
  function activeAlertOf(eqId: string, want: 'value' | 'path'): LiveAlert | undefined {
    const last = alerts.value.filter((a) => a.equipment_id === eqId && a.kind === want).sort((a, b) => b.at_ts.localeCompare(a.at_ts))[0]
    return last && !['ok', 'normal'].includes(last.to_state) ? last : undefined
  }

  /** 그 장비·구간의 진행 중 경로 알람(회복 전) */
  function pathAlert(eqId: string, hopId: string): LiveAlert | undefined {
    const last = alerts.value.filter((a) => a.equipment_id === eqId && a.kind === 'path' && a.hop_id === hopId).sort((a, b) => b.at_ts.localeCompare(a.at_ts))[0]
    return last && !['ok', 'normal'].includes(last.to_state) ? last : undefined
  }

  /**
   * 장비의 값 이상 계통 전부(심한 순). 0.3.0: value_anomalies(요약) 마다 judgement 상세를 계통(없으면 센서)으로 짝짓고,
   * 상세가 없으면 요약만으로(값·기대값 모름). 이전 서버: state=anomaly 면 judgement 또는 진행 중 알람 7항목 1건.
   */
  function valueFaults(eqId: string): ValueAlarm[] {
    const eq = equipment.value.find((e) => e.equipment_id === eqId)
    if (!eq) return []
    const full = judgements.value[eqId] ?? []
    const alertSince = () => activeAlertOf(eqId, 'value')?.at_ts ?? null
    if (eq.value_anomalies) {
      return eq.value_anomalies.map((b) => {
        const f = full.find((x) => x.group && x.group === b.group) ?? full.find((x) => x.svid === b.svid)
        if (f) return { ...f, group: f.group ?? b.group, since: f.since ?? b.since }
        return {
          classification: b.label, svid: b.svid, sensor_name: b.sensor, unit: '', value: NaN, expected: NaN, z: b.z, rule: '', recommended_action: '',
          affected_wafers: [], group: b.group, since: b.since,
        }
      })
    }
    if (!statesOf(eq).includes('anomaly')) return []
    if (full.length) return full.map((f) => ({ ...f, since: f.since ?? alertSince() }))
    const a = activeAlertOf(eqId, 'value')
    return a?.value_alarm ? [{ ...a.value_alarm, since: a.value_alarm.since ?? a.at_ts }] : []
  }

  /** 장비의 ok 아닌 경로 구간 전부(경로 순서). 경로 응답 faults → 장비 목록 path_faults 순으로 */
  function pathFaults(eqId: string): PathFaultInfo[] {
    const p = paths.value.find((x) => x.equipment_id === eqId)
    const eq = equipment.value.find((e) => e.equipment_id === eqId)
    const list = p?.faults ?? eq?.path_faults ?? []
    return list.map((f) => ({ ...f, since: f.since ?? (f.state === 'comm' || f.state === 'delayed' ? pathAlert(eqId, f.hop_id)?.at_ts ?? null : null) }))
  }

  /**
   * 라인 전체 이상 목록(배너 1개 = 1건, 제한 없음). 경로는 자기 상태가 끊김·지연인 구간만(확인 불가 구간은 원인 구간에 가려진 것이라 배너 없음 —
   * 오른쪽 패널·수집 경로 화면에는 보인다). 장비 상태가 끊김·지연인데 구간을 아직 못 받았으면 '구간 확인 중' 1건.
   */
  const faults = computed<Fault[]>(() => {
    const out: Fault[] = []
    for (const e of equipment.value) {
      const st = statesOf(e)
      if (!st.length) continue
      const pf = pathFaults(e.equipment_id).filter((f) => f.state === 'comm' || f.state === 'delayed')
      for (const f of pf) out.push({ key: `${e.equipment_id}|path|${f.hop_id}`, eq: e.equipment_id, kind: f.state as 'comm' | 'delayed', since: f.since, path: f })
      if (!pf.length && (st.includes('down') || st.includes('delayed'))) {
        const kind = st.includes('down') ? 'comm' : 'delayed'
        out.push({ key: `${e.equipment_id}|path|?`, eq: e.equipment_id, kind, since: activeAlertOf(e.equipment_id, 'path')?.at_ts ?? null })
      }
      valueFaults(e.equipment_id).forEach((v, i) =>
        out.push({ key: `${e.equipment_id}|value|${v.group || v.svid || i}`, eq: e.equipment_id, kind: 'value', since: v.since ?? null, value: v }),
      )
    }
    return sortFaults(out)
  })

  /** 장비별 지금 살아 있는 이상 건수(전체 알람 패널 배지) — 배너와 같은 원천(faults)에서 센다 */
  const faultCounts = computed<Record<string, number>>(() => {
    const m: Record<string, number> = {}
    for (const f of faults.value) m[f.eq] = (m[f.eq] ?? 0) + 1
    return m
  })

  return {
    summary, equipment, paths, alerts, demo, judgements, selected, scope, pinned, loadError, demoError, busy, lastLoaded,
    load, select, selectUnit, showAll, startPolling, stopPolling, inject, clear, problems, lineState, lineLabel, activeAlert, pathAlert,
    valueFaults, pathFaults, faults, faultCounts, scopeEq, equipmentIds,
  }
})
