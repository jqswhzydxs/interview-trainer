<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../api/client'
import { readResume } from '../resume/upload'
import type { DirectoryOption, QuestionImport, QuestionImportSummary, ResumeDetail } from '../resume/types'
import MarkdownContent from './MarkdownContent.vue'
import ZipImport from './ZipImport.vue'
import ImageStatus from './ImageStatus.vue'

const props = defineProps<{ current: ResumeDetail | null; directories: DirectoryOption[] }>()
const emit = defineEmits<{ close: []; imported: [detail: ResumeDetail] }>()
const target = ref(props.current?.id || '')
const fileInput = ref<HTMLInputElement>()
const history = ref<QuestionImportSummary[]>([])
const run = ref<QuestionImport | null>(null)
const edits = ref<{ id: string; selected: boolean; title: string; answer: string; directory_id: string }[]>([])
const busy = ref(false), error = ref(''), pollError = ref('')
let timer: ReturnType<typeof setTimeout> | undefined, disposed = false, version = 0
const selected = computed(() => edits.value.filter(item => item.selected))
const canConfirm = computed(() => selected.value.length > 0 && selected.value.every(item => item.title.trim()))
const labels: Record<string, string> = { parsing: '识别中', ready: '待核对', failed: '识别失败', needs_ai_config: '等待模型配置', imported: '已导入' }

function canLeave() {
  return !busy.value && (run.value?.status !== 'ready' || window.confirm('离开题目核对？识别草稿会保留，当前未导入的编辑将被放弃。'))
}
defineExpose({ canLeave })
function close() { if (canLeave()) emit('close') }
async function work(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await action() } catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}
async function loadHistory() {
  const serial = ++version
  try {
    const data = await api<QuestionImportSummary[]>('/resume-question-imports' + (target.value ? '?resume_id=' + target.value : ''))
    if (!disposed && serial === version) history.value = data
  } catch (e) { if (!disposed && serial === version) error.value = (e as Error).message }
}
function apply(data: QuestionImport) {
  run.value = data
  if (data.status === 'ready') edits.value = data.items.map(item => ({ id: item.id, selected: true, title: item.title, answer: item.answer, directory_id: '' }))
  schedule()
}
function schedule() {
  clearTimeout(timer)
  if (disposed || run.value?.status !== 'parsing') return
  timer = setTimeout(async () => {
    const id = run.value?.id
    if (!id) return
    try {
      const data = await api<QuestionImport>('/resume-question-imports/' + id)
      if (disposed || run.value?.id !== id) return
      pollError.value = ''
      apply(data)
    } catch (e) { pollError.value = (e as Error).message; schedule() }
  }, 1200)
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement, file = input.files?.[0]
  input.value = ''
  if (!file) return
  await work(async () => {
    const body = await readResume(file)
    apply(await api<QuestionImport>('/resume-question-imports', { ...body, resume_id: target.value || null }))
    await loadHistory()
  })
}
async function open(id: string) {
  await work(async () => apply(await api<QuestionImport>('/resume-question-imports/' + id)))
}
async function retry() {
  await work(async () => apply(await api<QuestionImport>(`/resume-question-imports/${run.value!.id}/retry`, {})))
}
async function discard() {
  if (!window.confirm('丢弃这份识别草稿和上传文件？已导入的题目会保留。')) return
  await work(async () => {
    await api('/resume-question-imports/' + run.value!.id, undefined, 'DELETE')
    reset()
    await loadHistory()
  })
}
function reset() {
  clearTimeout(timer)
  run.value = null
  edits.value = []
  pollError.value = ''
}
function back() {
  if (canLeave()) { reset(); loadHistory() }
}
async function confirm() {
  if (!canConfirm.value) return
  await work(async () => {
    const detail = await api<ResumeDetail>(`/resume-question-imports/${run.value!.id}/confirm`, {
      items: selected.value.map(item => ({ id: item.id, title: item.title.trim(), answer: item.answer, directory_id: item.directory_id || null })),
    })
    emit('imported', detail)
  })
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (run.value?.status === 'ready') { event.preventDefault(); event.returnValue = '' }
}
watch(target, loadHistory)
onMounted(() => { loadHistory(); window.addEventListener('beforeunload', beforeUnload) })
onBeforeUnmount(() => { disposed = true; version++; clearTimeout(timer); window.removeEventListener('beforeunload', beforeUnload) })
</script>

<template>
  <section class="question-import" aria-label="上传简历题并识别答案">
    <div class="import-heading">
      <h3>上传简历题</h3>
      <button :disabled="busy" @click="close">关闭</button>
    </div>
    <p v-if="error" role="alert" class="import-error">{{ error }}</p>
    <ImageStatus v-if="run" :key="run.id" :scope="'resume-import:' + run.id" />
    <template v-if="!run">
      <label for="question-import-target">导入到</label>
      <select id="question-import-target" v-model="target" :disabled="busy">
        <option v-if="current" :value="current.id">当前笔记：{{ current.display_name }}</option>
        <option value="">新建独立题目笔记</option>
      </select>
      <p class="muted">UTF-8 .md · 最大 2 MB · 通过已配置的模型识别</p>
      <button class="primary" :disabled="busy" @click="fileInput?.click()">{{ busy ? '正在上传…' : '选择题目 Markdown 文件' }}</button>
      <input ref="fileInput" class="sr-only" type="file" accept=".md,text/markdown" aria-label="上传简历题 Markdown" :disabled="busy" @change="upload" />
      <ZipImport target="resume" :resume-id="target" :disabled="busy" @created="open" />
      <div v-if="history.length" class="import-history">
        <h4>继续核对 / 导入记录</h4>
        <button v-for="item in history" :key="item.id" :disabled="busy" @click="open(item.id)">{{ item.filename }} · {{ labels[item.status] }}</button>
      </div>
    </template>
    <template v-else>
      <p><strong>{{ run.filename }}</strong> · {{ labels[run.status] }}</p>
      <div v-if="run.status === 'parsing'" role="status" aria-live="polite">
        <p>正在识别题目与答案… {{ run.progress }}%</p>
        <progress :value="run.progress" max="100" aria-label="题目识别进度" />
        <p v-if="pollError" role="alert">状态读取失败，正在重试：{{ pollError }}</p>
      </div>
      <div v-if="run.error" role="alert" class="import-error">{{ run.error }}<button :disabled="busy" @click="retry">重试识别</button></div>
      <template v-if="run.status === 'ready'">
        <p>识别到 {{ edits.length }} 道题，已选 {{ selected.length }} 道</p>
        <div class="import-actions">
          <button :disabled="busy" @click="edits.forEach(item => item.selected = true)">全选</button>
          <button :disabled="busy" @click="edits.forEach(item => item.selected = false)">全不选</button>
          <button class="primary" :disabled="busy || !canConfirm" @click="confirm">{{ busy ? '正在导入…' : `确认导入 ${selected.length} 道题` }}</button>
        </div>
        <article v-for="(item, index) in edits" :key="item.id" class="import-item">
          <label class="import-select"><input v-model="item.selected" type="checkbox" :disabled="busy" />导入第 {{ index + 1 }} 题</label>
          <label :for="`import-title-${item.id}`">题目</label>
          <input :id="`import-title-${item.id}`" v-model="item.title" maxlength="3000" :disabled="busy" />
          <label :for="`import-answer-${item.id}`">答案（Markdown）</label>
          <textarea :id="`import-answer-${item.id}`" v-model="item.answer" rows="6" :disabled="busy" />
          <label v-if="target" :for="`import-directory-${item.id}`">保存目录</label>
          <select v-if="target" :id="`import-directory-${item.id}`" v-model="item.directory_id" :disabled="busy">
            <option value="">按原文章节新建目录</option>
            <option v-for="directory in directories" :key="directory.id" :value="directory.id">{{ directory.path }}</option>
          </select>
          <p v-for="warning in run.items[index]?.warnings" :key="warning" class="import-warning">{{ warning }}</p>
          <details><summary>核对上传原文 · 第 {{ run.items[index]?.source_start_line }}–{{ run.items[index]?.source_end_line }} 行</summary><MarkdownContent :content="run.items[index]?.source_excerpt || ''" :image-scope="'resume-import:' + run.id" /><details><summary>原始 Markdown 文本</summary><pre>{{ run.items[index]?.source_excerpt }}</pre></details></details>
          <details><summary>预览答案</summary><MarkdownContent :content="item.answer || '暂无答案'" :image-scope="'resume-import:' + run!.id" /></details>
        </article>
        <button class="primary" :disabled="busy || !canConfirm" @click="confirm">确认导入 {{ selected.length }} 道题</button>
      </template>
      <p v-if="run.status === 'imported'">此文件已经导入，不会重复添加。</p>
      <div class="import-actions">
        <button :disabled="busy" @click="back">返回上传列表</button>
        <button v-if="run.status !== 'imported'" :disabled="busy" @click="discard">丢弃导入草稿</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.question-import { min-width: 0; padding: 24px; border: 1px solid var(--line); border-radius: 14px; background: var(--paper); overflow-wrap: anywhere; }
.import-heading, .import-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.question-import h3, .question-import h4 { margin: 0 0 8px; }
.question-import label { display: block; margin: 12px 0 6px; }
.question-import input:not([type=checkbox]), .question-import select, .question-import textarea { display: block; width: 100%; box-sizing: border-box; }
.question-import textarea { resize: vertical; padding: 10px 12px; border: 1px solid var(--line); border-radius: 6px; background: var(--paper); color: inherit; }
.import-select { display: flex !important; align-items: center; gap: 8px; font-weight: 600; }
.import-select input { width: 18px; height: 18px; }
.import-item { border-top: 1px solid var(--line); padding: 20px 0; }
.import-item details { margin: 14px 0; }
.import-item pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 14px; background: var(--green-soft); max-height: 320px; overflow-y: auto; }
.import-history { display: grid; gap: 10px; margin-top: 24px; }
.import-history button { text-align: left; overflow-wrap: anywhere; }
.import-error { color: var(--danger, #af2d21); }
.import-warning { color: #8a5200; }
.question-import progress { width: 100%; accent-color: var(--accent); }
@media (max-width: 720px) { .question-import { padding: 16px; } .import-actions button { flex: 1 1 140px; } }
</style>
