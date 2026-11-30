import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, ApiError, setRestoreReadOnly } from '../api/client'
import { useLearningStore } from './learning'
import type { ReviewSnapshot } from '../types'
import type { PolicyPreview, QuestionReviewState, Rating, RatingHistoryEntry, RestoreContext, ReviewCapabilities, ReviewQueue } from '../review/types'
interface Command { path: string; body: Record<string, unknown> }
export const useReviewStore = defineStore('review', () => {
  const data = ref<ReviewSnapshot>({ today: '', due: [], planned: [], history: {} })
  const capabilities = ref<ReviewCapabilities | null>(null)
  const restore = ref<RestoreContext | null>(null)
  const states = ref<Record<string, QuestionReviewState>>({})
  const queues = ref<Partial<Record<'due' | 'planned', ReviewQueue>>>({})
  const ratingHistory = ref<RatingHistoryEntry[]>([])
  const pendingRatings = ref<Record<string, Command>>({})
  const preview = ref<PolicyPreview | null>(null)
  const pendingPolicy = ref<Command | null>(null), pendingRestore = ref<Command | null>(null)
  const readOnly = computed(() => !!restore.value && restore.value.status !== 'confirmed')
  const isFsrs = computed(() => !!capabilities.value && capabilities.value.policy.profile_id === capabilities.value.profiles.fsrs.id)
  function assertWritable() {
    if (readOnly.value) throw new Error('完整备份恢复待确认，当前仅可读取。')
  }
  async function loadCapabilities() {
    capabilities.value = await api('/review/capabilities')
    restore.value = capabilities.value!.restore
    setRestoreReadOnly(readOnly.value)
  }
  async function loadRestore() {
    restore.value = await api('/review/restore')
    setRestoreReadOnly(readOnly.value)
  }
  async function loadState(identity: string) {
    const value = await api<QuestionReviewState>('/review/' + encodeURIComponent(identity) + '/state')
    states.value[identity] = value
    if (capabilities.value) capabilities.value.policy = value.policy
    return value
  }
  async function refreshQueues() {
    const [due, planned] = await Promise.all([
      api<ReviewQueue>('/review/queue?scope=due'), api<ReviewQueue>('/review/queue?scope=planned'),
    ])
    queues.value = { due, planned }
    if (capabilities.value) capabilities.value.policy = planned.policy
  }
  async function loadRatingHistory() {
    const result = await api<{ items: RatingHistoryEntry[] }>('/review/ratings/history')
    ratingHistory.value = result.items
  }
  async function refresh() {
    const refreshStates = Object.keys(states.value).map(async identity => {
      try { await loadState(identity) }
      catch (error) {
        if (error instanceof ApiError && error.status === 404) delete states.value[identity]
        else throw error
      }
    })
    const [legacy] = await Promise.all([api<ReviewSnapshot>('/review'), loadCapabilities(), refreshQueues(), loadRatingHistory(), ...refreshStates])
    data.value = legacy
  }
  async function act(identity: string, action: string) {
    assertWritable()
    if (isFsrs.value) throw new Error('当前使用 FSRS，请通过四级评分记录学习反馈。')
    await api('/review/' + identity, { action, request_key: crypto.randomUUID() })
    await refresh()
  }
  function uncertain(error: unknown) { return !(error instanceof ApiError) || error.retryable || error.status >= 500 }
  async function sendRating(identity: string) {
    assertWritable()
    const command = pendingRatings.value[identity]
    if (!command) return
    try {
      await api(command.path, command.body)
      delete pendingRatings.value[identity]
    } catch (error) {
      if (!uncertain(error) || error instanceof ApiError && error.status === 409) delete pendingRatings.value[identity]
      if (error instanceof ApiError && error.status === 409) await loadState(identity)
      throw error
    }
    // Idempotency responses are receipts. Only this read is the current state.
    await loadState(identity)
  }
  async function ratingCommand(identity: string, rating?: Rating) {
    assertWritable()
    if (!isFsrs.value) throw new Error('固定间隔模式不接受新的四级评分，请先预览并切换复习策略。')
    if (pendingRatings.value[identity]) throw new Error('上次评分结果尚未确认，请重试原请求或取消重试。')
    const state = states.value[identity] || await loadState(identity)
    if (rating === undefined && !state.active_rating) throw new Error('今天没有可撤销的评分。')
    const target = state.active_rating
    pendingRatings.value[identity] = {
      path: '/review/' + encodeURIComponent(identity) + '/ratings' + (target ? '/' + encodeURIComponent(target.event_id) + (rating === undefined ? '/retract' : '/replace') : ''),
      body: { request_key: crypto.randomUUID(), observed_local_day: state.local_day,
        expected_question_facts_hash: state.question_facts_hash, expected_policy_revision: state.policy.policy_revision,
        ...(rating === undefined ? {} : { rating }) },
    }
    await sendRating(identity)
  }
  async function submitRating(identity: string, rating: Rating) { await ratingCommand(identity, rating) }
  async function retractRating(identity: string) { await ratingCommand(identity) }
  async function retryRating(identity: string) { await sendRating(identity) }
  async function cancelRating(identity: string) { delete pendingRatings.value[identity]; await loadState(identity) }
  async function previewPolicy(target: 'fixed' | 'fsrs') {
    assertWritable()
    if (!capabilities.value) await loadCapabilities()
    const profile = capabilities.value!.profiles[target]
    preview.value = null
    pendingPolicy.value = null
    preview.value = await api('/review/policy/preview', { target_profile_id: profile.id, target_profile_hash: profile.config_hash,
      expected_policy_revision: capabilities.value!.policy.policy_revision })
  }
  async function confirmPolicy() {
    assertWritable()
    if (!preview.value && !pendingPolicy.value) return
    if (!pendingPolicy.value) pendingPolicy.value = { path: '/review/policy/confirm', body: {
      request_key: crypto.randomUUID(), preview_token: preview.value!.preview_token,
      preview_digest: preview.value!.preview_digest, ack_loss_digest: preview.value!.loss_digest,
    } }
    try { await api(pendingPolicy.value.path, pendingPolicy.value.body) }
    catch (error) {
      if (!uncertain(error) || error instanceof ApiError && error.status === 409) { pendingPolicy.value = null; preview.value = null; await loadCapabilities() }
      throw error
    }
    pendingPolicy.value = null; preview.value = null; states.value = {}
    await refresh()
    await useLearningStore().load()
  }
  function cancelPreview() { preview.value = null; pendingPolicy.value = null }
  async function confirmRestore() {
    if (!restore.value || restore.value.status !== 'pending') return
    if (!pendingRestore.value) pendingRestore.value = { path: '/review/restore/confirm', body: {
      request_key: crypto.randomUUID(), restore_id: restore.value.restore_id, archive_sha256: restore.value.archive_sha256,
    } }
    try { await api(pendingRestore.value.path, pendingRestore.value.body) }
    catch (error) { if (!uncertain(error)) pendingRestore.value = null; throw error }
    pendingRestore.value = null
    await loadRestore()
  }
  return { data, capabilities, restore, states, queues, ratingHistory, pendingRatings, preview, pendingPolicy, pendingRestore,
    readOnly, isFsrs, refresh, act, loadCapabilities, loadRestore, loadState, refreshQueues, loadRatingHistory,
    submitRating, retractRating, retryRating, cancelRating, previewPolicy, confirmPolicy, cancelPreview, confirmRestore }
})
