<script setup lang="ts">
import { FileText } from 'lucide-vue-next'
import MarkdownContent from './MarkdownContent.vue'
import type { Source } from '../types'
defineProps<{ sources: Source[]; selected: number }>()
defineEmits<{ select: [index: number] }>()
</script>
<template>
  <details class="source-panel">
    <summary>
      <FileText :size="16" />查看来源
    </summary>
    <article v-for="(source, i) in sources" :key="source.id" class="source-entry">
      <button :aria-pressed="selected === i" @click="$emit('select', i)">
        {{ source.file }} · L{{ source.start_line }}–{{ source.end_line }}
      </button>
      <p>{{ source.section_path }}</p>
      <p v-if="source.verification === 'snapshot_only'" class="coverage">
        当前原文无法定位。以下内容与行号来自旧题库快照。 最后成功定位版本：{{
          source.last_located_version || '旧页面快照（无成功重定位记录）'
        }}。 快照来源版本：{{ source.snapshot_version || source.version_id }}。
      </p>
      <details>
        <summary>查看原文片段</summary>
        <MarkdownContent :content="source.raw_markdown" :image-scope="'source:' + source.id" />
      </details>
      <small>版本 {{ source.version_id }} · SHA256 {{ source.content_hash.slice(0, 12) }}</small>
    </article>
  </details>
</template>
