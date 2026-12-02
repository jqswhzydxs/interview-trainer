<script setup lang="ts">
import type { KnowledgeSource } from '../../knowledge/types'
defineProps<{ sources: KnowledgeSource[] }>()
function display(value: unknown) { return typeof value === 'string' ? value : JSON.stringify(value, null, 2) }
</script>
<template>
  <div class="knowledge-sources">
    <p v-if="!sources.length" class="muted">无独立来源；请核对端点继承证据。</p>
    <details v-for="(source, index) in sources" :key="index" open>
      <summary>来源 {{ index + 1 }} · {{ source.kind }}</summary>
      <dl>
        <template v-for="(value, key) in source" :key="key">
          <dt v-if="key !== 'kind'">{{ key }}</dt><dd v-if="key !== 'kind'"><pre>{{ display(value) }}</pre></dd>
        </template>
      </dl>
    </details>
  </div>
</template>
