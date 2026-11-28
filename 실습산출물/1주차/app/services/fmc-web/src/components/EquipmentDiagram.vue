<!--
  PECVD 공정 모듈 2D 그림(W1-P3-06 F) — 손으로 그린 SVG 단색 선 그림 + 부품 옆 센서 값 이름표(HTML 버튼).
  부품: 가스 박스(SiH4·NH3·N2, 밸브·MFC) · RF 발생기 · 매처 · V-I 프로브 · 샤워헤드 · 챔버 · 플라즈마 · 웨이퍼 · 히터 척(TC) ·
        온도 제어기 · 압력계 · APC(스로틀 밸브) · 포어라인 SP-OES + 분광기 · 드라이 펌프 · 장비 PC → LINK → 수집기
  색은 비정상에만(화면설계서 §7): 장비 이상 = 적색 이름표·부품 선, 미수신 = 네이비 점선(comm.css), 정상 = 회색·진회색.
  움직임: 가스 공급 단계에서 가스 라인·배기 안 진회색 점선이 흐른다(멈추면 사라짐), DEP(RF 켜짐)에서만 플라즈마 빗금.
  좌표·센서 위치·단계별 흐름: diagram/layout.ts
  이름표 자리(W1-P3-06 P): 화면 픽셀로 잰 이름표 크기 + 그림 부품·글자·배관을 장애물로 두고 diagram/place.ts가 겹침 없는 자리를 고른다.
    그림 크기가 바뀌면(창 폭·크기 조절 손잡이) 다시 놓는다. 그래도 겹치면(그림이 너무 작음) '목록 보기' — 그림에는 번호, 이름표는 그림 아래 표.
-->
<script setup lang="ts">
import { computed, nextTick, onMounted, ref, useId, watch } from 'vue'
import { useWidth } from '@/composables/useWidth'
import {
  PLACEMENT,
  STEP_KO,
  VIEW,
  apcAngle,
  fmtValue,
  processView,
  tagStyle,
  unitLabel,
  type DiagramEquipmentState,
  type DiagramSensor,
  type DiagramSensorState,
} from './diagram/layout'
import { placeTags, type Placed, type Rect, type Seg } from './diagram/place'

const props = withDefaults(
  defineProps<{
    sensors: DiagramSensor[]
    stepId?: string
    equipmentState?: DiagramEquipmentState
    selectedSvid?: number | null
    equipmentId?: string
    /** 그림(이름표 영역) 최대 높이 px — 주면 가로를 비율대로 줄인다(최소 폭 640 대신). W1-P3-06 N: SCR-01 한 화면 배치 */
    maxStageHeight?: number | null
  }>(),
  { stepId: '', equipmentState: 'normal', selectedSvid: null, equipmentId: '', maxStageHeight: null },
)
const boxStyle = computed(() =>
  props.maxStageHeight ? { minWidth: '0', maxWidth: `${Math.round((props.maxStageHeight * VIEW.w) / VIEW.h)}px` } : undefined,
)
const emit = defineEmits<{ select: [svid: number] }>()

const uid = useId()
const stage = ref<HTMLElement | null>(null)
const width = useWidth(stage, VIEW.w)
/** SVG 글자를 화면 15px로 유지(viewBox가 줄어도 글자는 그대로). 작은 그림(maxStageHeight)이면 13.5px — 부품 글자가 상자를 넘지 않게(최소 13px) */
const fs = computed(() => +((props.maxStageHeight ? 13.5 : 15) * Math.min(1.4, Math.max(0.7, VIEW.w / width.value))).toFixed(2))

const down = computed(() => props.equipmentState === 'down')
/** 기대값은 증착(DEP) 웨이퍼 평균 기준 — 다른 단계의 순간값과 바로 비교되지 않게 '(증착 평균)'을 붙인다(W1-P3-06 N) */
const isDep = computed(() => (props.stepId || '').toUpperCase() === 'DEP')
/* 작은 그림(maxStageHeight)에서는 끊김 이름표에 보조 줄을 두지 않는다 — 네이비 점선 테두리 + 그림 머리 '통신 끊김 · 마지막 값'으로 알림(이름표 겹침 방지, 읽기 프로그램 글자는 그대로 '미수신, 마지막 값') */
const pv = computed(() => processView(props.stepId, props.equipmentState, props.sensors))
const flowing = (key: string) => {
  const g = pv.value.gas
  switch (key) {
    case 'sih4': return g.includes('SiH4')
    case 'nh3': return g.includes('NH3')
    case 'n2': return g.includes('N2')
    case 'man-top': return g.includes('SiH4') || g.includes('NH3')
    case 'man-bot': return g.includes('N2')
    case 'inlet':
    case 'plenum': return g.length > 0
    default: return pv.value.exhaust // exhaust·out
  }
}

/** 가스·배기 배관(관 = 바깥선 + 안쪽 바탕, 흐름 = 가운데 점선) */
const PIPES = [
  { key: 'sih4', d: 'M62,100 H214' },
  { key: 'nh3', d: 'M62,190 H214' },
  { key: 'n2', d: 'M62,280 H214' },
  { key: 'man-top', d: 'M214,100 V197' },
  { key: 'man-bot', d: 'M214,280 V197' },
  { key: 'inlet', d: 'M214,197 H262' },
  { key: 'plenum', d: 'M262,197 H518' },
  { key: 'exhaust', d: 'M483,400 V470 H690' },
  { key: 'out', d: 'M780,470 H796' },
] as const
const GAS_ROWS = [
  { key: 'sih4', name: 'SiH4', y: 100, part: 'mfc-sih4' },
  { key: 'nh3', name: 'NH3', y: 190, part: 'mfc-nh3' },
  { key: 'n2', name: 'N2', y: 280, part: 'mfc-n2' },
] as const
const bowtie = (x: number, y: number) => `M${x - 8},${y - 7} L${x - 8},${y + 7} L${x + 8},${y - 7} L${x + 8},${y + 7} Z`
const HOLES = Array.from({ length: 14 }, (_, i) => 284 + i * 16)

interface Tag {
  s: DiagramSensor
  st: DiagramSensorState
  short: string
  part: string
  style: Record<string, string>
  leader: [number, number, number, number]
  value: string
  unit: string
  expected: string | null
  aria: string
}
const placed = computed(() => props.sensors.filter((s) => PLACEMENT[s.svid]))
const unplaced = computed(() => props.sensors.filter((s) => !PLACEMENT[s.svid]))
/** 끊김이면 이름표는 미수신(마지막 값). 단 끊기기 전 시작된 이상 센서는 적색 그대로(W1-P3-06 Q — 네이비 덮개 + 적색 이름표) */
const effState = (s: DiagramSensor): DiagramSensorState => (down.value && s.state !== 'anomaly' ? 'missing' : s.state)
const tags = computed<Tag[]>(() =>
  placed.value.map((s) => {
    const p = PLACEMENT[s.svid]!
    const st = effState(s)
    const unit = unitLabel(s.unit)
    const value = fmtValue(s.value, s.unit)
    const expected = s.expected === null || s.expected === undefined ? null : fmtValue(s.expected, s.unit)
    const stText = st === 'anomaly' ? `이상${expected ? `, 기대값 ${expected} ${unit}` : ''}` : st === 'missing' ? '미수신, 마지막 값' : '정상'
    return {
      s,
      st,
      short: p.short,
      part: p.part,
      style: tagStyle(p),
      leader: [p.anchor[0], p.anchor[1], p.pin[0], p.pin[1]],
      value,
      unit,
      expected,
      aria: `${p.short} ${s.sensor_name} ${value} ${unit}, ${stText}`,
    }
  }),
)
const badParts = computed(() => new Set(tags.value.filter((t) => t.st === 'anomaly').map((t) => t.part)))
const partCls = (id: string) => ['part', { 'part-bad': badParts.value.has(id) }]

/* ── 이름표 자동 배치(W1-P3-06 P) ── */
const svgEl = ref<SVGSVGElement | null>(null)
const tagEls = new Map<number, HTMLElement>()
const setTagEl = (svid: number) => (el: unknown) => {
  if (el instanceof HTMLElement) tagEls.set(svid, el)
  else tagEls.delete(svid)
}
/** 배치 결과(px). null = 아직 못 잼(첫 그리기·jsdom) → layout.ts 손 좌표(%)로 놓는다 */
const laid = ref<{ w: number; h: number; at: Map<number, Placed> } | null>(null)
/** 그림이 너무 작아 겹침 없이 못 놓으면 true — 그림에는 번호, 이름표는 그림 아래 목록 */
const listMode = ref(false)
const tagNo = computed(() => new Map(tags.value.map((t, i) => [t.s.svid, i + 1])))
let lastKey = ''
/** 목록 보기로 바꾸는 기준: 그림 글자를 가린 넓이(px²) · 지시선 길이(px, 그림 폭의 30 %와 큰 값) */
const LIST_TEXT_COVER = 120
const LIST_LEADER_MIN = 150

/** 그림 부품 상자·글자(장애물)와 배관·전선·벽(선)을 viewBox 단위로 모은다 — 이름표가 가리면 안 되는 것 */
function drawingGeometry(svg: SVGSVGElement, k: number): { obstacles: Rect[]; lines: Seg[] } {
  const obstacles: Rect[] = []
  const lines: Seg[] = []
  const num = (el: Element, a: string) => parseFloat(el.getAttribute(a) ?? '0')
  const seg = (x1: number, y1: number, x2: number, y2: number) => lines.push({ x1: x1 * k, y1: y1 * k, x2: x2 * k, y2: y2 * k })
  const box = (x: number, y: number, w: number, h: number, pad = 0, weight = 1) =>
    obstacles.push({ x: (x - pad) * k, y: (y - pad) * k, w: (w + pad * 2) * k, h: (h + pad * 2) * k, weight })
  for (const el of svg.querySelectorAll('rect.box, rect.wafer')) {
    const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((a) => num(el, a)) as [number, number, number, number]
    if (el.closest('[data-part="gas-box"]')) {
      // 가스 박스 = 큰 테두리 — 안쪽은 비워 두고 네 변만 선으로
      seg(x, y, x + w, y); seg(x + w, y, x + w, y + h); seg(x, y + h, x + w, y + h); seg(x, y, x, y + h)
    } else box(x, y, w, h)
  }
  for (const el of svg.querySelectorAll('circle.box')) {
    const [cx, cy, r] = ['cx', 'cy', 'r'].map((a) => num(el, a)) as [number, number, number]
    box(cx - r, cy - r, r * 2, r * 2)
  }
  for (const el of svg.querySelectorAll('text.lab, path.valve')) {
    const g = el as SVGGraphicsElement
    if (typeof g.getBBox !== 'function') continue
    const b = g.getBBox()
    if (b.width > 0) box(b.x, b.y, b.width, b.height, 2, el.tagName === 'text' ? 2 : 1)
  }
  for (const el of svg.querySelectorAll('line.wire, line.link-line, line.tc, line.leader-static')) {
    seg(num(el, 'x1'), num(el, 'y1'), num(el, 'x2'), num(el, 'y2'))
  }
  for (const el of svg.querySelectorAll('path.pipe-o, path.wall')) {
    // 이 그림의 관·벽은 M·H·V로만 그린다
    let x = 0, y = 0
    for (const [, c, n] of (el.getAttribute('d') ?? '').matchAll(/([MHVL])\s*([-\d.,\s]+)/g)) {
      const v = n!.split(/[\s,]+/).filter(Boolean).map(Number)
      if (c === 'M') { x = v[0]!; y = v[1]! }
      else if (c === 'H') { seg(x, y, v[0]!, y); x = v[0]! }
      else if (c === 'V') { seg(x, y, x, v[0]!); y = v[0]! }
      else if (c === 'L') { seg(x, y, v[0]!, v[1]!); x = v[0]!; y = v[1]! }
    }
  }
  return { obstacles, lines }
}

/** 이름표 가운데 = 손으로 정한 핀 + 붙이는 방향 */
function preferCenter(svid: number, w: number, h: number, k: number): [number, number] {
  const p = PLACEMENT[svid]!
  const [x, y] = [p.pin[0] * k, p.pin[1] * k]
  return p.align === 'lm' ? [x + w / 2, y] : p.align === 'rm' ? [x - w / 2, y] : p.align === 'tc' ? [x, y + h / 2] : [x, y - h / 2]
}

function relayout() {
  const st = stage.value
  const svg = svgEl.value
  if (!st || !svg) return
  const W = st.clientWidth
  const H = st.clientHeight
  if (W < 50 || H < 50) return
  // 이름표 폭은 8px 단위로 올려 잡는다 — 값 자릿수가 조금 바뀌어도(5초 조회) 자리가 흔들리지 않게(높이는 줄 수로만 바뀌니 그대로)
  const sizes = tags.value.map((t) => {
    const el = tagEls.get(t.s.svid)
    return { id: t.s.svid, w: Math.ceil((el?.offsetWidth ?? 0) / 8) * 8, h: Math.ceil(el?.offsetHeight ?? 0) }
  })
  if (sizes.some((z) => z.w === 0 || z.h === 0)) return
  const key = `${W}x${H}|${props.stepId}|${sizes.map((z) => `${z.id}:${z.w}x${z.h}`).join(',')}`
  if (key === lastKey) return
  lastKey = key
  const k = W / VIEW.w
  const { obstacles, lines } = drawingGeometry(svg, k)
  const res = placeTags({
    stage: { w: W, h: H },
    tags: sizes.map((z) => ({ id: z.id, w: z.w, h: z.h, anchor: [PLACEMENT[z.id]!.anchor[0] * k, PLACEMENT[z.id]!.anchor[1] * k], prefer: preferCenter(z.id, z.w, z.h, k) })),
    obstacles,
    lines,
  })
  laid.value = { w: W, h: H, at: new Map(res.placed.map((p) => [p.id, p])) }
  // 겹치거나, 그림 글자를 가리거나, 지시선이 너무 길면(그림이 작음) 목록 보기
  listMode.value = !res.ok || res.textCover > LIST_TEXT_COVER || res.leaderBlocked > 0 || res.maxLeader > Math.max(LIST_LEADER_MIN, W * 0.3)
  st.dataset.coverArea = String(res.coverArea)
  st.dataset.textCover = String(res.textCover)
}
const relayoutSoon = () => void nextTick(() => requestAnimationFrame(relayout))
onMounted(relayoutSoon)
watch(
  () => [width.value, props.maxStageHeight, props.stepId, tags.value.map((t) => `${t.s.svid}${t.value}${t.st}${t.expected}`).join('|')],
  relayoutSoon,
)
/** 목록 보기 번호 자리(viewBox 단위): 부품 끝점에서 이름표 쪽(pin 방향)으로 번호 반지름만큼 — 부품 글자를 덮지 않게. 반지름은 화면 11px */
const numR = computed(() => 11 / ((laid.value?.w ?? VIEW.w) / VIEW.w))
const numAt = (svid: number): [number, number] => {
  const p = PLACEMENT[svid]!
  const dx = p.pin[0] - p.anchor[0]
  const dy = p.pin[1] - p.anchor[1]
  const d = Math.hypot(dx, dy) || 1
  const off = numR.value + 2
  return [p.anchor[0] + (dx / d) * off, p.anchor[1] + (dy / d) * off]
}
const posStyle = (t: Tag): Record<string, string> => {
  const p = laid.value?.at.get(t.s.svid)
  return p ? { left: `${p.x}px`, top: `${p.y}px` } : t.style
}

const apc = computed(() => {
  const s = props.sensors.find((x) => x.svid === 1011)
  return apcAngle(s?.value)
})

const stepName = computed(() => {
  const id = (props.stepId || '').toUpperCase()
  if (!id) return '단계 정보 없음'
  return STEP_KO[id] ? `${id} · ${STEP_KO[id]}` : id
})
const STATE_TEXT: Record<DiagramEquipmentState, string> = {
  normal: '정상',
  anomaly: '장비 이상',
  requal: '재인증',
  delayed: '통신 지연',
  down: '통신 끊김 · 마지막 값',
}
const title = computed(() => `PECVD 공정 모듈 그림${props.equipmentId ? ` ${props.equipmentId}` : ''} — ${STATE_TEXT[props.equipmentState]}`)
const desc = computed(() => {
  const bad = tags.value.filter((t) => t.st === 'anomaly').map((t) => `${t.short} ${t.value} ${t.unit}`)
  return [
    `현재 단계 ${stepName.value}${down.value ? '(마지막 수신)' : ''}. ${pv.value.note}.`,
    '가스 박스(SiH4·NH3·N2, MFC) → 샤워헤드 → 챔버 플라즈마 → 히터 척 위 웨이퍼, RF 발생기 → 매처 → V-I 프로브 → 샤워헤드, 배기 APC → SP-OES → 드라이 펌프, 장비 PC → LINK → 수집기.',
    bad.length ? `이상 센서: ${bad.join(', ')}.` : '',
  ]
    .filter(Boolean)
    .join(' ')
})
</script>

<template>
  <div class="eqd" data-testid="equipment-diagram" :data-step="stepId" :data-eq-state="equipmentState" :style="boxStyle">
    <div class="eqd-head">
      <span class="step" data-testid="diagram-step">
        <span class="k">현재 단계</span> <strong>{{ stepName }}</strong><span v-if="down" class="k"> (마지막 수신)</span>
      </span>
      <span class="note">{{ pv.note }}</span>
      <span
        class="tag"
        :class="{ alarm: equipmentState === 'anomaly', requal: equipmentState === 'requal', comm: down, delayed: equipmentState === 'delayed' }"
        :data-state="down ? 'comm' : equipmentState === 'delayed' ? 'delayed' : undefined"
        data-testid="diagram-state"
      >{{ STATE_TEXT[equipmentState] }}</span>
    </div>

    <div ref="stage" class="stage">
      <svg
        ref="svgEl"
        class="eqd-svg"
        :viewBox="`0 0 ${VIEW.w} ${VIEW.h}`"
        preserveAspectRatio="xMidYMid meet"
        role="img"
        :aria-labelledby="`${uid}-t ${uid}-d`"
        :style="{ fontSize: `${fs}px` }"
      >
        <title :id="`${uid}-t`">{{ title }}</title>
        <desc :id="`${uid}-d`">{{ desc }}</desc>
        <defs>
          <pattern :id="`${uid}-hatch`" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="10" class="hatch-line" />
          </pattern>
        </defs>

        <!-- 가스 박스 -->
        <g data-part="gas-box">
          <rect class="box" x="12" y="40" width="184" height="290" />
          <text class="lab b" x="22" y="62">가스 박스</text>
        </g>

        <!-- 배관(관) -->
        <g class="pipes">
          <path v-for="p in PIPES" :key="'o' + p.key" class="pipe-o" :d="p.d" />
          <path v-for="p in PIPES" :key="'i' + p.key" class="pipe-i" :d="p.d" />
          <template v-for="p in PIPES" :key="'f' + p.key">
            <path v-if="flowing(p.key)" class="flow" :class="p.key === 'exhaust' || p.key === 'out' ? 'flow-exh' : 'flow-gas'" :data-flow="p.key" :d="p.d" />
          </template>
        </g>

        <!-- 가스 라인: 이름 · 밸브 · MFC · 최종 밸브 -->
        <g v-for="r in GAS_ROWS" :key="r.key">
          <text class="lab" x="20" :y="r.y + 5">{{ r.name }}</text>
          <path class="valve" :d="bowtie(80, r.y)" />
          <g :data-part="r.part" :class="partCls(r.part)">
            <rect class="box mfc" x="96" :y="r.y - 13" width="56" height="26" />
            <text class="lab c" x="124" :y="r.y + 5">MFC</text>
          </g>
          <path class="valve" :d="bowtie(178, r.y)" />
        </g>

        <!-- RF: 발생기 → 매처 → V-I 프로브 → 샤워헤드 -->
        <line class="wire" x1="390" y1="48" x2="390" y2="72" />
        <line class="wire rod" x1="390" y1="112" x2="390" y2="176" />
        <g data-part="rf-gen" :class="partCls('rf-gen')">
          <rect class="box" x="340" y="10" width="100" height="38" />
          <text class="lab c b" x="390" y="34">RF 발생기</text>
        </g>
        <text class="lab muted" x="330" y="34" text-anchor="end">13.56 MHz</text>
        <g data-part="matcher" :class="partCls('matcher')">
          <rect class="box" x="340" y="72" width="100" height="40" />
          <text class="lab c b" x="390" y="97">매처</text>
        </g>
        <g data-part="vi-probe" :class="partCls('vi-probe')">
          <rect class="box" x="372" y="128" width="36" height="22" />
          <text class="lab c" x="390" y="144">V-I</text>
        </g>

        <!-- 챔버 -->
        <g data-part="chamber">
          <path class="wall" d="M250,190 V400 H530 V190" />
          <text class="lab b" x="522" y="392" text-anchor="end">챔버 (PM)</text>
        </g>
        <g data-part="showerhead" :class="partCls('showerhead')">
          <rect class="box lid" x="244" y="176" width="292" height="14" />
          <rect class="box plate" x="272" y="204" width="236" height="8" />
          <line v-for="x in HOLES" :key="x" class="hole" :x1="x" :x2="x" y1="213" y2="218" />
          <line class="leader leader-static" x1="508" y1="206" x2="540" y2="198" />
          <text class="lab" x="542" y="203">샤워헤드</text>
        </g>
        <g data-part="plasma" :data-on="pv.rf ? 'true' : 'false'">
          <rect v-if="pv.rf" class="plasma" data-testid="plasma-hatch" x="276" y="224" width="228" height="60" :fill="`url(#${uid}-hatch)`" />
          <text v-if="pv.rf" class="lab c" x="390" y="258">플라즈마</text>
        </g>
        <g data-part="wafer">
          <rect class="wafer" x="302" y="288" width="176" height="6" />
          <text class="lab muted" x="486" y="283" text-anchor="end">웨이퍼</text>
        </g>
        <g data-part="heater" :class="partCls('heater')">
          <rect class="box" x="290" y="294" width="200" height="28" />
          <text class="lab c" x="390" y="313">히터 척 (AlN)</text>
          <rect class="box" x="378" y="322" width="24" height="83" />
          <line class="tc" x1="396" y1="322" x2="396" y2="405" />
        </g>

        <!-- 온도 제어기(SCR) -->
        <line class="wire" x1="378" y1="405" x2="236" y2="405" />
        <g data-part="htr-ctrl" :class="partCls('htr-ctrl')">
          <rect class="box" x="120" y="388" width="116" height="34" />
          <text class="lab c" x="178" y="410">온도 제어기</text>
        </g>

        <!-- 압력계 -->
        <line class="wire" x1="530" y1="262" x2="548" y2="262" />
        <g data-part="gauge" :class="partCls('gauge')">
          <circle class="box" cx="562" cy="262" r="14" />
          <text class="lab c" x="562" y="267">P</text>
          <text class="lab c muted" x="562" y="300">압력계</text>
        </g>

        <!-- 배기: APC(나비 밸브) → SP-OES → 드라이 펌프 -->
        <g data-part="apc" :class="partCls('apc')">
          <circle class="box" cx="483" cy="428" r="13" />
          <line class="apc-plate" data-testid="apc-plate" x1="472" y1="428" x2="494" y2="428" :transform="`rotate(${apc} 483 428)`" />
          <text class="lab" x="502" y="433">APC</text>
        </g>
        <g data-part="sp-oes" :class="partCls('sp-oes')">
          <rect class="box" x="612" y="460" width="44" height="20" />
          <line class="wire" x1="634" y1="460" x2="634" y2="432" />
          <rect class="box" x="600" y="404" width="80" height="28" />
          <text class="lab c" x="640" y="423">분광기</text>
          <text class="lab c muted" x="634" y="500">SP-OES</text>
        </g>
        <g data-part="pump" :class="partCls('pump')">
          <rect class="box" x="690" y="448" width="90" height="44" />
          <text class="lab c" x="735" y="475">드라이 펌프</text>
          <text class="lab muted" x="796" y="512" text-anchor="end">배기 → 스크러버</text>
        </g>

        <!-- 수집 경로: 장비 PC → LINK → 수집기 -->
        <g data-part="eqp-pc">
          <rect class="box" x="620" y="10" width="160" height="38" />
          <text class="lab c" x="700" y="34">장비 PC (EQP)</text>
        </g>
        <g data-part="link">
          <line
            class="link-line"
            :class="{ 'comm-line': down }"
            :data-state="down ? 'comm' : equipmentState === 'delayed' ? 'delayed' : undefined"
            data-testid="diagram-link"
            x1="700"
            y1="48"
            x2="700"
            y2="96"
          />
          <text class="lab" :class="{ 'comm-text': down }" :data-state="down ? 'comm' : undefined" x="712" y="78">
            LINK{{ down ? ' · 끊김' : equipmentState === 'delayed' ? ' · 지연' : '' }}
          </text>
        </g>
        <g data-part="collector">
          <rect class="box" x="620" y="96" width="160" height="38" />
          <text class="lab c" x="700" y="120">수집기 (COL)</text>
        </g>

        <!-- 지시선(부품 → 이름표) — 자동 배치 전(첫 그리기)에만. 배치 뒤에는 위 덮개 SVG(px)에 그린다 -->
        <line
          v-for="t in laid ? [] : tags"
          :key="'l' + t.s.svid"
          class="leader"
          :class="{ 'leader-bad': t.st === 'anomaly' }"
          :x1="t.leader[0]"
          :y1="t.leader[1]"
          :x2="t.leader[2]"
          :y2="t.leader[3]"
        />

        <!-- 목록 보기: 부품에 번호(아래 목록의 번호와 같음) -->
        <g v-if="listMode" class="nums" data-testid="diagram-numbers">
          <g v-for="t in tags" :key="'n' + t.s.svid" :class="{ 'num-bad': t.st === 'anomaly' }">
            <circle class="num-c" :cx="numAt(t.s.svid)[0]" :cy="numAt(t.s.svid)[1]" :r="numR" />
            <text class="num-t" :x="numAt(t.s.svid)[0]" :y="numAt(t.s.svid)[1]" dominant-baseline="central">{{ tagNo.get(t.s.svid) }}</text>
          </g>
        </g>

        <!-- 미수신 덮개(네이비 점선) -->
        <rect
          v-if="down"
          class="comm-fill miss-cover"
          data-state="comm"
          data-testid="diagram-missing-cover"
          x="4"
          y="4"
          :width="VIEW.w - 8"
          :height="VIEW.h - 8"
          fill-opacity="0.22"
        />
      </svg>

      <!-- 지시선(px, 자동 배치 결과) -->
      <svg v-if="laid && !listMode" class="leaders" :viewBox="`0 0 ${laid.w} ${laid.h}`" aria-hidden="true">
        <template v-for="t in tags" :key="'L' + t.s.svid">
          <template v-if="laid.at.get(t.s.svid)">
            <line
              class="leader"
              :class="{ 'leader-bad': t.st === 'anomaly' }"
              :data-svid="t.s.svid"
              :x1="laid.at.get(t.s.svid)!.leader[0]"
              :y1="laid.at.get(t.s.svid)!.leader[1]"
              :x2="laid.at.get(t.s.svid)!.leader[2]"
              :y2="laid.at.get(t.s.svid)!.leader[3]"
            />
            <circle class="leader-dot" :class="{ 'leader-bad': t.st === 'anomaly' }" :cx="laid.at.get(t.s.svid)!.leader[0]" :cy="laid.at.get(t.s.svid)!.leader[1]" r="2.5" />
          </template>
        </template>
      </svg>

      <button
        v-for="t in listMode ? [] : tags"
        :key="t.s.svid"
        :ref="setTagEl(t.s.svid)"
        type="button"
        class="dtag"
        :class="{ bad: t.st === 'anomaly', sel: selectedSvid === t.s.svid, placed: !!laid }"
        :style="posStyle(t)"
        :data-svid="t.s.svid"
        :data-part="t.part"
        :data-state="t.st === 'missing' ? 'comm' : undefined"
        :data-testid="`diagram-tag-${t.s.svid}`"
        :aria-label="t.aria"
        :aria-pressed="selectedSvid === t.s.svid"
        :title="t.aria"
        @click="emit('select', t.s.svid)"
      >
        <span class="nm">{{ t.short }}</span>
        <span class="vl">{{ t.value }}<span class="un">{{ t.unit }}</span></span>
        <span v-if="t.st === 'missing' && !maxStageHeight" class="sub">미수신 · 마지막 값</span>
        <span v-else-if="t.st === 'anomaly' && t.expected" class="sub">기대 {{ t.expected }}{{ isDep ? '' : '(증착 평균)' }}</span>
      </button>
    </div>

    <p v-if="listMode" class="list-note" data-testid="diagram-list-note">그림이 작아 센서 값은 아래 목록(번호 = 그림 번호). 그림 크기·열 경계를 끌어 넓히면 그림 위에 표시</p>
    <div v-if="listMode" class="tag-list" data-testid="diagram-tag-list">
      <button
        v-for="t in tags"
        :key="t.s.svid"
        :ref="setTagEl(t.s.svid)"
        type="button"
        class="dtag inline"
        :class="{ bad: t.st === 'anomaly', sel: selectedSvid === t.s.svid }"
        :data-svid="t.s.svid"
        :data-part="t.part"
        :data-state="t.st === 'missing' ? 'comm' : undefined"
        :data-testid="`diagram-tag-${t.s.svid}`"
        :aria-label="t.aria"
        :aria-pressed="selectedSvid === t.s.svid"
        :title="t.aria"
        @click="emit('select', t.s.svid)"
      >
        <span class="nm"><span class="no">{{ tagNo.get(t.s.svid) }}</span>{{ t.short }}</span>
        <span class="vl">{{ t.value }}<span class="un">{{ t.unit }}</span></span>
        <span v-if="t.st === 'anomaly' && t.expected" class="sub">기대 {{ t.expected }}{{ isDep ? '' : '(증착 평균)' }}</span>
      </button>
    </div>

    <div v-if="unplaced.length" class="extra">
      <span class="k">그림에 없는 센서</span>
      <button
        v-for="s in unplaced"
        :key="s.svid"
        type="button"
        class="dtag inline"
        :class="{ bad: effState(s) === 'anomaly', sel: selectedSvid === s.svid }"
        :data-state="effState(s) === 'missing' ? 'comm' : undefined"
        :data-svid="s.svid"
        :aria-label="`${s.sensor_name} ${fmtValue(s.value, s.unit)} ${unitLabel(s.unit)}`"
        @click="emit('select', s.svid)"
      >
        <span class="nm">{{ s.sensor_name }}</span>
        <span class="vl">{{ fmtValue(s.value, s.unit) }}<span class="un">{{ unitLabel(s.unit) }}</span></span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.eqd { min-width: 640px; max-width: 800px; }
.eqd-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; margin-bottom: 4px; font-size: var(--fs-body); }
.eqd-head .k { color: var(--muted); font-size: var(--fs-meta); }
.eqd-head .step { white-space: nowrap; } /* '현재 단계 …(마지막 수신)'은 한 덩어리로 줄을 넘긴다(W1-P3-06 S) */
.eqd-head .note { color: var(--muted); font-size: var(--fs-meta); flex: 1 1 auto; }
.stage { position: relative; width: 100%; aspect-ratio: 800 / 520; }
.eqd-svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; font-family: inherit; }

/* 그림: 단색 선(ISA-101 회색) */
.box { fill: var(--panel); stroke: var(--ink); stroke-width: 1.5; }
.box.lid { fill: var(--line-soft); }
.box.plate { fill: var(--line-soft); }
.wall { fill: none; stroke: var(--ink); stroke-width: 3; }
.wire { stroke: var(--ink); stroke-width: 1.5; }
.wire.rod { stroke-width: 3; }
.hole { stroke: var(--muted); stroke-width: 1.5; }
.valve { fill: var(--panel); stroke: var(--ink); stroke-width: 1.3; }
.wafer { fill: var(--muted); stroke: none; }
.tc { stroke: var(--muted); stroke-width: 1; stroke-dasharray: 3 2; }
.apc-plate { stroke: var(--ink); stroke-width: 2.5; }
.lab { fill: var(--ink); }
.lab.b { font-weight: 600; }
.lab.c { text-anchor: middle; }
.lab.muted { fill: var(--muted); }
.leader { stroke: var(--muted); stroke-width: 1; }
.leader-bad { stroke: var(--bad); stroke-width: 1.5; }
.link-line { stroke: var(--ink); stroke-width: 2; }
.link-line[data-state="delayed"] { stroke: var(--delay); stroke-dasharray: 2 4; }
.part-bad .box { stroke: var(--bad); stroke-width: 2.5; }
.miss-cover { stroke-width: 2; stroke-dasharray: 8 6; pointer-events: none; }

/* 배관: 관(바깥선 + 안쪽 바탕) + 흐름(가운데 진회색 점선) */
.pipe-o { fill: none; stroke: var(--muted); stroke-width: 7; }
.pipe-i { fill: none; stroke: var(--bg); stroke-width: 4; }
.flow { fill: none; stroke: var(--ink); stroke-width: 1.6; stroke-dasharray: 5 7; animation: eqd-flow 0.9s linear infinite; }
.flow-exh { animation-duration: 1.3s; }
@keyframes eqd-flow { to { stroke-dashoffset: -12; } }
@media (prefers-reduced-motion: reduce) { .flow { animation: none; } }

/* 플라즈마: RF 켜짐에서만 아주 옅은 회색 빗금 */
.plasma { stroke: none; }
.hatch-line { stroke: var(--line); stroke-width: 1.2; }

/* 센서 이름표(값 16px) */
.dtag {
  position: absolute; display: flex; flex-direction: column; align-items: flex-start;
  padding: 1px 7px 2px; margin: 0; min-width: 84px; border-radius: 0;
  background: var(--panel); color: var(--ink); border: 1px solid var(--line);
  line-height: 1.25; text-align: left; white-space: nowrap; cursor: pointer;
}
.dtag .nm { font-size: var(--fs-foot); color: var(--muted); }
.dtag .vl { font-size: var(--fs-body); font-weight: 600; }
.dtag .un { font-size: var(--fs-foot); font-weight: 400; margin-left: 3px; color: var(--muted); }
.dtag .sub { font-size: var(--fs-foot); }
.dtag.sel { outline: 2px solid var(--ink); outline-offset: 0; background: var(--sel); }
.dtag:focus-visible { outline: 2px solid var(--ink); outline-offset: 1px; }
.dtag.bad { border: 2px solid var(--bad); }
.dtag.bad .vl, .dtag.bad .sub { color: var(--bad); }
.dtag[data-state="comm"] { border-style: dashed; border-width: 2px; }
.dtag.sel[data-state="comm"] { outline-color: var(--comm); }
.extra { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 6px; }
.extra .k { color: var(--muted); font-size: var(--fs-meta); }
.dtag.inline { position: static; }
/* 지시선 덮개(px) — 이름표 아래, 그림 위 */
.leaders { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
.leader-dot { fill: var(--muted); }
.leader-dot.leader-bad { fill: var(--bad); }
/* 목록 보기(그림이 작을 때): 부품 번호 + 그림 아래 이름표 */
.num-c { fill: var(--panel); stroke: var(--ink); stroke-width: 1.5; }
.num-t { fill: var(--ink); text-anchor: middle; font-weight: 600; }
.num-bad .num-c { stroke: var(--bad); stroke-width: 2.5; }
.num-bad .num-t { fill: var(--bad); }
.tag-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 6px; margin-top: 6px; justify-items: start; }
.list-note { margin: 4px 0 0; color: var(--muted); font-size: var(--fs-meta); }
.tag-list .no { display: inline-block; min-width: 1.6em; font-weight: 600; color: var(--ink); }
</style>
