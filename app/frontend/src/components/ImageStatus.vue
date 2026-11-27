<script setup lang="ts">
import { ref, watch } from 'vue'
const props = defineProps<{ scope: string }>()
const issues = ref<string[]>([]),
  count = ref(0)
watch(
  () => props.scope,
  async (scope, _, onCleanup) => {
    const abort = new AbortController()
    onCleanup(() => abort.abort())
    issues.value = []
    count.value = 0
    try {
      const response = await fetch('/api/images/resolve?scope=' + encodeURIComponent(scope), {
        signal: abort.signal,
      })
      if (!response.ok) throw new Error()
      const data = await response.json()
      if (abort.signal.aborted) return
      const refs = Object.values(data.references) as {
        status: string
        reason?: string
        url?: string
      }[]
      count.value = new Set(refs.filter((r) => r.status === 'ready').map((r) => r.url)).size
      issues.value = [
        ...new Set(refs.filter((r) => r.status !== 'ready').map((r) => r.reason || '图片未导入')),
      ]
    } catch {
      if (!abort.signal.aborted) issues.value = ['无法读取图片关联，请稍后重新打开草稿']
    }
  },
  { immediate: true },
)
</script>
<template>
  <div v-if="issues.length || count" class="image-status" role="status">
    <p>图片：{{ count }} 个资源可用，{{ issues.length }} 项提示。</p>
    <details v-if="issues.length">
      <summary>查看缺失或未支持的图片</summary>
      <ul>
        <li v-for="issue in issues" :key="issue">{{ issue }}</li>
      </ul>
    </details>
  </div>
</template>
