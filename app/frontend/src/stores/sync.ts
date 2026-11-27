import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api } from '../api/client'
import { useLearningStore } from './learning'
import { useUiStore } from './ui'
import {
  allows,
  needsQuestionUid,
  reasonActions,
  reasonLabel,
  type AnomalyDetail,
  type AnomalyGroup,
  type AnomalyItem,
  type AnomalySelection,
  type AnomalyStats,
  type CatalogVersion,
  type SyncAnomalyPage,
  type SyncChange,
  type SyncDecision,
  type SyncHistory,
  type SyncImpact,
  type SyncResolutionAck,
  type SyncRun,
} from '../sync/types'

/** Statuses where a background worker is actively making progress. Only these
 * justify fast polling; stable states must not keep asking the server. */
const running = new Set([
  'scanning',
  'parsing',
  'publishing',
  'rolling_back',
  'resolving',
])
const terminal = new Set(['ready', 'blocked', 'failed'])
/** Ten rows per reason group keeps the payload and the DOM small. */
export const ANOMALY_PAGE = 10
/** The backend accepts up to 2000 decisions in one request; larger explicit
 * batches are split, but each user action still triggers one recompute. */
const DECISION_CHUNK = 2000
const KEY_CHUNK = 2000

export type AnomalyStatusFilter = 'unresolved' | 'resolved' | 'all'

/** Explicit keys for a page or a hand-picked set; `all_matching` for a whole
 * filter, where the browser only remembers the keys the user unchecked. */
export type SelectionState =
  | { mode: 'explicit'; keys: string[] }
  | {
      mode: 'all_matching'
      reason: string | null
      status: AnomalyStatusFilter
      excluded: string[]
      total: number
    }

const emptyStats = (): AnomalyStats => ({
  total: 0,
  unresolved: 0,
  resolved: 0,
  warnings: 0,
  filtered: 0,
  by_kind: {},
})

const explicit = (keys: string[] = []): SelectionState => ({ mode: 'explicit', keys })

export const useSyncStore = defineStore('sync', () => {
  const version = ref<CatalogVersion | null>(null),
    run = ref<SyncRun | null>(null)
  const open = ref(false),
    busy = ref(false),
    error = ref(''),
    notice = ref('')
  const changes = ref<SyncChange[]>([]),
    history = ref<SyncHistory | null>(null)
  const offset = ref(0),
    total = ref(0),
    risk = ref(''),
    kind = ref('')
  const stats = ref<AnomalyStats>(emptyStats())
  // --- grouped anomaly list ------------------------------------------------
  const groups = ref<AnomalyGroup[]>([]),
    reason = ref(''),
    anomalies = ref<AnomalyItem[]>([]),
    anomalyStatus = ref<AnomalyStatusFilter>('unresolved'),
    anomalyPageNo = ref(1),
    anomalyPageSize = ref(ANOMALY_PAGE),
    anomalyTotal = ref(0),
    anomalyTotalPages = ref(1),
    overall = ref({ total: 0, unresolved: 0, resolved: 0, warnings: 0 })
  // --- selection and staged decisions --------------------------------------
  const selection = ref<SelectionState>(explicit()),
    pending = ref<Map<string, SyncDecision>>(new Map()),
    pendingBatch = ref<{ action: string; selection: AnomalySelection; count: number } | null>(
      null,
    )
  // --- lazily loaded details ----------------------------------------------
  const details = ref<Map<string, AnomalyDetail>>(new Map()),
    detailKey = ref(''),
    detailLoading = ref(false)
  const resolvedItems = ref<AnomalyItem[]>([]),
    resolvedLoading = ref(false)
  const impact = ref<SyncImpact | null>(null)
  const status = computed(() => {
    const current = run.value && (!version.value || run.value.id === version.value.run_id)
    if (
      current &&
      (running.has(run.value!.status) ||
        terminal.has(run.value!.status) ||
        busy.value)
    )
      return run.value!.status
    return version.value?.status || 'latest'
  })
  const working = computed(() => running.has(status.value) || busy.value)
  const active = computed(() => !!run.value && running.has(run.value.status))
  const pendingCount = computed(
    () => pending.value.size + (pendingBatch.value ? pendingBatch.value.count : 0),
  )
  const hasPending = computed(() => pendingCount.value > 0)
  const revisionMismatch = computed(
    () =>
      !!run.value &&
      (run.value.decision_revision ?? 0) !== (run.value.preview_revision ?? 0),
  )
  const canPublish = computed(
    () =>
      !!run.value &&
      run.value.status === 'ready' &&
      !!run.value.summary?.canPublish &&
      !revisionMismatch.value &&
      !hasPending.value &&
      !working.value,
  )
  const group = computed(() => groups.value.find((g) => g.reason_code === reason.value))
  const scopeTotal = computed(() => (reason.value ? anomalyTotal.value : overall.value.unresolved))
  const selectedCount = computed(() => {
    const state = selection.value
    if (state.mode === 'explicit') return state.keys.length
    return Math.max(0, state.total - state.excluded.length)
  })
  const pageSelected = computed(() => anomalies.value.filter((item) => isSelected(item.key)))
  const pageAllSelected = computed(
    () => anomalies.value.length > 0 && pageSelected.value.length === anomalies.value.length,
  )
  const pageSomeSelected = computed(
    () => pageSelected.value.length > 0 && !pageAllSelected.value,
  )
  /** Actions valid for the current group; for "all pending" only the actions
   * that every visible reason supports are offered. */
  const scopeActions = computed(() => {
    if (reason.value) return reasonActions(reason.value)
    if (!groups.value.length) return ['defer']
    return groups.value
      .map((g) => reasonActions(g.reason_code))
      .reduce((shared, next) => shared.filter((action) => next.includes(action)))
  })
  const selectionHint = computed(() => {
    const state = selection.value
    if (state.mode === 'all_matching') {
      const label = state.reason ? `“${reasonLabelOf(state.reason)}”分组` : '全部待处理异常'
      if (state.excluded.length)
        return `已选择${label}中的 ${selectedCount.value} / ${state.total} 条。`
      return `已选择${label}的全部 ${state.total} 条数据。`
    }
    if (!state.keys.length) return ''
    // The batch bar already shows the explicit count; only group scopes need
    // the extra "全部 / x / y" explanation.
    return ''
  })
  let fetching = false
  let listAbort: AbortController | null = null

  function reasonLabelOf(code: string) {
    return reasonLabel(code)
  }

  async function guard(action: () => Promise<unknown>) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try {
      await action()
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }

  function isAbort(e: unknown) {
    return (e as Error)?.name === 'AbortError'
  }

  async function refreshVersion(signal?: AbortSignal) {
    version.value = await api<CatalogVersion>('/catalog/version', undefined, undefined, signal)
  }

  async function fetchChanges() {
    if (!run.value) return
    const params = new URLSearchParams({ offset: String(offset.value), limit: '20' })
    if (risk.value) params.set('risk', risk.value)
    if (kind.value) params.set('kind', kind.value)
    const data = await api<{ items: SyncChange[]; total: number }>(
      `/sync/runs/${run.value.id}/changes?${params}`,
    )
    changes.value = data.items ?? []
    total.value = data.total
  }

  function applyCounts(data: SyncAnomalyPage) {
    overall.value = {
      total: data.overall_total ?? data.total,
      unresolved: data.unresolved,
      resolved: data.resolved,
      warnings: data.warnings,
    }
    stats.value = {
      total: overall.value.total,
      unresolved: data.unresolved,
      resolved: data.resolved,
      warnings: data.warnings,
      filtered: data.total,
      by_kind: data.by_kind || {},
    }
  }

  async function loadGroups() {
    if (!run.value) return
    let data: {
      items: AnomalyGroup[]
      total: number
      unresolved: number
      resolved: number
      warnings: number
    }
    try {
      data = await api(`/sync/runs/${run.value.id}/anomalies/groups?status=${anomalyStatus.value}`)
    } catch (e) {
      // An older backend process has no group endpoint. Fall back to the flat
      // list instead of leaving the panel empty with a raw "Not Found".
      groups.value = []
      reason.value = ''
      if ((e as Error).message === 'Not Found')
        notice.value = '当前后端尚未提供异常分组接口，已回退到未分组列表；重启后端服务后可恢复分组。'
      else throw e
      return
    }
    groups.value = data.items ?? []
    overall.value = {
      total: data.total,
      unresolved: data.unresolved,
      resolved: data.resolved,
      warnings: data.warnings,
    }
    if (!groups.value.some((g) => g.reason_code === reason.value))
      reason.value = groups.value[0]?.reason_code || ''
  }

  /** One page of one reason group; ten compact rows, no `details`. */
  async function loadAnomalies(page = 1, options: { signal?: AbortSignal } = {}) {
    if (!run.value) return
    listAbort?.abort()
    const controller = options.signal ? null : new AbortController()
    if (controller) listAbort = controller
    const signal = options.signal ?? controller?.signal
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(anomalyPageSize.value),
      status: anomalyStatus.value,
    })
    if (reason.value) params.set('reason_code', reason.value)
    const data = await api<SyncAnomalyPage>(
      `/sync/runs/${run.value.id}/anomalies?${params}`,
      undefined,
      undefined,
      signal,
    )
    anomalies.value = data.items ?? []
    anomalyPageNo.value = data.page ?? page
    anomalyPageSize.value = data.page_size ?? ANOMALY_PAGE
    anomalyTotal.value = data.total ?? 0
    anomalyTotalPages.value = Math.max(1, data.total_pages ?? 1)
    applyCounts(data)
  }

  async function preview(signal?: AbortSignal) {
    if (!run.value) return
    await loadGroups()
    await loadAnomalies(1, { signal })
    await fetchChanges()
  }

  async function loadResolved() {
    if (!run.value || resolvedLoading.value) return
    resolvedLoading.value = true
    try {
      const data = await api<SyncAnomalyPage>(
        `/sync/runs/${run.value.id}/anomalies?status=resolved&page=1&page_size=20`,
      )
      resolvedItems.value = data.items ?? []
    } finally {
      resolvedLoading.value = false
    }
  }

  /** Details are fetched for one row only, and cached until the next recompute. */
  async function openDetail(key: string) {
    if (!run.value || !key) return
    detailKey.value = key
    if (details.value.has(key)) return
    detailLoading.value = true
    try {
      const data = await api<AnomalyDetail>(
        `/sync/runs/${run.value.id}/anomalies/detail?key=${encodeURIComponent(key)}`,
      )
      details.value.set(key, data)
      details.value = new Map(details.value)
    } finally {
      detailLoading.value = false
    }
  }

  function closeDetail() {
    detailKey.value = ''
  }

  async function refreshRun(id: string, signal?: AbortSignal) {
    const previous = run.value
    const next = await api<SyncRun>('/sync/runs/' + id, undefined, undefined, signal)
    run.value = next
    const wasActive = !!previous && running.has(previous.status)
    const settled = !running.has(next.status)
    const changedStatus = previous?.id !== id || previous?.status !== next.status
    if (settled && wasActive) {
      // Only counters and the current page are refreshed: filters, page number
      // and scroll stay where the user left them.
      details.value = new Map()
      await Promise.all([loadGroups(), loadAnomalies(anomalyPageNo.value), fetchChanges()])
      if (!hasPending.value) clearSelection()
      if (next.status === 'ready' || next.status === 'blocked')
        notice.value = `预览已更新：${overall.value.unresolved} 项待处理`
    } else if (settled && changedStatus && previous?.id !== id) {
      await preview()
    }
    return next
  }

  async function tick(signal?: AbortSignal) {
    if (fetching || busy.value) return
    fetching = true
    try {
      if (run.value && running.has(run.value.status)) {
        await refreshRun(run.value.id, signal)
      } else {
        await refreshVersion(signal)
        // A stable run (for example blocked after a reload) still has a preview
        // to show: load it once instead of leaving the panel empty.
        if (version.value?.run_id && version.value.run_id !== run.value?.id)
          await refreshRun(version.value.run_id, signal)
      }
    } finally {
      fetching = false
    }
  }

  // --- polling: state driven, paused in background, one request at a time ---
  let timer: ReturnType<typeof setTimeout> | null = null
  let attached = false
  let inFlight = false
  let failures = 0
  let abort: AbortController | null = null

  function pollDelay() {
    if (!active.value) return 0
    if (failures) return Math.min(30_000, 1000 * 2 ** Math.min(failures, 5))
    return 1000
  }

  function schedule() {
    if (timer) clearTimeout(timer)
    timer = null
    const delay = pollDelay()
    if (!attached || document.hidden || !delay) return
    timer = setTimeout(poll, delay)
  }

  async function poll() {
    timer = null
    if (inFlight || document.hidden) {
      schedule()
      return
    }
    inFlight = true
    abort?.abort()
    abort = new AbortController()
    try {
      await tick(abort.signal)
      failures = 0
    } catch (e) {
      if (!isAbort(e)) {
        failures += 1
        error.value = (e as Error).message
      }
    } finally {
      inFlight = false
      schedule()
    }
  }

  function pause() {
    if (timer) clearTimeout(timer)
    timer = null
  }

  function onVisibility() {
    if (document.hidden) pause()
    else void poll()
  }

  function onFocus() {
    void poll()
  }

  function attach() {
    if (attached) return
    attached = true
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('focus', onFocus)
    void poll()
  }

  function detach() {
    attached = false
    pause()
    abort?.abort()
    abort = null
    listAbort?.abort()
    listAbort = null
    document.removeEventListener('visibilitychange', onVisibility)
    window.removeEventListener('focus', onFocus)
  }

  // --- selection ------------------------------------------------------------
  function isSelected(key: string) {
    const state = selection.value
    if (state.mode === 'explicit') return state.keys.includes(key)
    return !state.excluded.includes(key)
  }

  function toggleSelected(key: string) {
    const state = selection.value
    if (state.mode === 'explicit') {
      selection.value = explicit(
        state.keys.includes(key)
          ? state.keys.filter((item) => item !== key)
          : [...state.keys, key],
      )
      return
    }
    selection.value = {
      ...state,
      excluded: state.excluded.includes(key)
        ? state.excluded.filter((item) => item !== key)
        : [...state.excluded, key],
    }
  }

  /** Select just the ten rows on screen; other pages keep their state. */
  function selectPage() {
    const keys = anomalies.value.map((item) => item.key)
    const state = selection.value
    if (state.mode === 'explicit') {
      selection.value = explicit([...new Set([...state.keys, ...keys])])
      return
    }
    selection.value = {
      ...state,
      excluded: state.excluded.filter((key) => !keys.includes(key)),
    }
  }

  function clearPage() {
    const keys = anomalies.value.map((item) => item.key)
    const state = selection.value
    if (state.mode === 'explicit') {
      selection.value = explicit(state.keys.filter((key) => !keys.includes(key)))
      return
    }
    selection.value = {
      ...state,
      excluded: [...new Set([...state.excluded, ...keys])],
    }
  }

  /** Select every row of the current filter: the browser stores no keys. */
  function selectGroup() {
    if (!run.value) return
    selection.value = {
      mode: 'all_matching',
      reason: reason.value || null,
      status: anomalyStatus.value,
      excluded: [],
      total: scopeTotal.value,
    }
  }

  function selectAllPending() {
    if (!run.value) return
    selection.value = {
      mode: 'all_matching',
      reason: null,
      status: 'unresolved',
      excluded: [],
      total: overall.value.unresolved,
    }
  }

  function clearSelection() {
    selection.value = explicit()
  }

  // --- staged decisions -----------------------------------------------------
  function defaultUid(item: AnomalyItem, details?: Record<string, any>): string | undefined {
    const source = details || item.details || {}
    const old = source.old_question || {}
    if (old.question_uid) return old.question_uid
    const olds = source.old_questions || []
    if (olds.length === 1) return olds[0].question_uid
    return item.question_uid || undefined
  }

  function stage(decision: SyncDecision) {
    pending.value.set(decision.anomaly_key, decision)
    pending.value = new Map(pending.value)
    notice.value = ''
  }

  function unstage(key: string) {
    pending.value.delete(key)
    pending.value = new Map(pending.value)
    if (pendingBatch.value) pendingBatch.value = null
  }

  function clearPending() {
    pending.value = new Map()
    pendingBatch.value = null
  }

  /** True when a staged all_matching batch covers this row. */
  function batchCovers(item: AnomalyItem) {
    const batch = pendingBatch.value
    if (!batch) return false
    const selectionFilter = batch.selection
    const reasonCode = item.reason_code || item.kind
    if (selectionFilter.reason_code && selectionFilter.reason_code !== reasonCode) return false
    if (selectionFilter.status === 'unresolved' && item.resolved) return false
    if (selectionFilter.status === 'resolved' && !item.resolved) return false
    return !(selectionFilter.excluded_keys || []).includes(item.key)
  }

  /** Stage a batch action locally: rows immediately show the pending decision. */
  function stageAction(action: string) {
    const state = selection.value
    if (!state) return { staged: 0, skipped: 0 }
    if (state.mode === 'all_matching') {
      const allowed = reason.value ? reasonActions(reason.value) : scopeActions.value
      if (!allowed.includes(action) || !selectedCount.value)
        return { staged: 0, skipped: selectedCount.value }
      pendingBatch.value = {
        action,
        selection: {
          mode: 'all_matching',
          reason_code: state.reason,
          status: state.status,
          excluded_keys: [...state.excluded],
        },
        count: selectedCount.value,
      }
      return { staged: selectedCount.value, skipped: 0 }
    }
    const index = new Map<string, AnomalyItem>([
      ...anomalies.value.map((item) => [item.key, item] as [string, AnomalyItem]),
      ...resolvedItems.value.map((item) => [item.key, item] as [string, AnomalyItem]),
      ...[...details.value.values()].map((item) => [item.key, item] as [string, AnomalyItem]),
    ])
    let staged = 0
    let skipped = 0
    for (const key of state.keys) {
      const item = index.get(key)
      const itemReason = item?.reason_code || item?.kind || ''
      if (!item || item.resolved || !allows(itemReason, action)) {
        skipped += 1
        continue
      }
      const questionUid = needsQuestionUid(action) ? defaultUid(item) : undefined
      if (needsQuestionUid(action) && !questionUid) {
        skipped += 1
        continue
      }
      stage({ anomaly_key: key, action, question_uid: questionUid })
      staged += 1
    }
    // Staged rows stay selected so the batch bar keeps showing what will be
    // applied; the selection is cleared after the preview refreshes.
    return { staged, skipped }
  }

  async function submit(
    decisions: SyncDecision[] = [],
    batches: Array<{ decision: string; selection: AnomalySelection }> = [],
  ) {
    if (!run.value) return
    const id = run.value.id
    let accepted = 0
    const chunks: Array<{
      decisions?: SyncDecision[]
      batches?: Array<{ decision: string; selection: AnomalySelection }>
    }> = []
    for (let i = 0; i < decisions.length; i += DECISION_CHUNK)
      chunks.push({ decisions: decisions.slice(i, i + DECISION_CHUNK) })
    for (let i = 0; i < batches.length; i += KEY_CHUNK)
      chunks.push({ batches: batches.slice(i, i + KEY_CHUNK) })
    for (const chunk of chunks) {
      const ack = await api<SyncResolutionAck>(`/sync/runs/${id}/resolutions`, chunk)
      accepted += ack.accepted
      run.value = { ...run.value, ...ack }
    }
    notice.value = `${accepted} 项决定已保存，正在重新生成预览…`
    error.value = ''
  }

  async function applyPending() {
    await guard(async () => {
      if (!run.value || !hasPending.value) return
      const decisions = [...pending.value.values()]
      const batch = pendingBatch.value
      try {
        await submit(
          batch ? [] : decisions,
          batch ? [{ decision: batch.action, selection: batch.selection }] : [],
        )
        pending.value = new Map()
        pendingBatch.value = null
        clearSelection()
      } catch (e) {
        // Failed requests keep the local decisions so the user can retry.
        throw e
      }
    })
  }

  async function resolve(decision: SyncDecision) {
    stage(decision)
    pendingBatch.value = null
    await applyPending()
  }

  function impactPayload() {
    const batch = pendingBatch.value
    if (batch) return { batches: [{ decision: batch.action, selection: batch.selection }] }
    return { decisions: [...pending.value.values()] }
  }

  async function previewImpact() {
    if (!run.value) return null
    impact.value = await api<SyncImpact>(
      `/sync/runs/${run.value.id}/resolutions/impact`,
      impactPayload(),
    )
    return impact.value
  }

  // --- list controls --------------------------------------------------------
  async function setReason(code: string) {
    reason.value = code
    anomalyPageNo.value = 1
    if (selection.value.mode === 'all_matching') clearSelection()
    await guard(async () => {
      await loadAnomalies(1)
    })
  }

  async function setAnomalyStatus(value: AnomalyStatusFilter) {
    anomalyStatus.value = value
    anomalyPageNo.value = 1
    if (selection.value.mode === 'all_matching') clearSelection()
    await guard(async () => {
      await loadGroups()
      await loadAnomalies(1)
    })
  }

  async function goPage(page: number) {
    const next = Math.min(Math.max(1, page), Math.max(1, anomalyTotalPages.value))
    if (next === anomalyPageNo.value) return
    await guard(async () => {
      await loadAnomalies(next)
    })
    document.querySelector('.sync-anomaly-list')?.scrollIntoView({ block: 'nearest' })
  }

  async function scan() {
    await guard(async () => {
      notice.value = ''
      changes.value = []
      anomalies.value = []
      resolvedItems.value = []
      groups.value = []
      decisionsReset()
      stats.value = emptyStats()
      offset.value = 0
      risk.value = ''
      kind.value = ''
      reason.value = ''
      anomalyStatus.value = 'unresolved'
      anomalyPageNo.value = 1
      anomalyTotal.value = 0
      anomalyTotalPages.value = 1
      overall.value = { total: 0, unresolved: 0, resolved: 0, warnings: 0 }
      impact.value = null
      const response = await api<{ run_id: string }>('/sync/scan', {})
      if (version.value)
        version.value = { ...version.value, run_id: response.run_id, status: 'scanning' }
      await refreshRun(response.run_id)
    })
  }

  function decisionsReset() {
    pending.value = new Map()
    pendingBatch.value = null
    selection.value = explicit()
    details.value = new Map()
    detailKey.value = ''
  }

  async function refreshHistory(page = 0) {
    history.value = await api<SyncHistory>('/sync/history?offset=' + page + '&limit=10')
  }

  async function reloadCatalog(message: string) {
    const result = await useLearningStore().reloadCatalog()
    notice.value = message + (result ? ' ' + result : '')
    useUiStore().notice = notice.value
    await refreshVersion()
    await refreshHistory()
  }

  async function publish() {
    await guard(async () => {
      if (!run.value) return
      if (hasPending.value) {
        error.value = '还有未应用的决定，请先点击“应用 N 项决定”。'
        return
      }
      if (revisionMismatch.value) {
        error.value = '决定尚未应用到预览，请先点击“应用 N 项决定”并等待重算完成。'
        return
      }
      const id = run.value.id
      run.value = {
        ...run.value,
        status: 'publishing',
        phase: 'publishing',
        progress: 5,
        message: '正在备份数据库并发布题库…',
      }
      run.value = await api<SyncRun>(`/sync/runs/${id}/publish`, {})
      await reloadCatalog('题库已更新，AI 索引待重建。')
    })
  }

  async function rollback(id: string) {
    await guard(async () => {
      run.value = await api<SyncRun>(`/sync/versions/${encodeURIComponent(id)}/rollback`, {})
      await reloadCatalog('已回滚题库内容，学习、打卡和复习记录保留。AI 索引待重建。')
      await preview()
    })
  }

  return {
    version,
    run,
    open,
    busy,
    error,
    notice,
    changes,
    history,
    offset,
    total,
    risk,
    kind,
    stats,
    groups,
    reason,
    group,
    anomalies,
    anomalyStatus,
    anomalyPageNo,
    anomalyPageSize,
    anomalyTotal,
    anomalyTotalPages,
    overall,
    scopeTotal,
    selection,
    pending,
    pendingBatch,
    pendingCount,
    hasPending,
    selectedCount,
    pageSelected,
    pageAllSelected,
    pageSomeSelected,
    scopeActions,
    selectionHint,
    details,
    detailKey,
    detailLoading,
    resolvedItems,
    resolvedLoading,
    impact,
    revisionMismatch,
    canPublish,
    status,
    working,
    active,
    attach,
    detach,
    poll,
    guard,
    tick,
    refreshVersion,
    refreshRun,
    preview,
    loadGroups,
    loadAnomalies,
    loadResolved,
    openDetail,
    closeDetail,
    scan,
    resolve,
    stage,
    batchCovers,
    stageAction,
    unstage,
    clearPending,
    applyPending,
    previewImpact,
    isSelected,
    toggleSelected,
    selectPage,
    clearPage,
    selectGroup,
    selectAllPending,
    clearSelection,
    setReason,
    setAnomalyStatus,
    goPage,
    publish,
    rollback,
    refreshHistory,
    fetchChanges,
  }
})
