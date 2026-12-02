import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, ApiError } from '../api/client'
import type { KnowledgeGraph, KnowledgeScope } from '../knowledge/types'
import type { GoalDraft, GoalPreview, PathCapabilities, PathGoal, PathResult, PathStep } from '../knowledge/path-types'

interface Pending { path: string; method: string; scope: KnowledgeScope; body: Record<string, unknown> }
export const useLearningPathStore = defineStore('learning-path', () => {
  const scope = ref<KnowledgeScope>('public'), capabilities = ref<PathCapabilities | null>(null)
  const goals = ref<PathGoal[]>([]), selectedGoalId = ref(''), graph = ref<KnowledgeGraph | null>(null)
  const preview = ref<GoalPreview | null>(null), pending = ref<Pending | null>(null)
  const pages = ref<Record<number, PathResult>>({}), current = ref<PathResult | null>(null)
  let version = 0
  const enabled = computed(() => capabilities.value?.enabled === true)
  const selected = computed(() => goals.value.find(g => g.id === selectedGoalId.value) || null)
  const steps = computed(() => Object.values(pages.value).sort((a, b) => a.offset - b.offset).flatMap(p => p.steps))
  const nextCursor = computed(() => {
    const ordered = Object.values(pages.value).sort((a, b) => a.offset - b.offset)
    return ordered[ordered.length - 1]?.next_cursor || null
  })
  function discardPages() { ++version; pages.value = {}; current.value = null }
  function selectGoal(id: string) { discardPages(); preview.value = null; selectedGoalId.value = id }
  async function loadCapabilities() {
    capabilities.value = await api('/learning-path/capabilities')
    if (!enabled.value) { discardPages(); graph.value = null; goals.value = []; preview.value = null }
  }
  async function loadGoals() {
    const value = scope.value, stamp = version
    const result = await api<{ items: PathGoal[] }>('/learning-path/goals?scope=' + encodeURIComponent(value))
    if (value !== scope.value || stamp !== version) return
    goals.value = result.items
    if (!goals.value.some(g => g.id === selectedGoalId.value)) selectedGoalId.value = goals.value[0]?.id || ''
  }
  async function loadScope(value: KnowledgeScope = scope.value) {
    if (pending.value) throw new Error('上次目标操作的结果尚未确认，请重试原请求或取消重试。')
    discardPages(); preview.value = null; graph.value = null
    if (scope.value !== value) { goals.value = []; selectedGoalId.value = '' }
    scope.value = value
    const stamp = version
    try {
      const [nextGraph] = await Promise.all([
        api<KnowledgeGraph>('/knowledge?scope=' + encodeURIComponent(value)), loadGoals(),
      ])
      if (stamp === version && scope.value === value) graph.value = nextGraph
    } catch (error) {
      if (stamp === version) { discardPages(); graph.value = null; goals.value = []; selectedGoalId.value = '' }
      throw error
    }
  }
  function request() {
    if (!selected.value) throw new Error('请先选择已确认的学习目标。')
    return { scope: scope.value, goal_id: selected.value.id, goal_revision_id: selected.value.current_revision.id, page_size: 20 }
  }
  async function compute(cursor: string | null = null) {
    if (!enabled.value) { discardPages(); throw new Error('学习路径暂不可用，请检查功能与签名配置。') }
    if (!cursor) discardPages()
    const stamp = version, value = scope.value, goalId = selectedGoalId.value
    try {
      const result = await api<PathResult>('/learning-path/compute', { ...request(), ...(cursor ? { cursor } : {}) })
      if (stamp !== version || value !== scope.value || goalId !== selectedGoalId.value) return
      if (cursor && current.value && result.anchor_id !== current.value.anchor_id) {
        throw new Error('路径观察版本已改变，请重新生成。')
      }
      pages.value = { ...pages.value, [result.offset]: result }
      current.value = result
    } catch (error) {
      if (stamp !== version) return
      discardPages(); throw error
    }
  }
  async function previewGoal(draft: GoalDraft, id?: string) {
    if (pending.value) throw new Error('请先处理未确认的目标操作。')
    const path = id ? `/learning-path/goals/${encodeURIComponent(id)}/revisions/preview` : '/learning-path/goals/preview'
    preview.value = await api(path, { scope: scope.value, draft,
      ...(id ? { expected_revision_id: selected.value?.current_revision.id } : {}) })
  }
  async function previewDelete() {
    if (!selected.value) return
    preview.value = await api(`/learning-path/goals/${encodeURIComponent(selected.value.id)}/delete/preview`, {
      scope: scope.value, expected_revision_id: selected.value.current_revision.id,
    })
  }
  async function sendPending() {
    const command = pending.value
    if (!command) return
    try {
      const result = await api<PathGoal | { deleted: true }>(command.path, command.body, command.method)
      pending.value = null; preview.value = null; discardPages()
      if ('id' in result) selectedGoalId.value = result.id
      await loadGoals()
    } catch (error) {
      discardPages()
      if (error instanceof ApiError && error.status < 500 && !error.retryable) {
        pending.value = null; preview.value = null
        try { await loadGoals() } catch { goals.value = []; selectedGoalId.value = '' }
      }
      throw error
    }
  }
  async function confirm(reviewer: string, confirmed: boolean) {
    if (!preview.value || !confirmed || !reviewer.trim()) throw new Error('请核对目标预览并明确确认。')
    if (pending.value) throw new Error('请重试原请求，不能生成新的确认请求。')
    const p = preview.value
    const path = p.action === 'create' ? '/learning-path/goals/confirm'
      : `/learning-path/goals/${encodeURIComponent(p.goal_id)}` + (p.action === 'delete' ? '' : '/revisions/confirm')
    pending.value = { path, method: p.action === 'delete' ? 'DELETE' : 'POST', scope: scope.value,
      body: { scope: scope.value, request_key: p.request_key, preview: p.preview, confirmed: true, reviewer_label: reviewer.trim() } }
    await sendPending()
  }
  async function cancelPending() { pending.value = null; preview.value = null; discardPages(); await loadGoals() }
  async function validateOpen(step: PathStep) {
    if (!step.question || !step.can_open) throw new Error('当前步骤没有可打开的题目。')
    try {
      const stamp = version, value = scope.value, goalId = selectedGoalId.value
      const result = await api<{ allowed: boolean }>('/learning-path/open/validate', { ...request(), knowledge_id: step.id,
        question_id: step.question.id, question_kind: step.question.kind, question_scope: step.question.scope })
      if (stamp !== version || value !== scope.value || goalId !== selectedGoalId.value || result.allowed !== true)
        throw new Error('当前路径已切换，请在新页面重新打开题目。')
    } catch (error) { discardPages(); throw error }
  }
  return { scope, capabilities, enabled, goals, selectedGoalId, selected, graph, preview, pending,
    pages, current, steps, nextCursor, discardPages, selectGoal, loadCapabilities, loadGoals, loadScope,
    compute, previewGoal, previewDelete, confirm, sendPending, cancelPending, validateOpen }
})
