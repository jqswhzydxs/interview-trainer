<script setup lang="ts">
import { BookOpen, ChevronDown } from 'lucide-vue-next'
import MarkdownContent from './MarkdownContent.vue'
import type { Source } from '../types'
defineProps<{ show: boolean; source: Source | undefined; busy: boolean }>()
defineEmits<{ toggle: [] }>()
</script>
<template>
  <section class="answer-viewer">
    <button
      class="answer-toggle"
      :aria-expanded="show"
      aria-controls="full-answer"
      :disabled="busy"
      @click="$emit('toggle')"
    >
      <BookOpen :size="18" /><span>{{ show ? '收起参考答案' : '查看完整参考答案' }}</span
      ><ChevronDown :size="18" :class="{ rotated: show }" />
    </button>
    <div v-if="show" id="full-answer" class="answer-content">
      <MarkdownContent v-if="source?.markdown" :content="source.markdown" :image-scope="'source:' + source.id" />
      <p v-else class="missing-answer">{{ source?.missing || '原文未提供独立答案。' }}</p>
    </div>
  </section>
</template>
