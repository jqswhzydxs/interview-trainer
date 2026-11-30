<script setup lang="ts">
import SegmentedControl from './SegmentedControl.vue'

defineProps<{ mode: 'sequential' | 'random' }>()
defineEmits<{ change: [value: 'sequential' | 'random'] }>()
</script>
<template>
  <SegmentedControl
    :model-value="mode"
    label="学习模式"
    :options="[
      { value: 'sequential', label: '顺序学习' },
      { value: 'random', label: '随机抽题' },
    ]"
    @update:model-value="$emit('change', $event)"
  />
</template>
