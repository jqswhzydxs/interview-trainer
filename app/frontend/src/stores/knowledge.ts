import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, ApiError } from '../api/client'
import type { KnowledgeCapabilities, KnowledgeCandidates, KnowledgeGraph, KnowledgePreview, KnowledgeScope, ReleaseList, SourceOption } from '../knowledge/types'

interface PendingCommand { path: string; body: Record<string, unknown>; scope: KnowledgeScope }
export const useKnowledgeStore = defineStore('knowledge', () => {
  const scope = ref<KnowledgeScope>('public')
  const capabilities = ref<KnowledgeCapabilities | null>(null)
  const candidates = ref<KnowledgeCandidates | null>(null), graph = ref<KnowledgeGraph | null>(null)
  const releases = ref<ReleaseList | null>(null), sourceOptions = ref<SourceOption[]>([])
  const preview = ref<KnowledgePreview | null>(null), pending = ref<PendingCommand | null>(null)
  const enabled = computed(() => capabilities.value?.enabled === true && capabilities.value.schema_ready)
  let requestVersion = 0
  async function loadCapabilities() {
    capabilities.value = await api('/knowledge/capabilities')
    return capabilities.value
  }
  function clearPreview() { preview.value = null }
  async function loadScope(value: KnowledgeScope = scope.value) {
    if (pending.value && value !== scope.value) throw new Error('上次操作结果尚未确认，请先重试原请求或取消重试。')
    const changed = scope.value !== value
    scope.value = value
    const version = ++requestVersion
    clearPreview()
    if (changed) { candidates.value = null; graph.value = null; releases.value = null; sourceOptions.value = [] }
    if (!enabled.value) return
    const query = '?scope=' + encodeURIComponent(value)
    const [nextCandidates, nextGraph, nextReleases, options] = await Promise.all([
      api<KnowledgeCandidates>('/knowledge/candidates' + query), api<KnowledgeGraph>('/knowledge' + query),
      api<ReleaseList>('/knowledge/releases' + query), api<{ questions: SourceOption[] }>('/knowledge/source-options' + query),
    ])
    if (version !== requestVersion || scope.value !== value) return
    candidates.value = nextCandidates; graph.value = nextGraph; releases.value = nextReleases; sourceOptions.value = options.questions
  }
  async function loadRelease(id: string) {
    const value = scope.value, version = ++requestVersion
    const next = await api<KnowledgeGraph>('/knowledge?scope=' + encodeURIComponent(value) + '&release_id=' + encodeURIComponent(id))
    if (version === requestVersion && value === scope.value) graph.value = next
  }
  async function sendPending() {
    const command = pending.value
    if (!command) return
    try { await api(command.path, command.body) }
    catch (error) {
      if (error instanceof ApiError && !error.retryable && error.status < 500) {
        pending.value = null
        if (error.status === 409) { clearPreview(); await loadScope(command.scope) }
      }
      throw error
    }
    pending.value = null
    clearPreview()
    await loadScope(command.scope)
  }
  async function command(path: string, body: Record<string, unknown>) {
    if (!enabled.value) throw new Error('知识关系功能未启用或数据库尚未准备好。')
    if (pending.value) throw new Error('上次操作结果尚未确认，请重试原请求或取消重试。')
    pending.value = { path, scope: scope.value, body: { ...body, scope: scope.value, request_key: crypto.randomUUID() } }
    await sendPending()
  }
  async function cancelPending() { pending.value = null; await loadScope() }
  async function previewRelease(rollbackId?: string) {
    if (pending.value) throw new Error('请先处理结果尚未确认的操作。')
    const value = scope.value
    clearPreview()
    const next = await api<KnowledgePreview>('/knowledge/publish/preview', { scope: value, ...(rollbackId ? { rollback_release_id: rollbackId } : {}) })
    if (scope.value === value) preview.value = next
  }
  async function confirmRelease(reviewer: string) {
    if (!preview.value) throw new Error('请先重新预览发布差异。')
    if (!reviewer.trim()) throw new Error('请填写核对人。')
    await command(preview.value.mode === 'rollback' ? '/knowledge/rollback' : '/knowledge/publish/confirm', {
      preview: preview.value, confirmed: true, reviewer_label: reviewer.trim(),
    })
  }
  return { scope, capabilities, enabled, candidates, graph, releases, sourceOptions, preview, pending,
    loadCapabilities, loadScope, loadRelease, command, previewRelease, confirmRelease, clearPreview, retryPending: sendPending, cancelPending }
})
