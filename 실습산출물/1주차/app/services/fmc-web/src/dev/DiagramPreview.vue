<!--
  장비 그림 미리보기(개발용 하네스, 라우터에 연결하지 않음) — W1-P3-06 F 캡처용.
  ?w=828(패널 폭) ?state=normal  DEP 정상 / anomaly  EQP-05 A06 OES 창 오염(N 367 하락) / down  LINK 끊김(마지막 값)
  ?step=PURGE 처럼 단계를 바꿀 수 있다. 값은 fmc-simulator config/live.yaml DEP 기준값.
-->
<script setup lang="ts">
import { ref } from 'vue'
import EquipmentDiagram from '@/components/EquipmentDiagram.vue'
import type { DiagramEquipmentState, DiagramSensor } from '@/components/diagram/layout'

const q = new URLSearchParams(location.search)
const mode = (q.get('state') ?? 'normal') as 'normal' | 'anomaly' | 'down'
const step = q.get('step') ?? 'DEP'
const panelW = Number(q.get('w') ?? 828) // 패널 폭(안쪽 그림 = 폭 − 28px)

const base: Omit<DiagramSensor, 'state'>[] = [
  { svid: 1004, sensor_name: 'HTR_PV', unit: 'degC', value: 350.02, expected: 350.0 },
  { svid: 1010, sensor_name: 'HTR_OUT', unit: 'pct', value: 41.6, expected: 41.6 },
  { svid: 1001, sensor_name: 'HF_VRMS', unit: 'V', value: 253.4, expected: 253.3 },
  { svid: 1012, sensor_name: 'HF_LOAD', unit: 'pct', value: 45.5, expected: 45.4 },
  { svid: 1013, sensor_name: 'HF_TUNE', unit: 'pct', value: 54.7, expected: 54.7 },
  { svid: 1006, sensor_name: 'RF_REF_POWER', unit: 'W', value: 5.1, expected: 5.0 },
  { svid: 1003, sensor_name: 'CHAMBER_PRESSURE', unit: 'Torr', value: 2.70, expected: 2.7 },
  { svid: 1011, sensor_name: 'APC_POS', unit: 'pct', value: 30.5, expected: 30.4 },
  { svid: 9701, sensor_name: 'SPOES_N367', unit: 'count', value: 80.3, expected: 80.0 },
  { svid: 2001, sensor_name: 'NH3_FLOW', unit: 'sccm', value: 80.1, expected: 80.0 },
  { svid: 2002, sensor_name: 'SIH4_FLOW', unit: 'sccm', value: 50.0, expected: 50.0 },
]
const sensors: DiagramSensor[] = base.map((s) => {
  if (mode === 'anomaly' && s.svid === 9701) return { ...s, value: 74.6, state: 'anomaly' }
  if (mode === 'down') return { ...s, state: 'missing' }
  return { ...s, state: 'normal' }
})
const eqState: DiagramEquipmentState = mode === 'anomaly' ? 'anomaly' : mode === 'down' ? 'down' : 'normal'
const selected = ref<number | null>(mode === 'anomaly' ? 9701 : null)
const last = ref('')
</script>

<template>
  <main class="pv">
    <h2>장비 그림 미리보기 · EQP-05 · {{ mode }}</h2>
    <div class="panel" :style="{ width: `${panelW}px` }">
      <EquipmentDiagram
        :sensors="sensors"
        :step-id="step"
        :equipment-state="eqState"
        :selected-svid="selected"
        equipment-id="EQP-05"
        @select="(s) => { selected = s; last = String(s) }"
      />
    </div>
    <p class="small muted" data-testid="preview-last">선택 SVID: {{ last || '없음' }}</p>
  </main>
</template>

<style scoped>
.pv { padding: 16px; }
</style>
