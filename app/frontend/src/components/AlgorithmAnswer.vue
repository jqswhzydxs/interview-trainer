<script setup lang="ts">
import type { DraftData } from '../imports/types'
import { originLabels } from '../imports/types'
import { safeExternalUrl } from '../utils/links'
import MarkdownContent from './MarkdownContent.vue'
defineProps<{ details: Partial<DraftData>; show: boolean; busy: boolean; imageScope?: string }>()
defineEmits<{ toggle: [] }>()
function origin(value: string | undefined, reviewed?: boolean) {
  return value === 'ai_generated' && reviewed ? 'AI 生成 · 已审核' : originLabels[value || 'missing']
}
</script>
<template>
  <section class="answer-viewer algorithm-answer">
    <div class="import-actions">
      <a
        v-if="safeExternalUrl(details.solution_url)"
        :href="safeExternalUrl(details.solution_url)"
        target="_blank"
        rel="noopener noreferrer"
        >题解入口</a
      ><a
        v-if="safeExternalUrl(details.video_url)"
        :href="safeExternalUrl(details.video_url)"
        target="_blank"
        rel="noopener noreferrer"
        >视频入口</a
      >
    </div>
    <button class="answer-toggle" :disabled="busy" :aria-expanded="show" @click="$emit('toggle')">
      {{ show ? '收起思路与代码' : '展开思路、复杂度与代码' }}
    </button>
    <div v-if="show" class="answer-content">
      <h3>
        解题思路 <small>{{ origin(details.field_sources?.approach, details.generated_reviewed) }}</small>
      </h3>
      <MarkdownContent v-if="details.approach" :content="details.approach" :image-scope="imageScope" />
      <p v-else>原文未提供</p>
      <h3>
        复杂度分析 <small>{{ origin(details.field_sources?.complexity, details.generated_reviewed) }}</small>
      </h3>
      <MarkdownContent v-if="details.complexity" :content="details.complexity" :image-scope="imageScope" />
      <p v-else>原文未提供</p>
      <section v-for="(code, index) in details.codes" :key="index" class="algorithm-code">
        <h4>{{ code.language }} · {{ origin(code.source, details.generated_reviewed) }}</h4>
        <pre><code :class="'language-' + code.language">{{ code.content }}</code></pre>
      </section>
      <p v-if="!details.codes?.length">代码：原文未提供</p>
      <MarkdownContent v-if="details.notes" :content="details.notes" :image-scope="imageScope" />
    </div>
  </section>
</template>
