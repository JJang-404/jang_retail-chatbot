<!--
  시연 줄(모든 화면 위, W1-P3-06 §4·Q) — 장비 고르기 + 체크 박스 8개(값 이상 A05~A08 · 경로 LINK·장비 PC·수집기·지연) + [정상으로] [전체 정상으로].
  체크 = 그 장비에 그 종류 주입, 해제 = 그 주입 하나만 해제. 체크 상태는 /demo/state(주입 목록)를 따른다 — 여러 종류가 함께 걸린다.
  실제: POST /api/demo/inject {equipment_id, kind} · POST /api/demo/clear {equipment_id, kind?} (fmc-live 8090, 로컬 전용) → 15초 안 화면 반영(FMC-F008-AC5).
  목업: 브라우저 안 시뮬레이터(값 이상은 주입 뒤 웨이퍼마다 서서히, 끊김은 90초 전부터 조용함 — 시간 압축).
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { apiMode } from '@/api'
import type { InjectKind } from '@/api/types'
import { INJECT_KINDS, useMonitorStore } from '@/stores/monitor'
import { hhmm } from '@/charts/model'
import { POLL_MS } from '@/config'

const mon = useMonitorStore()
const eq = ref('EQP-05')
const ids = computed(() => (mon.equipment.length ? mon.equipment.map((e) => e.equipment_id) : Array.from({ length: 8 }, (_, i) => `EQP-0${i + 1}`)))
const injected = computed(() => mon.demo?.injected ?? [])
const kindLabel = (k: string) => INJECT_KINDS.find((x) => x.id === k)?.label ?? k
const GROUPS = [
  { id: '값 이상', title: '값 이상' },
  { id: '경로', title: '수집 경로' },
] as const
/** 고른 장비에 지금 걸린 종류(= 체크 상태) */
const onKinds = computed(() => new Set(injected.value.filter((x) => x.equipment_id === eq.value).map((x) => x.kind)))
const eqInjected = computed(() => onKinds.value.size)

async function toggle(kind: InjectKind, ev: Event) {
  const box = ev.target as HTMLInputElement
  if (box.checked) await mon.inject(eq.value, kind)
  else await mon.clear(eq.value, kind)
  // 요청이 실패하면 체크 표시를 서버 상태로 되돌린다(바인딩 값이 안 바뀌면 화면이 다시 그려지지 않음)
  box.checked = onKinds.value.has(kind)
}

/** 끊김 해제 뒤 재전송(스풀) — 주입이 없을 때, 최근 10분 안 1건만 보인다(W1-P3-06 N) */
const flush = computed(() => {
  const f = mon.demo?.last_flush
  if (!f || injected.value.length || !(Date.now() - Date.parse(f.at) < 600_000)) return null
  return `재전송 ${f.equipment_id} ${f.count.toLocaleString()}건 · ${hhmm(f.at, true)} · 최대 ${Math.round(f.max_delay_s)}초 늦게 도착`
})
</script>

<template>
  <div class="demo" data-testid="demo-bar">
    <span class="label-box">시연</span>
    <label class="eq">장비
      <select v-model="eq" data-testid="demo-equipment">
        <option v-for="id in ids" :key="id" :value="id">{{ id }}</option>
      </select>
    </label>
    <fieldset v-for="g in GROUPS" :key="g.id" class="kinds" :data-testid="`demo-group-${g.id === '경로' ? 'path' : 'value'}`">
      <legend>{{ g.title }}</legend>
      <label v-for="k in INJECT_KINDS.filter((x) => x.group === g.id)" :key="k.id" class="kind">
        <input
          type="checkbox"
          :checked="onKinds.has(k.id)"
          :disabled="mon.busy"
          :data-testid="`demo-kind-${k.id}`"
          @change="toggle(k.id, $event)"
        />
        {{ k.label }}
      </label>
    </fieldset>
    <button data-testid="demo-clear" :disabled="mon.busy || !eqInjected" @click="mon.clear(eq)">정상으로({{ eq }})</button>
    <button v-if="injected.length" data-testid="demo-clear-all" :disabled="mon.busy" @click="mon.clear()">전체 정상으로</button>
    <span class="muted small note">{{ apiMode === 'mock' ? '목업 시뮬레이터 · 값 이상은 주입 뒤 웨이퍼마다 서서히(15초/매)' : `fmc-live 8090 · 웨이퍼 15초/매 · 화면 ${POLL_MS / 1000}초마다 조회` }}</span>
    <div class="now small" data-testid="demo-injected">
      <template v-if="injected.length">
        <span class="lab">주입 중 {{ injected.length }}건:</span>
        <span v-for="x in injected" :key="x.equipment_id + x.kind" class="inj" data-testid="demo-injected-item">{{ x.equipment_id }} {{ kindLabel(x.kind) }}({{ hhmm(x.since, true) }}부터)</span>
      </template>
      <template v-else>주입 없음 · 8대 정상 운전</template>
    </div>
    <span v-if="flush" class="small" data-testid="demo-flush" title="끊긴 동안 장비 PC에 쌓아 둔 데이터를 복구 뒤 다시 보낸 기록(fmc-live)">{{ flush }}</span>
    <span v-if="mon.demoError" class="err small" data-testid="demo-error">시연 요청 실패: {{ mon.demoError }}</span>
  </div>
</template>

<style scoped>
.demo { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; padding: 6px 16px; border-bottom: 1px solid var(--line); }
.demo label { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
.kinds { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; margin: 0; padding: 0 8px; border: 1px solid var(--line-soft); }
.kinds legend { padding: 0 4px; font-size: var(--fs-meta); color: var(--muted); }
.kind input { width: 18px; height: 18px; margin: 0; }
.kind input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
/* 주입 목록: 자르지 않고 줄바꿈 */
.now { flex: 1 1 100%; display: flex; flex-wrap: wrap; gap: 0 4px; }
.now .lab { font-weight: 600; }
.inj + .inj::before { content: '· '; }
.err { color: var(--bad); }
.note { margin-left: auto; }
</style>
