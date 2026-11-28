<!--
  웨이퍼 trace 그래프(SCR-01 작은 그래프, SCR-05 큰 그래프) — Step 구간(번갈아 연회색) + 남긴 값 선.
  원본 보기(FMC-F010-AC4): 제외 점 = 회색 ×, 보간(보정) 점 = 빈 네모. 마우스를 올리면 사유(SVG title).
  색은 쓰지 않는다(제외·보정은 비정상이 아니라 전처리 결과) — 모양으로 구분.
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Trace } from '@/api/types'
import { traceModel } from '@/charts/model'
import { useWidth } from '@/composables/useWidth'

/** markers: 제외(×)·보정(□) 점 표시 — 원본 보기에서만(전처리 보기는 남긴 값 선만) */
const props = withDefaults(defineProps<{ trace: Trace; height?: number; title?: string; markers?: boolean }>(), { height: 200, title: '', markers: false })
const wrap = ref<HTMLElement | null>(null)
const width = useWidth(wrap, 640)
const m = computed(() => traceModel(props.trace, { w: width.value, h: props.height }, { markers: props.markers }))
const label = computed(() => `${props.title} trace: 남김 ${m.value.counts.kept}, 제외 ${m.value.counts.excluded}, 보간 ${m.value.counts.filled}`)
</script>

<template>
  <div ref="wrap" class="chart-wrap">
    <svg class="chart" :width="width" :height="height" :viewBox="`0 0 ${width} ${height}`" role="img" :aria-label="label" data-testid="trace-chart"
      :data-kept="m.counts.kept" :data-excluded="m.counts.excluded" :data-filled="m.counts.filled">
      <title>{{ label }}</title>
      <g v-for="s in m.steps" :key="s.label">
        <rect class="step" :class="{ odd: s.odd }" :x="s.x" :y="m.plot.y0" :width="Math.max(0, s.w)" :height="m.plot.y1 - m.plot.y0" />
        <text v-if="s.w >= s.label.length * 9 + 8" class="step-lab" :x="s.x + 4" :y="m.plot.y0 + 14">{{ s.label }}</text>
        <title>{{ s.label }}</title>
      </g>
      <line v-for="t in m.yTicks" :key="'g' + t.label" class="grid" :x1="m.plot.x0" :x2="m.plot.x1" :y1="t.pos" :y2="t.pos" />
      <line class="axis" :x1="m.plot.x0" :x2="m.plot.x0" :y1="m.plot.y0" :y2="m.plot.y1" />
      <line class="axis" :x1="m.plot.x0" :x2="m.plot.x1" :y1="m.plot.y1" :y2="m.plot.y1" />
      <text v-for="t in m.yTicks" :key="'y' + t.label" class="tick" :x="m.plot.x0 - 6" :y="t.pos + 4" text-anchor="end">{{ t.label }}</text>
      <text v-for="t in m.xTicks" :key="'x' + t.label" class="tick" :x="t.pos" :y="m.plot.y1 + 18" text-anchor="middle">{{ t.label }}</text>
      <path class="series" :d="m.line" />
      <path v-for="(p, i) in m.excluded" :key="'e' + i" class="excl" :d="`M${p.x - 4},${p.y - 4}L${p.x + 4},${p.y + 4}M${p.x - 4},${p.y + 4}L${p.x + 4},${p.y - 4}`" data-testid="trace-excluded"><title>{{ p.title }}</title></path>
      <rect v-for="(p, i) in m.filled" :key="'f' + i" class="fill" :x="p.x - 4" :y="p.y - 4" width="8" height="8" data-testid="trace-filled"><title>{{ p.title }}</title></rect>
    </svg>
  </div>
</template>

<style src="./charts.css"></style>
