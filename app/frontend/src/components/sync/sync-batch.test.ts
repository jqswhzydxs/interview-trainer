import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { enableAutoUnmount } from '@vue/test-utils'
import SyncDialog from './SyncDialog.vue'
import { useSyncStore } from '../../stores/sync'

enableAutoUnmount(afterEach)

type Call = { url: string; method: string; body: any }
const calls: Call[] = []
const groups = [
  { reason_code: 'source_missing', total: 137, blocking: 126, resolved: 0 },
]
let postStatus = 202
let postError = ''
let groupsMissing = false

const run = () => ({
  id: 'r',
  operation: 'scan',
  status: 'blocked',
  phase: 'preview',
  progress: 100,
  message: '预览已生成',
  created_at: '2026-01-01T00:00:00Z',
  completed_at: '2026-01-01T00:00:10Z',
  base_version: 'v1',
  target_version: 'v2',
  files: [],
  summary: { canPublish: false, confirmations: 126, unresolved: 137, before: {} },
  error: null,
  backup_path: null,
  decision_revision: 0,
  preview_revision: 0,
})

function rowsFor(page: number, size = 10) {
  const start = (page - 1) * size
  const count = Math.max(0, Math.min(size, 137 - start))
  return Array.from({ length: count }, (_, index) => ({
    key: `missing:${start + index}`,
    kind: 'source_missing',
    reason_code: 'source_missing',
    blocking: start + index < 126,
    resolved: false,
    title: `旧题 ${start + index}`,
    question_uid: `q-${start + index}`,
    candidates: [],
    action: null,
  }))
}

function anomalyPage(page: number, size = 10) {
  const items = rowsFor(page, size)
  return {
    items,
    page,
    page_size: size,
    total: 137,
    total_pages: Math.ceil(137 / size),
    reason_code: 'source_missing',
    offset: (page - 1) * size,
    limit: size,
    status: 'unresolved',
    overall_total: 137,
    unresolved: 137,
    resolved: 0,
    warnings: 0,
    by_kind: { source_missing: 137 },
    filtered: 137,
  }
}

function route(url: string): any {
  if (url.includes('/anomalies/groups'))
    return { items: groups, total: 137, unresolved: 137, resolved: 0, warnings: 0 }
  if (url.includes('/anomalies/detail')) {
    const key = new URL(url, 'http://x').searchParams.get('key')!
    return {
      key,
      kind: 'source_missing',
      reason_code: 'source_missing',
      blocking: true,
      resolved: false,
      title: `旧题 ${key.split(':')[1]}`,
      question_uid: 'q-0',
      details: {
        old_question: {
          question_uid: 'q-0',
          title: '旧题 0',
          sources: [{ file: 'Java.md', line: 12, section: 'Java', verification: 'current_source' }],
        },
        message: '最新文档中没有该原文',
      },
      decision: {},
    }
  }
  if (url.includes('/anomalies')) {
    const page = Number(new URL(url, 'http://x').searchParams.get('page') || 1)
    return anomalyPage(page)
  }
  if (url.includes('/changes')) return { items: [], total: 0, offset: 0, limit: 20 }
  if (url.includes('/resolutions'))
    return { ...run(), status: 'resolving', decision_revision: 1, queued: true, accepted: 137 }
  if (url.includes('/catalog/version'))
    return {
      version: 'v1',
      status: 'blocked',
      run_id: 'r',
      last_sync_at: null,
      busy: false,
      rag_index_status: 'ready',
    }
  if (url.includes('/sync/runs/r')) return run()
  return {}
}

beforeEach(() => {
  calls.length = 0
  postStatus = 202
  postError = ''
  groupsMissing = false
  HTMLDialogElement.prototype.showModal = vi.fn()
  HTMLDialogElement.prototype.close = vi.fn()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'
      const body = init?.body ? JSON.parse(String(init.body)) : null
      calls.push({ url, method, body })
      if (method === 'POST' && url.includes('/resolutions') && !url.includes('/impact')) {
        if (postStatus >= 400)
          return {
            ok: false,
            status: postStatus,
            json: async () => ({ detail: postError || '保存失败' }),
          }
      }
      if (groupsMissing && url.includes('/anomalies/groups'))
        return { ok: false, status: 404, json: async () => ({ detail: 'Not Found' }) }
      return { ok: true, status: 200, json: async () => route(url) }
    }),
  )
})

async function open() {
  setActivePinia(createPinia())
  const sync = useSyncStore()
  sync.version = route('/catalog/version')
  sync.run = run() as any
  const wrapper = mount(SyncDialog)
  sync.open = true
  await flushPromises()
  return { sync, wrapper }
}

function rowKeys(wrapper: VueWrapper) {
  return wrapper.findAll('.sync-anomaly-row').map((row) => row.attributes('data-anomaly-key'))
}

function checkboxes(wrapper: VueWrapper) {
  return wrapper.findAll('.sync-anomaly-row .sync-select')
}

function button(wrapper: VueWrapper, label: string) {
  return wrapper.findAll('button').find((item) => item.text().trim() === label)
}

describe('grouped anomaly workspace', () => {
  it('renders ten compact rows and the reason only in the group header', async () => {
    const { wrapper } = await open()
    expect(rowKeys(wrapper)).toHaveLength(10)
    expect(rowKeys(wrapper)[0]).toBe('missing:0')
    const title = wrapper.find('.sync-group-title').text()
    expect(title).toContain('当前原文无法定位')
    expect(title).toContain('137')
    // Rows keep only checkbox + name + state + detail entry.
    const row = wrapper.find('.sync-anomaly-row')
    expect(row.text()).toContain('旧题 0')
    expect(row.text()).toContain('未处理')
    expect(row.text()).not.toContain('当前原文无法定位')
    expect(row.find('.sync-row-title').exists()).toBe(true)
  })

  it('falls back to the flat list when the backend has no group endpoint', async () => {
    groupsMissing = true
    const { sync, wrapper } = await open()
    expect(rowKeys(wrapper)).toHaveLength(10)
    expect(wrapper.find('.sync-group-title').text()).toContain('全部待处理异常')
    expect(sync.notice).toContain('重启后端服务')
    expect(sync.error).toBe('')
    // The fallback still allows the safe batch action.
    await wrapper.find('.sync-page-select input').setValue(true)
    expect(wrapper.find('.sync-batch-bar').text()).toContain('已选择 10 条')
    expect(button(wrapper, '暂不处理')).toBeTruthy()
  })

  it('selects only the ten rows on the current page', async () => {
    const { sync, wrapper } = await open()
    await wrapper.find('.sync-page-select input').setValue(true)
    expect(sync.selectedCount).toBe(10)
    expect(checkboxes(wrapper).every((box) => (box.element as HTMLInputElement).checked)).toBe(
      true,
    )
    expect(wrapper.find('.sync-batch-bar').text()).toContain('已选择 10 条')
  })

  it('keeps page-one selection when moving to page two and back', async () => {
    const { sync, wrapper } = await open()
    await wrapper.find('.sync-page-select input').setValue(true)
    await button(wrapper, '下一页')!.trigger('click')
    await flushPromises()
    expect(sync.anomalyPageNo).toBe(2)
    expect(rowKeys(wrapper)[0]).toBe('missing:10')
    expect(sync.selectedCount).toBe(10)
    expect(sync.isSelected('missing:0')).toBe(true)
    expect(checkboxes(wrapper)[0]!.element as HTMLInputElement).toHaveProperty('checked', false)
    await wrapper.find('.sync-page-select input').setValue(true)
    expect(sync.selectedCount).toBe(20)
    await button(wrapper, '上一页')!.trigger('click')
    await flushPromises()
    expect(sync.selectedCount).toBe(20)
    expect(checkboxes(wrapper)[0]!.element as HTMLInputElement).toHaveProperty('checked', true)
  })

  it('selects a whole group with one filter instead of downloading its keys', async () => {
    const { sync, wrapper } = await open()
    await button(wrapper, '全选当前分组 137 条')!.trigger('click')
    await flushPromises()
    expect(sync.selection.mode).toBe('all_matching')
    expect(sync.selectedCount).toBe(137)
    expect(calls.some((call) => call.url.includes('/anomalies/keys'))).toBe(false)
    expect(wrapper.find('.sync-batch-bar').text()).toContain('已选择 137 条')
    expect(sync.selectionHint).toContain('全部 137 条')
  })

  it('turns an unchecked row into an exclusion and reports 136 / 137', async () => {
    const { sync, wrapper } = await open()
    await button(wrapper, '全选当前分组 137 条')!.trigger('click')
    await flushPromises()
    await checkboxes(wrapper)[0]!.setValue(false)
    expect(sync.selectedCount).toBe(136)
    expect(sync.selection).toMatchObject({ mode: 'all_matching', excluded: ['missing:0'] })
    expect(sync.selectionHint).toContain('136 / 137')
    // Re-checking restores the full group.
    await checkboxes(wrapper)[0]!.setValue(true)
    expect(sync.selectedCount).toBe(137)
  })

  it('applies a whole-group decision with exactly one batch request', async () => {
    const { sync, wrapper } = await open()
    await button(wrapper, '全选当前分组 137 条')!.trigger('click')
    await flushPromises()
    await checkboxes(wrapper)[0]!.setValue(false)
    await button(wrapper, '保留旧快照')!.trigger('click')
    expect(sync.pendingCount).toBe(136)
    const rows = wrapper.findAll('.sync-anomaly-row')
    expect(rows[0]!.text()).toContain('未处理')
    expect(rows[1]!.text()).toContain('待应用：保留旧快照')
    await button(wrapper, '应用 136 项决定')!.trigger('click')
    await flushPromises()
    const posts = calls.filter(
      (call) => call.method === 'POST' && call.url.endsWith('/resolutions'),
    )
    expect(posts).toHaveLength(1)
    expect(posts[0]!.body.batches).toHaveLength(1)
    expect(posts[0]!.body.batches[0]).toMatchObject({
      decision: 'keep_snapshot',
      selection: {
        mode: 'all_matching',
        reason_code: 'source_missing',
        status: 'unresolved',
        excluded_keys: ['missing:0'],
      },
    })
    expect(posts[0]!.body.decisions || []).toHaveLength(0)
    expect(sync.pendingCount).toBe(0)
    expect(sync.notice).toContain('正在重新生成预览')
  })

  it('stages explicit page decisions locally and allows undoing one', async () => {
    const { sync, wrapper } = await open()
    await wrapper.find('.sync-page-select input').setValue(true)
    await button(wrapper, '暂不处理')!.trigger('click')
    expect(sync.pendingCount).toBe(10)
    expect(sync.pending.get('missing:0')!.action).toBe('defer')
    const first = wrapper.find('.sync-anomaly-row')
    expect(first.text()).toContain('待应用：暂不处理')
    await first.find('.sync-undo').trigger('click')
    expect(sync.pendingCount).toBe(9)
    // No request is sent while staging locally.
    expect(calls.filter((call) => call.method === 'POST')).toHaveLength(0)
  })

  it('only offers actions the current reason supports', async () => {
    groups.splice(0, groups.length, {
      reason_code: 'answer_removed',
      total: 3,
      blocking: 3,
      resolved: 0,
    })
    const { wrapper } = await open()
    await wrapper.find('.sync-page-select input').setValue(true)
    const bar = wrapper.find('.sync-batch-bar')
    expect(bar.text()).toContain('确认此变化')
    expect(bar.text()).toContain('暂不处理')
    expect(bar.text()).not.toContain('保留旧快照')
    groups.splice(0, groups.length, {
      reason_code: 'source_missing',
      total: 137,
      blocking: 126,
      resolved: 0,
    })
  })

  it('loads details only when a row is opened and caches them', async () => {
    const detailCalls = () => calls.filter((call) => call.url.includes('/anomalies/detail'))
    const { wrapper } = await open()
    expect(detailCalls()).toHaveLength(0)
    await wrapper.find('.sync-row-title').trigger('click')
    await flushPromises()
    expect(detailCalls()).toHaveLength(1)
    expect(wrapper.find('.sync-detail').text()).toContain('Java.md:12')
    expect(wrapper.find('.sync-detail').text()).toContain('最新文档中没有该原文')
    await wrapper.find('.sync-detail header button').trigger('click')
    await flushPromises()
    expect(wrapper.find('.sync-detail').exists()).toBe(false)
    await wrapper.find('.sync-row-title').trigger('click')
    await flushPromises()
    expect(detailCalls()).toHaveLength(1)
  })

  it('does not refetch lists or version while selecting', async () => {
    const { wrapper } = await open()
    calls.length = 0
    await wrapper.find('.sync-page-select input').setValue(true)
    await wrapper.find('.sync-anomaly-row .sync-select').setValue(false)
    await button(wrapper, '全选当前分组 137 条')!.trigger('click')
    await flushPromises()
    expect(calls).toHaveLength(0)
  })

  it('keeps local decisions and reports the error when saving fails', async () => {
    postStatus = 500
    postError = '数据库忙'
    const { sync, wrapper } = await open()
    await wrapper.find('.sync-page-select input').setValue(true)
    await button(wrapper, '保留旧快照')!.trigger('click')
    await button(wrapper, '应用 10 项决定')!.trigger('click')
    await flushPromises()
    expect(sync.error).toContain('数据库忙')
    expect(sync.pendingCount).toBe(10)
    // The retry button stays available with the same local decisions.
    postStatus = 202
    await button(wrapper, '应用 10 项决定')!.trigger('click')
    await flushPromises()
    expect(sync.pendingCount).toBe(0)
  })

  it('shows the background progress and stops polling once stable', async () => {
    const { sync } = await open()
    sync.run = { ...(sync.run as any), status: 'resolving' }
    await flushPromises()
    expect(sync.active).toBe(true)
    expect(sync.working).toBe(true)
    sync.run = { ...(sync.run as any), status: 'blocked', decision_revision: 1, preview_revision: 1 }
    await flushPromises()
    expect(sync.active).toBe(false)
    expect(sync.working).toBe(false)
  })
})
