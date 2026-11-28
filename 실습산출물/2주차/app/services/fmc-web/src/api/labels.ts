/** 화면 표시용 이름(목업·실제 공통). 서버 값은 그대로 두고 옆에 한국어만 붙인다 */
export const SENSOR_KO: Record<string, string> = {
  HTR_PV: '히터 온도',
  HTR_OUT: '히터 출력',
  HF_VRMS: 'RF 전압',
  HF_LOAD: '매처 Load',
  HF_TUNE: '매처 Tune',
  RF_REF_POWER: '반사파',
  CHAMBER_PRESSURE: '압력',
  APC_POS: 'APC 개도',
  SPOES_N367: 'OES N 367 nm',
  NH3_FLOW: 'NH3 유량',
  SIH4_FLOW: 'SiH4 유량',
}
export const sensorName = (n: string) => (SENSOR_KO[n] ? `${n} ${SENSOR_KO[n]}` : n)

export const RULE_KO: Record<string, string> = {
  sigma3: '±3σ 밖',
  run3_sigma3: '3매 연속 ±3σ 밖',
  sigma5_single: '5σ 이상 1매',
  sigma4_double: '두 센서 4σ 이상',
  ewma: 'EWMA 한계 밖',
}
export const ruleName = (r: string | null | undefined) => (r ? RULE_KO[r] ?? r : '—')

/** 비율 표시: 0~1이면 %로, 1 초과면 이미 %로 본다(확인 필요: fmc-data kpi 단위) */
export const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : `${(v <= 1 ? v * 100 : v).toFixed(d)}%`)

/**
 * KPI 비율 — fmc-data 는 셀 웨이퍼가 없으면 null 을 준다(정상 0매면 FP, 이상(주입) 0매면 탐지율). '—' 대신 평이한 말로.
 *   FP null → '판정 중(N매)' · 탐지율 null → '주입 전' 또는 '주입 뒤 판정 쌓는 중'(건 단위라 판정 웨이퍼 수를 쓰지 않는다 — 2026-11-28)
 */
/** 탐지 지연(웨이퍼 수 중앙값) — 소수면 한 자리까지(3.0 → 3, 2.5 → 2.5) */
export const delayWafers = (v: number | null | undefined) => (v === null || v === undefined || !Number.isFinite(v) ? '—' : `${Number.isInteger(v) ? v : v.toFixed(1)}매`)
/** 탐지율 보조 줄 — 분모를 보여 준다. 이전 서버(건수 없음)면 null → 줄 숨김 */
export const detectEvents = (k: { injected_events?: number; detected_events?: number }) =>
  k.injected_events === undefined ? null : k.injected_events === 0 ? '주입 건 없음' : `주입 ${k.injected_events}건 중 ${k.detected_events ?? 0}건`

export const kpiRate = (v: number | null | undefined, kind: 'fp' | 'detect', judged: number, d = 1) =>
  v === null || v === undefined || !Number.isFinite(v)
    ? kind === 'fp' ? `판정 중(${judged.toLocaleString()}매)` : '주입 뒤 계산'
    : pct(v, d)
