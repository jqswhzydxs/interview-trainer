<script setup lang="ts">
import type { Topic } from '../types'
defineProps<{ topics: Topic[] }>()
</script>
<template>
  <details v-if="topics.length" class="relation-panel">
    <summary>
      简历与项目关联 <span>{{ topics.length }} 个知识点</span>
    </summary>
    <article v-for="topic in topics" :key="topic.id">
      <h3>
        {{ topic.id }} {{ topic.name }} <span class="badge">{{ topic.relation }}</span>
      </h3>
      <p>{{ topic.evidence }}</p>
      <span v-if="topic.status === '部分覆盖'" class="coverage"
        >部分覆盖，不能代替完整项目实现说明</span
      >
      <div v-for="p in topic.projects" :key="p.project + p.line" class="project-evidence">
        <strong>{{ p.project }}</strong>
        <p>{{ p.evidence }}</p>
        <small>{{ p.file }} · L{{ p.line }}</small>
      </div>
    </article>
  </details>
</template>
