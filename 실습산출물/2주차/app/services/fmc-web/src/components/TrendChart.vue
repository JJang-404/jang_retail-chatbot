<!--
  센서 추세 그래프(SCR-01, FMC-F008-AC4) — 웨이퍼 요약값(점·선) + 점별 기대값(점선) + 점별 ±3σ 띠(연회색, 세정 후 매수 톱니를 따라 휨) + 이탈 점(적색, 서버 flagged) + 정상 구간 겹쳐 보기(회색 점선).
  점을 누르면 그 웨이퍼를 고른다(pick → 아래 trace 그래프). 좌표 계산은 charts/model.ts(trendModel).
  W1-P3-06 S: ±3σ 값 글자는 그래프 오른쪽 바깥 여백(LIMIT_GUTTER)에 — 최근 점(이탈 점)이 글자를 가리지 않게.
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Trend, TrendPoint } from '@/api/types'
import { fmtNum, trendModel } from '@/charts/model'
import { useWidth } from '@/composables/useWidth'

const props = withDefaults(defineProps<{ trend: Trend; overlay?: TrendPoint[]; height?: number; selectedWafer?: string; ruleLabel?: (r: string | null) => string }>(), {
  overlay: () => [],
  height: 260,
  selectedWafer: '',
  ruleLabel: (r: string | null) => r ?? '',
})
const emit = defineEmits<{ pick: [waferId: string] }>()
const wrap = ref<HTMLElement | null>(null)
const width = useWidth(wrap, 720)
/** ±3σ 글자 자리(px) — '+3σ 40.33'(13px)이 들어가는 폭 */
const LIMIT_GUTTER = 84
const m = computed(() => trendModel(props.trend, { w: width.value, h: props.height, right: LIMIT_GUTTER }, props.overlay, props.ruleLabel))
const label = computed(() => {
  const l = m.value.last
  return `${props.trend.sensor_name} 웨이퍼 ${props.trend.stat} 추세 ${m.value.points.length}매, 기대값 ${l ? fmtNum(l.expected) : '—'} ${props.trend.unit}, ±3σ ${l ? `${fmtNum(l.lcl)}~${fmtNum(l.ucl)}` : '—'}, 이탈 ${m.value.flagged}매`
})
</script>

<template>
  <div ref="wrap" class="chart-wrap">
    <svg class="chart" :width="width" :height="height" :viewBox="`0 0 ${width} ${height}`" role="img" :aria-label="label" data-testid="trend-chart" :data-flagged="m.flagged">
      <title>{{ label }}</title>
      <line v-for="t in m.yTicks" :key="'g' + t.label" class="grid" :x1="m.plot.x0" :x2="m.plot.x1" :y1="t.pos" :y2="t.pos" />
      <path class="band" :d="m.band" data-testid="trend-band" />
      <path class="limit" :d="m.ucl" />
      <path class="limit" :d="m.lcl" />
      <path class="mean" :d="m.expected" data-testid="trend-mean" />
      <template v-if="m.last">
        <text class="ylab" :x="m.plot.x1 + 6" :y="m.uclY + 4" text-anchor="start">+3σ {{ fmtNum(m.last.ucl) }}</text>
        <text class="ylab" :x="m.plot.x1 + 6" :y="Math.max(m.lclY + 4, m.uclY + 20)" text-anchor="start">−3σ {{ fmtNum(m.last.lcl) }}</text>
      </template>
      <line class="axis" :x1="m.plot.x0" :x2="m.plot.x0" :y1="m.plot.y0" :y2="m.plot.y1" />
      <line class="axis" :x1="m.plot.x0" :x2="m.plot.x1" :y1="m.plot.y1" :y2="m.plot.y1" />
      <text v-for="t in m.yTicks" :key="'y' + t.label" class="tick" :x="m.plot.x0 - 6" :y="t.pos + 4" text-anchor="end">{{ t.label }}</text>
      <text v-for="t in m.xTicks" :key="'x' + t.pos" class="tick" :x="t.pos" :y="m.plot.y1 + 18" text-anchor="middle">{{ t.label }}</text>
      <path v-if="m.overlay" class="overlay" :d="m.overlay" data-testid="trend-overlay" />
      <path class="series" :d="m.line" />
      <g v-for="p in m.points" :key="p.wafer_id">
        <circle v-if="p.flagged" class="flag" :cx="p.x" :cy="p.y" r="5" data-testid="trend-flag"><title>{{ p.title }}</title></circle>
        <circle v-else class="pt" :cx="p.x" :cy="p.y" r="2.5"><title>{{ p.title }}</title></circle>
        <circle v-if="p.wafer_id === selectedWafer" class="pt sel" :cx="p.x" :cy="p.y" r="8" />
        <circle class="hit" :cx="p.x" :cy="p.y" r="9" @click="emit('pick', p.wafer_id)"><title>{{ p.title }}</title></circle>
      </g>
    </svg>
  </div>
</template>

<style src="./charts.css"></style>
