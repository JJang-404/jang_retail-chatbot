<!-- [기본 크기로] — 그 화면의 칸 크기(분할선으로 바꾼 값)를 모두 기본값으로(W1-P3-06 S). prefix = useSizes 접두어 -->
<script setup lang="ts">
import { resetSizes } from '@/composables/useResize'

defineProps<{ prefix: string }>()
</script>

<template>
  <button type="button" class="reset-sizes" data-testid="reset-sizes" title="이 화면에서 끌어 바꾼 칸 크기를 모두 기본값으로" @click="resetSizes(prefix)">기본 크기로</button>
</template>

<style scoped>
.reset-sizes { padding: 2px 10px; font-size: var(--fs-cell); }
</style>
