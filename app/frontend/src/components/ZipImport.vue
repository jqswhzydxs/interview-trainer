<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '../api/client'
const props = defineProps<{
  target: 'catalog' | 'resume'
  documentId?: string
  resumeId?: string
  allowGeneration?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{ created: [id: string] }>()
type Package = { id: string; markdowns: string[]; imports: Record<string, string> }
const packages = ref<Package[]>([]),
  selected = ref(''),
  markdown = ref(''),
  busy = ref(false),
  error = ref('')
async function refresh() {
  packages.value = await api<Package[]>('/images/packages')
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement,
    file = input.files?.[0]
  input.value = ''
  if (!file) return
  busy.value = true
  error.value = ''
  try {
    if (!file.name.toLowerCase().endsWith('.zip') || file.size > 50 * 1024 * 1024)
      throw new Error('请选择不超过 50 MB 的 ZIP')
    const response = await fetch('/api/images/packages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/zip' },
      body: file,
    })
    if (!response.ok) {
      const data = await response.json()
      throw new Error(data.detail || 'ZIP 上传失败')
    }
    const data = (await response.json()) as Package
    await refresh()
    selected.value = data.id
    markdown.value = ''
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function start() {
  busy.value = true
  error.value = ''
  try {
    const result = await api<{ id: string }>(`/images/packages/${selected.value}/import`, {
      markdown: markdown.value,
      target: props.target,
      document_id: props.documentId || null,
      resume_id: props.resumeId || null,
      allow_generation: !!props.allowGeneration,
    })
    emit('created', result.id)
    await refresh()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(() => {
  refresh().catch(() => {
    error.value = 'ZIP 草稿列表暂不可用'
  })
})
</script>
<template>
  <details class="zip-import">
    <summary>导入 Markdown 与图片 ZIP</summary>
    <p>
      保留文档与图片的相对目录。支持 PNG、JPEG、GIF、WebP；最多 500 项，图片每张 20 MB，总解压量 100
      MB。
    </p>
    <label
      >选择 ZIP（最大 50 MB）<input
        type="file"
        accept=".zip,application/zip"
        :disabled="busy || disabled"
        @change="upload"
    /></label>
    <label v-if="packages.length"
      >继续已上传的 ZIP
      <select v-model="selected" :disabled="busy || disabled" @change="markdown = ''">
        <option value="">选择 ZIP 草稿</option>
        <option v-for="p in packages" :key="p.id" :value="p.id">
          {{ p.id.slice(-8) }} · {{ p.markdowns.length }} 份文档
        </option>
      </select>
    </label>
    <label v-if="selected"
      >选择本次导入的 Markdown
      <select v-model="markdown" :disabled="busy || disabled">
        <option value="">请明确选择一份文档</option>
        <option
          v-for="name in packages.find((p) => p.id === selected)?.markdowns || []"
          :key="name"
          :value="name"
        >
          {{ name }}
        </option>
      </select>
    </label>
    <button v-if="selected" :disabled="!markdown || busy || disabled" @click="start">
      导入所选文档并审核
    </button>
    <p v-if="selected" class="muted">
      多文档请逐份选择导入。ZIP 和未确认草稿会保存，刷新后可继续；取消审核保留可追踪的来源。
    </p>
    <p v-if="error" role="alert">{{ error }}</p>
  </details>
</template>
