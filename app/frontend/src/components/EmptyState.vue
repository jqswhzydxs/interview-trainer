<script setup lang="ts">
import { BookOpen } from 'lucide-vue-next'
withDefaults(defineProps<{ title?: string; description?: string }>(), {
  title: '这里暂时没有题目',
  description: '',
})
defineEmits<{ reset: [] }>()
</script>
<template>
  <div class="empty-state">
    <BookOpen :size="36" />
    <h2>{{ title }}</h2>
    <p v-if="description">{{ description }}</p>
    <button @click="$emit('reset')">清除筛选</button><slot />
  </div>
</template>
