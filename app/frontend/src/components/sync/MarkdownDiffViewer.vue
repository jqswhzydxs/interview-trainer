<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ diff: string; before?: string; after?: string }>()
const lines = computed(() => props.diff.split('\n'))
</script>
<template>
  <div class="sync-diff" tabindex="0" role="region" aria-label="Markdown 行级差异">
    <pre
      v-if="diff"
    ><code><span v-for="(line, i) in lines" :key="i" :class="line.startsWith('+') ? 'diff-added' : line.startsWith('-') ? 'diff-removed' : ''">{{ line }}{{ '\n' }}</span></code></pre>
    <div v-else class="sync-before-after">
      <section>
        <strong>修改前</strong>
        <pre>{{ before || '（无）' }}</pre>
      </section>
      <section>
        <strong>修改后</strong>
        <pre>{{ after || '（无）' }}</pre>
      </section>
    </div>
  </div>
</template>
