/**
 * fmc-data 응답(P3_설계/api/fmc-data.yaml) → 화면 모양(types.ts PathStatus·AlertRow) 변환 — W1-P4-05. (W1-P3-06: 모니터링 한 장 묶기 buildView는 화면이 §3 API를 직접 쓰게 되어 뺐다)
 *
 * 판정은 하지 않는다(ADR-203). 상태·원인 구간·담당·진단 문장·분류는 fmc-data 값을 그대로 옮기고,
 * 여기서는 이름 바꾸기(down → 'comm' 등)·시각 표시(KST HH:MM:SS)·묶기(배너 항목)만 한다.
 */
import type { AlertRow, EqState, Hop, HopState, PathFaultInfo, PathStatus, RawAlert, RawEquipmentSummary, RawHopState, RawPathFault, RawPathStatus } from '../types'

/**
 * fmc-data HopState → 화면 상태. 끊김(down)만 'comm'(네이비 점멸), 지연은 'delayed'.
 * unknown = 확인 불가(상류 끊김·상류 지연) — 원인 구간에 가려 판정할 수 없음. 중립 표시(네이비·적색 아님, W1-P3-06 L). pending 은 판정 보류라 정상 표시
 */
export function toHopState(s: RawHopState | string | null | undefined): HopState {
  return s === 'down' ? 'comm' : s === 'delayed' ? 'delayed' : s === 'unknown' ? 'unknown' : 'ok'
}

/** 구간 상태 글자(SCR-01 경로 띠·SCR-02 지도 공통) */
export const HOP_STATE_LABEL: Record<HopState, string> = { ok: '정상', delayed: '지연', comm: '끊김', unknown: '확인 불가' }
/**
 * 확인 불가 괄호 글자(fmc-data 0.3.0 upstream_note): 원인 구간이 끊김이면 '상류 끊김', 지연이면 '상류 지연'(2026-11-28 계약 갱신).
 * 범례는 두 가지를 함께 적는다(HOP_UNKNOWN_LEGEND).
 */
export const HOP_UNKNOWN_NOTE = { comm: '상류 끊김', delayed: '상류 지연' } as const
export const HOP_UNKNOWN_LEGEND = '확인 불가(상류 끊김·지연)'

/**
 * 확인 불가 구간 글자 = 서버 note 그대로(W1-P3-06 N, 0.3.0 '확인 불가(상류 끊김)'·'확인 불가(상류 지연)').
 * note 가 없을 때만 원인 구간 상태(cause)로 고른다 — 지연이면 '확인 불가(상류 지연)', 그 밖(끊김·모름)은 '확인 불가(상류 끊김)'.
 * 칸에 두 줄로 보이게 '본문(괄호)'를 main·sub 로 나눈다(괄호가 없으면 sub 빈 글자).
 */
export function unknownNote(h: Pick<Hop, 'note'>, cause?: HopState | null): { full: string; main: string; sub: string } {
  const full = h.note?.trim() || `확인 불가(${cause === 'delayed' ? HOP_UNKNOWN_NOTE.delayed : HOP_UNKNOWN_NOTE.comm})`
  const m = /^(.*?)\s*(\(.+\))$/.exec(full)
  return { full, main: m ? m[1]! : full, sub: m ? m[2]! : '' }
}

/** 장비 행 상태: 경로 끊김 > 경로 지연 > 값 알람 > 정상 */
export function toEqState(e: Pick<RawEquipmentSummary, 'worst_state' | 'value_alarm'>): EqState {
  const h = toHopState(e.worst_state)
  if (h === 'comm' || h === 'delayed') return h
  return e.value_alarm ? 'alarm' : 'ok'
}

export const EQ_STATE_LABEL: Record<EqState, string> = {
  ok: '정상',
  alarm: '장비 이상',
  requal: '재인증',
  comm: '통신 끊김',
  delayed: '통신 지연',
}

/** ISO 시각 → 'HH:MM:SS'(KST). 값이 없으면 '—' */
export function kst(iso: string | null | undefined): string {
  if (!iso) return '—'
  const t = new Date(iso)
  if (Number.isNaN(t.getTime())) return '—'
  return t.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'Asia/Seoul' })
}

const HOP_KIND: Record<string, Hop['kind']> = { equipment: 'equipment', link: 'link', collector: 'collector' }

/** 0.3.0 PathFault → 화면 모양(상태 이름만 바꾼다) */
export function toPathFault(f: RawPathFault, causeHop?: string | null): PathFaultInfo {
  return {
    hop_id: f.hop_id,
    hop_kind: f.hop_kind,
    label: f.label ?? f.hop_id,
    state: toHopState(f.state),
    since: f.since ?? null,
    gap_s: typeof f.gap_s === 'number' ? f.gap_s : null,
    expected_s: typeof f.expected_s === 'number' ? f.expected_s : null,
    owner: f.owner ?? '',
    cause: f.cause ?? (causeHop ? f.hop_id === causeHop : false),
    note: f.note ?? null,
  }
}

export function toPathStatus(raw: RawPathStatus, protocol = 'HSMS'): PathStatus {
  const hops: Hop[] = raw.hops.map((h) => ({
    id: h.hop_id,
    kind: HOP_KIND[h.hop_kind] ?? 'stage',
    label: h.label ?? h.hop_id,
    expected_s: h.expected_s,
    age_s: Math.round(h.gap_s ?? 0),
    last_seen: kst(h.last_seen),
    state: toHopState(h.state),
    note: h.note ?? null,
  }))
  const d = raw.diagnosis
  // 0.3.0 faults 가 없으면(이전 서버) ok 아닌 구간을 hops 에서 그대로 옮긴다 — 판정은 하지 않음(상태는 서버 값)
  const faults = Array.isArray(raw.faults)
    ? raw.faults.map((f) => toPathFault(f, d.hop_id))
    : raw.hops.filter((h) => toHopState(h.state) !== 'ok').map((h) => toPathFault({ ...h, since: null }, d.hop_id))
  return {
    equipment_id: raw.equipment_id,
    protocol,
    hops,
    suspect_hop: d.hop_id,
    owner: d.owner ?? raw.hops.find((h) => h.hop_id === d.hop_id)?.owner ?? null,
    reason: d.hop_id ? d.message : null,
    faults,
  }
}

export function toAlertRow(a: RawAlert): AlertRow {
  return {
    alert_id: a.alert_id,
    at_ts: a.at_ts,
    equipment_id: a.equipment_id,
    hop_id: a.hop_id,
    kind: a.hop_id ? 'path' : 'value',
    from_state: a.from_state,
    to_state: a.to_state,
    message: a.message,
    action: '—',
    owner: '—',
  }
}
