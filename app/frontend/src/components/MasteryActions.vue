<script setup lang="ts">
import { Bookmark, Check } from 'lucide-vue-next'
defineProps<{ status: string; busy: boolean }>()
defineEmits<{ change: [action: string] }>()
</script>
<template>
  <div class="mastery-actions" aria-label="掌握程度">
    <button
      :disabled="busy"
      :aria-pressed="status === 'weak'"
      @click="$emit('change', status === 'weak' ? 'clear' : 'weak')"
    >
      <Bookmark :size="17" />待巩固</button
    ><button
      :disabled="busy"
      :aria-pressed="status === 'mastered'"
      @click="$emit('change', status === 'mastered' ? 'clear' : 'mastered')"
    >
      <Check :size="18" />已掌握
    </button>
  </div>
</template>
