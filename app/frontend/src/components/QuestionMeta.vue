<script setup lang="ts">
defineProps<{ frequency: string; module: string; viewed: boolean; status: string }>()
const frequencies: Record<string, string> = {
  high: '高频',
  mid: '中频',
  low: '低频',
  unrated: '未分级',
}
</script>
<template>
  <div class="question-meta">
    <span v-if="frequency !== 'unrated'" class="badge frequency" :class="frequency">{{ frequencies[frequency] }}</span
    ><span v-if="module" class="badge">{{ module }}</span
    ><span class="meta-state">{{
      status === 'mastered'
        ? '已掌握'
        : status === 'weak'
          ? '待巩固'
          : viewed
            ? '已查看答案'
            : '尚未查看答案'
    }}</span>
  </div>
</template>
