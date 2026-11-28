<!--
  SQL 결과 그래프(SCR-05) — 숫자 열마다 작은 그래프 1칸(최대 4칸). 시각 열(…_ts·…_at·time·date, ISO 값)이 있으면 시간 축, 없으면 행 순서.
  색 대신 칸을 나눠 열을 구분한다(진회색 선 하나씩). 모델: charts/model.ts resultSeries·seriesModel.
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ResultSeries } from '@/charts/model'
import { seriesModel } from '@/charts/model'
import { useWidth } from '@/composables/useWidth'

const props = defineProps<{ rs: ResultSeries }>()
const wrap = ref<HTMLElement | null>(null)
const width = useWidth(wrap, 640)
const cols = computed(() => Math.min(props.rs.series.length, 2))
const cellW = computed(() => Math.floor((width.value - (cols.value - 1) * 12) / cols.value))
const models = computed(() => props.rs.series.map((_, i) => seriesModel(props.rs, i, { w: cellW.value, h: 170 })))
</script>

<template>
  <div ref="wrap" class="rc" :style="{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }" data-testid="sql-chart" :data-x-kind="rs.x.kind">
    <figure v-for="m in models" :key="m.name" class="cell">
      <figcaption><strong>{{ m.name }}</strong> <span class="muted small">x = {{ rs.x.kind === 'time' ? `${rs.x.name}(시각)` : '행 순서' }}</span></figcaption>
      <svg class="chart" :width="cellW" height="170" :viewBox="`0 0 ${cellW} 170`" role="img" :aria-label="`${m.name} 그래프, ${m.points.length}점`" data-testid="sql-chart-cell">
        <line v-for="t in m.yTicks" :key="'g' + t.label" class="grid" :x1="m.plot.x0" :x2="m.plot.x1" :y1="t.pos" :y2="t.pos" />
        <line class="axis" :x1="m.plot.x0" :x2="m.plot.x0" :y1="m.plot.y0" :y2="m.plot.y1" />
        <line class="axis" :x1="m.plot.x0" :x2="m.plot.x1" :y1="m.plot.y1" :y2="m.plot.y1" />
        <text v-for="t in m.yTicks" :key="'y' + t.label" class="tick" :x="m.plot.x0 - 6" :y="t.pos + 4" text-anchor="end">{{ t.label }}</text>
        <text v-for="t in m.xTicks" :key="'x' + t.pos" class="tick" :x="t.pos" :y="m.plot.y1 + 18" text-anchor="middle">{{ t.label }}</text>
        <path class="series" :d="m.line" />
        <circle v-for="(p, i) in m.points" :key="i" class="pt" :cx="p.x" :cy="p.y" r="2.5"><title>{{ p.title }}</title></circle>
      </svg>
    </figure>
  </div>
</template>

<style src="./charts.css"></style>
<style scoped>
.rc { display: grid; gap: 12px; }
.cell { margin: 0; min-width: 0; }
.cell figcaption { font-size: var(--fs-cell); }
</style>
