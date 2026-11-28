/**
 * PECVD 공정 모듈 2D 그림 — 좌표·센서 위치·단계별 흐름 (W1-P3-06 F, EquipmentDiagram.vue 전용)
 *
 * 좌표계: viewBox 800 × 520(SVG 단위). 이름표(센서 값)는 HTML 버튼이라 이 좌표를 %로 바꿔 놓는다 → 글자는 항상 16px.
 * 부품 배치 근거(수업 정리본, 원문 복사 아님):
 *   - 플라즈마 장비 = RF·Gas·Vacuum 3요소, 가스 박스(MFC·밸브) → 챔버, 진공 = 게이지·스로틀 밸브·드라이 펌프 (11/17 오후 p.45~58)
 *   - PE-CVD = 샤워헤드(상부 전극) + 히터, RF 발생기 13.56 MHz → 매처 → 전극 (11/17 p.56~58, 11/18 박막증착 p.14)
 *   - 매처 Load·Tune, V-I 프로브(Vrms)는 RF 라인 샤워헤드 위 (11/23 04차시 p.4·p.7)
 *   - 히터 척(AlN) + TC → 온도 제어기 → SCR(전력 조정) (11/21 06차시 p.6·p.9·p.100)
 *   - SP-OES = 포어라인(배기단, 스로틀 밸브 뒤)의 자체 플라즈마 + 분광기 (11/23 04차시 p.4 Ⅲ, 11/23 11시 p.51)
 *   - SiH4·NH3·N2 3라인, 센서 11개 위치 = 시제품 E chamber3d.js SENSOR_DEF (OES만 강의대로 배기단으로 옮김)
 */

export const VIEW = { w: 800, h: 520 } as const

export type DiagramSensorState = 'normal' | 'anomaly' | 'missing'
export type DiagramEquipmentState = 'normal' | 'anomaly' | 'delayed' | 'down' | 'requal'

export interface DiagramSensor {
  svid: number
  sensor_name: string
  unit: string
  value: number | null
  expected?: number | null
  state: DiagramSensorState
}

/** 이름표를 핀에 붙이는 방법: lm = 왼쪽 가운데, rm = 오른쪽 가운데, tc = 위 가운데, bc = 아래 가운데 */
export type Align = 'lm' | 'rm' | 'tc' | 'bc'

export interface Placement {
  /** 그림 부품 id(svg 안 data-part) */
  part: string
  /** 이름표 첫 줄(한국어 짧은 이름) */
  short: string
  /** 부품 쪽 끝점(지시선 시작) */
  anchor: [number, number]
  /** 이름표 쪽 끝점(지시선 끝 = 이름표 붙는 점) */
  pin: [number, number]
  align: Align
}

/** 센서 11개(fmc-simulator config/live.yaml) → 부품·이름표 위치 */
export const PLACEMENT: Record<number, Placement> = {
  2002: { part: 'mfc-sih4', short: 'SiH4 유량', anchor: [124, 113], pin: [124, 120], align: 'tc' },
  2001: { part: 'mfc-nh3', short: 'NH3 유량', anchor: [124, 203], pin: [124, 210], align: 'tc' },
  1006: { part: 'rf-gen', short: '반사파', anchor: [440, 30], pin: [452, 36], align: 'lm' },
  1012: { part: 'matcher', short: '매처 Load', anchor: [340, 86], pin: [328, 76], align: 'rm' },
  1013: { part: 'matcher', short: '매처 Tune', anchor: [440, 98], pin: [452, 110], align: 'lm' },
  1001: { part: 'vi-probe', short: 'RF 전압 Vrms', anchor: [372, 139], pin: [360, 150], align: 'rm' },
  1003: { part: 'gauge', short: '챔버 압력', anchor: [577, 262], pin: [584, 256], align: 'lm' },
  1004: { part: 'heater', short: '히터 온도 TC', anchor: [322, 322], pin: [322, 326], align: 'tc' },
  1010: { part: 'htr-ctrl', short: '히터 출력', anchor: [178, 422], pin: [178, 430], align: 'tc' },
  1011: { part: 'apc', short: 'APC 개도', anchor: [470, 434], pin: [464, 448], align: 'rm' },
  9701: { part: 'sp-oes', short: 'OES N 367 nm', anchor: [640, 404], pin: [640, 398], align: 'bc' },
}

/** 핀 좌표 → 이름표 CSS 위치(%)와 붙이는 방향 */
export function tagStyle(p: Placement): Record<string, string> {
  const shift: Record<Align, string> = {
    lm: 'translate(0, -50%)',
    rm: 'translate(-100%, -50%)',
    tc: 'translate(-50%, 0)',
    bc: 'translate(-50%, -100%)',
  }
  return {
    left: `${((p.pin[0] / VIEW.w) * 100).toFixed(3)}%`,
    top: `${((p.pin[1] / VIEW.h) * 100).toFixed(3)}%`,
    transform: shift[p.align],
  }
}

export const STEP_KO: Record<string, string> = {
  STABILIZE: '안정화',
  DEP: '증착',
  PURGE: '퍼지',
  PUMP: '배기',
  TRANSFER: '반송',
  CLEAN: '세정',
}

export type Gas = 'SiH4' | 'NH3' | 'N2'

export interface ProcessView {
  /** 흐르는 가스 라인 */
  gas: Gas[]
  /** 배기(챔버 → APC → 포어라인 → 펌프) 흐름 */
  exhaust: boolean
  /** RF 켜짐(= 플라즈마 표시) */
  rf: boolean
  /** 단계 설명 한 줄 */
  note: string
}

/**
 * 단계 → 무엇이 흐르나. 단계별 설정값은 fmc-simulator config/live.yaml(RCP-SIN-A)과 같다:
 *   STABILIZE 가스 공급·RF 꺼짐 / DEP 가스 + RF / PURGE SiH4·NH3 0(N2만) / PUMP 가스 0, APC 100 % 배기.
 * 값이 들어와 있으면 값도 본다(유량 0이면 그 라인은 멈춤, Vrms 0이면 플라즈마 없음). 수신 끊김이면 아무것도 움직이지 않는다(모르는 상태).
 */
export function processView(stepId: string, eq: DiagramEquipmentState, sensors: DiagramSensor[] = []): ProcessView {
  if (eq === 'down') return { gas: [], exhaust: false, rf: false, note: '통신 끊김 · 흐름 표시 멈춤' }
  const val = (svid: number) => {
    const s = sensors.find((x) => x.svid === svid)
    return s && s.state !== 'missing' && s.value !== null && Number.isFinite(s.value) ? s.value : undefined
  }
  const on = (svid: number) => {
    const v = val(svid)
    return v === undefined || v > 0
  }
  const step = (stepId || '').toUpperCase()
  let gas: Gas[] = []
  let exhaust = false
  let rf = false
  if (step === 'STABILIZE' || step === 'DEP') {
    gas = ['SiH4', 'NH3', 'N2']
    exhaust = true
    rf = step === 'DEP'
  } else if (step === 'PURGE') {
    gas = ['N2']
    exhaust = true
  } else if (step === 'PUMP') {
    exhaust = true
  }
  gas = gas.filter((g) => (g === 'SiH4' ? on(2002) : g === 'NH3' ? on(2001) : true))
  if (rf && !on(1001)) rf = false
  const parts = [gas.length ? `가스 ${gas.join('·')} 공급` : '가스 닫힘', rf ? 'RF 켜짐 · 플라즈마' : 'RF 꺼짐']
  if (exhaust) parts.push('배기 중')
  return { gas, exhaust, rf, note: parts.join(' · ') }
}

export const UNIT_KO: Record<string, string> = { degC: '℃', pct: '%' }
export const unitLabel = (u: string) => UNIT_KO[u] ?? u

/** 값 표시: 압력(Torr)은 소수 둘째 자리, 그 밖은 첫째 자리 */
export function fmtValue(v: number | null | undefined, unit: string): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—'
  return v.toFixed(unit === 'Torr' ? 2 : 1)
}

/** APC 나비 밸브 판 각도(도). 0 % = 닫힘(흐름에 수직, 0°), 100 % = 완전 열림(흐름과 나란히, 90°) */
export function apcAngle(pos: number | null | undefined): number {
  if (pos === null || pos === undefined || !Number.isFinite(pos)) return 0
  return Math.max(0, Math.min(100, pos)) * 0.9
}
