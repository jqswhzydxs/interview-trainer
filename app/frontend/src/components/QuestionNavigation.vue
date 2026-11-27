<script setup lang="ts">
import { ArrowLeft, ArrowRight, Shuffle } from 'lucide-vue-next'
defineProps<{ index: number; total: number; round: number; mode: string; busy: boolean }>()
defineEmits<{ go: [delta: number] }>()
</script>
<template>
  <div class="question-navigation">
    <button :disabled="busy || index === 0" @click="$emit('go', -1)">
      <ArrowLeft :size="18" />上一题</button
    ><span
      >{{ index + 1 }} <span class="muted">/ {{ total }}</span
      ><small v-if="round">第 {{ round }} 轮</small></span
    ><button
      class="primary"
      :disabled="busy || (mode === 'sequential' && index === total - 1)"
      @click="$emit('go', 1)"
    >
      {{ mode === 'random' ? '再抽一题' : '下一题'
      }}<component :is="mode === 'random' ? Shuffle : ArrowRight" :size="18" />
    </button>
  </div>
</template>
