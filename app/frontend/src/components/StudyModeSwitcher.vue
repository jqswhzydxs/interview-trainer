<script setup lang="ts">
defineProps<{ mode: 'sequential' | 'random' }>()
defineEmits<{ change: [value: 'sequential' | 'random'] }>()
</script>
<template>
  <div class="segmented" aria-label="学习模式">
    <button :aria-pressed="mode === 'sequential'" @click="$emit('change', 'sequential')">
      顺序学习</button
    ><button :aria-pressed="mode === 'random'" @click="$emit('change', 'random')">随机抽题</button>
  </div>
</template>
