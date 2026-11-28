<!--
  실행한 SQL 접이식 표시(FMC-F004) — done.sql 이 있을 때만. 기본은 펼침, 머리글을 누르면 접힌다(<details>).
  결과 표(result)는 목업 전용 필드(x_sql_result)다. 실제 응답은 결과를 답 본문에 싣는다(W1-P4-04 nl2sql 설명).
-->
<script setup lang="ts">
defineProps<{ sql: string; result?: { columns: string[]; rows: (string | number)[][] } }>()
</script>

<template>
  <details class="sql" open data-testid="sql-details">
    <summary data-testid="sql-summary">실행한 SQL <span class="muted small">읽기 전용 계정 fmc_ro · 1,000행 상한 · 5초 제한</span></summary>
    <pre data-testid="sql-block">{{ sql }}</pre>
    <div v-if="result" class="sql-result" data-testid="sql-result">
      결과 ({{ result.rows.length }}행):
      <template v-for="(c, i) in result.columns" :key="c">
        <code>{{ c }} = {{ result.rows[0]?.[i] }}</code>
      </template>
    </div>
  </details>
</template>

<style scoped>
.sql { margin-top: 4px; }
.sql summary { cursor: pointer; font-size: var(--fs-cell); font-weight: 600; }
.sql pre { margin: 2px 0 0; padding: 4px 10px; background: var(--bg); color: var(--ink); border-left: 2px solid var(--line); line-height: 1.3; white-space: pre-wrap; }
.sql-result { margin-top: 3px; font-size: var(--fs-cell); }
.sql-result code { font-weight: 600; }
</style>
