<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { DraftData, DraftItem } from '../../imports/types'
import { originLabels, typeLabels } from '../../imports/types'
import MarkdownContent from '../MarkdownContent.vue'
export type EditorSave = {
  fields: Record<string, unknown>
  status: 'pending' | 'accepted' | 'excluded'
  resolution?: { action: 'same' | 'new'; question_uid?: string }
}
const props = defineProps<{ item: DraftItem; busy: boolean; readonly?: boolean; imageScope?: string }>()
const emit = defineEmits<{ save: [payload: EditorSave] }>()
const form = ref<DraftData>(JSON.parse(JSON.stringify(props.item.data)))
const paths = ref('')
const uid = ref('')
watch(
  () => props.item,
  (item) => {
    form.value = JSON.parse(JSON.stringify(item.data))
    paths.value = item.data.directory_paths.map((p) => p.join(' / ')).join('\n')
    // Preselect the only unambiguous identity so accepting stays one click.
    const exact = item.candidates.filter((c) => c.exact_url)
    uid.value =
      item.resolution.question_uid ||
      (exact.length === 1 ? exact[0].question_uid : '') ||
      ''
  },
  { immediate: true },
)
// Only the four fields a reviewer actually needs are editable here. The rest of
// the draft (code blocks, source locations, links) is preserved untouched and
// only sent when it differs, so saving a decision never rewrites the whole item.
const fields = computed(() => {
  const values: Record<string, unknown> = {}
  for (const key of ['title', 'answer', 'module'] as const)
    if (form.value[key] !== props.item.data[key]) values[key] = form.value[key]
  const directories = paths.value
    .split('\n')
    .filter((p) => p.trim())
    .map((p) =>
      p
        .split('/')
        .map((n) => n.trim())
        .filter(Boolean),
    )
  if (JSON.stringify(directories) !== JSON.stringify(props.item.data.directory_paths))
    values.directory_paths = directories
  return values
})
const hasExactUrl = computed(() => props.item.candidates.some((c) => c.exact_url))
const needsIdentity = computed(
  () =>
    props.item.candidates.length > 0 &&
    !uid.value &&
    (hasExactUrl.value || props.item.blockers.includes('重复候选需要人工决定')),
)
function resolution() {
  if (!props.item.candidates.length) return undefined
  return uid.value
    ? { action: 'same' as const, question_uid: uid.value }
    : { action: 'new' as const }
}
function accept() {
  emit('save', { fields: fields.value, status: 'accepted', resolution: resolution() })
}
function keep() {
  emit('save', { fields: fields.value, status: 'pending', resolution: resolution() })
}
</script>
<template>
  <section class="import-editor" aria-label="题目草稿编辑">
    <p class="import-editor-meta">
      <span>{{ typeLabels[item.data.type] }}</span>
      <span>置信度 {{ Math.round(item.data.confidence * 100) }}%</span>
      <span>{{ item.status }}</span>
      <span v-if="item.data.module">{{ item.data.module }}</span>
    </p>
    <details><summary>预览答案与图片</summary><MarkdownContent :content="form.answer || '暂无答案'" :image-scope="imageScope" /></details>
    <details v-if="item.data.source_excerpt"><summary>原文渲染预览</summary><MarkdownContent :content="item.data.source_excerpt" :image-scope="imageScope" /></details>
    <fieldset :disabled="busy || readonly">
      <ul v-if="item.blockers.length" class="import-warnings" aria-label="待处理项">
        <li v-for="issue in item.blockers" :key="issue">{{ issue }}</li>
      </ul>
      <label
        >题目名称
        <small :class="'origin-' + item.data.field_sources.title">{{
          originLabels[item.data.field_sources.title || 'missing']
        }}</small>
        <input v-model="form.title" aria-label="题目名称" />
      </label>
      <label
        >解答
        <small :class="'origin-' + item.data.field_sources.answer">{{
          originLabels[item.data.field_sources.answer || 'missing']
        }}</small>
        <textarea v-model="form.answer" aria-label="解答" rows="8" placeholder="原文未提供" />
      </label>
      <label
        >模块
        <small :class="'origin-' + item.data.field_sources.module">{{
          originLabels[item.data.field_sources.module || 'missing']
        }}</small>
        <input v-model="form.module" aria-label="模块" />
      </label>
      <label
        >展示目录（每行一个路径，用 / 分隔）
        <textarea v-model="paths" aria-label="展示目录" rows="3" />
      </label>
      <details v-if="item.data.source_excerpt">
        <summary>
          原文片段 · 第 {{ item.data.source_start_line }}–{{ item.data.source_end_line }} 行
        </summary>
        <pre class="import-excerpt">{{ item.data.source_excerpt }}</pre>
      </details>
      <ul v-if="item.data.warnings.length" class="import-warnings">
        <li v-for="warning in item.data.warnings" :key="warning">{{ warning }}</li>
      </ul>
      <section v-if="item.candidates.length" class="import-candidates" aria-label="重复题候选">
        <label
          >这道题是否已存在？
          <select v-model="uid" aria-label="重复候选">
            <option value="">作为新题导入</option>
            <option v-for="candidate in item.candidates" :key="candidate.question_uid" :value="candidate.question_uid">
              {{ candidate.title }} ·
              {{ candidate.exact_url ? '相同原题 URL' : `相似度 ${candidate.score}` }}
            </option>
          </select>
        </label>
        <p v-if="hasExactUrl" class="muted">
          检测到相同原题 URL，必须合并到该题，不能作为新题导入。
        </p>
      </section>
      <div class="import-actions">
        <button
          type="button"
          class="primary"
          :disabled="needsIdentity"
          title="需要先选择这道题对应的已有题目"
          @click="accept"
        >
          确认并接受
        </button>
        <button type="button" @click="keep">仅保存草稿</button>
        <button type="button" @click="emit('save', { fields: {}, status: 'excluded' })">
          排除该题
        </button>
      </div>
      <p v-if="needsIdentity" class="muted">请先在上方选择这道题对应的已有题目。</p>
    </fieldset>
  </section>
</template>
