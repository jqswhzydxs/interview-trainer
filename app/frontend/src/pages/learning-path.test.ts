import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { webcrypto } from 'node:crypto'
import { api, ApiError } from '../api/client'
import { useLearningPathStore } from '../stores/learning-path'
import LearningPathPage from './LearningPathPage.vue'
import AppNavigation from '../components/AppNavigation.vue'
import { projectFixture } from '../knowledge/path-project-test-fixture'

vi.mock('../api/client', async original => ({ ...await original<typeof import('../api/client')>(), api: vi.fn() }))
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value))
const draft = { schema_version: 2, display_role: '公开自定义AI应用开发', status: 'active', graph_release_id: 'graph1', public_base_release_id: null,
  requirements: [{ requirement_id: 'R', revision_id: 'R@1', revision_hash: 'a'.repeat(64), review_id: 'review-R', source_hashes: ['b'.repeat(64)], priority: 'must', weight: 2 }],
  provenance: { source_nature: 'self_authored', reference: 'self-authored-v1', source_scope: 'public', acquired_at: '2026-12-02T04:00:00Z', source_sha256: 'c'.repeat(64), source_url: null, validity: 'unknown', valid_until: null, accepted_snapshot_for_learning: true } }
const goal = { id: 'goal1', scope: 'public', owner_resume_id: null, revision_counter: 1,
  current_revision: { id: 'revision1', hash: 'd'.repeat(64), ordinal: 1, payload: draft, actor_kind: 'test_simulation' } }
const q = { id: 'q1', entity_id: 'q1', kind: 'question', scope: 'public', title: '公开合成事务题', due_day: null,
  evidence: { state: 'unknown', reason_codes: ['NO_PRACTICE'], score: null, rating_days: 0, declaration: 'mastered', declaration_origin: 'current_snapshot_unattributed' }, memory: null }
const step = (id: string, index: number) => ({ id, name: `合成知识${id}`, pending_order_index: index, full_order_index: index,
  evidence: { state: 'unknown', reason_codes: ['PARTIAL_EVIDENCE'] }, revision: { id: `${id}@1`, hash: 'e'.repeat(64) },
  original_ids: [id], reason_codes: ['ROLE_RELEVANT'], blocked_by: index ? ['A'] : [], blocked_by_unavailable: [],
  direct_prerequisites: index ? ['A'] : [], requirements: draft.requirements, weight: 2, can_open: true,
  executable_now: !index, can_produce_new_qualified_rating: false, question: clone(q), practice_step_id: 'A', action: index ? 'blocked' : 'diagnose' })
const result = { anchor_id: 'anchor1', path_run_id: 'anchor1', input_digest: 'input1', validity_fingerprint: 'valid1', result_digest: 'result1',
  T0: '2026-12-02T04:00:00Z', D0: '2026-12-02', S0: 0, checked_at: '2026-12-02T04:00:00Z', expires_at: '2026-12-02T04:30:00Z', timezone: 'Asia/Singapore',
  offset: 0, total_count: 4, next_cursor: 'signed-page2', path_ids: ['A', 'B'], full_path_ids: ['A', 'B', 'C', 'D'], full_order: ['A', 'B', 'C', 'D'],
  steps: [step('A', 0), step('B', 1)], ready_annotations: [], status: 'complete', progress_mode: 'diagnostic_only', unmapped_requirements: [],
  reason_dag: { nodes: [], relations: [] }, versions: {}, actual_config: { id: 'legacy-fixed-v1', config_hash: 'f'.repeat(64) } }
const requirement = { id: 'R', scope: 'public', kind: 'requirement', external_id: null, usable: true,
  revision: { id: 'R@1', hash: 'a'.repeat(64), payload: { name: '关系数据与事务一致性', sources: [{ kind: 'manual', text: '能解释事务。', reference: 'self-authored-v1', snapshot_hash: 'b'.repeat(64) }] } },
  review: { id: 'review-R', decision: 'accept', actor_kind: 'test_simulation' } }
let enabled = true, apiFailure: Error | null = null, goalRows: any[] = [], wrapper: VueWrapper | undefined
let pinia: ReturnType<typeof createPinia>
const calls: { path: string; body: any; method?: string }[] = []
beforeEach(() => {
  pinia = createPinia(); setActivePinia(pinia); vi.stubGlobal('crypto', webcrypto)
  enabled = true; apiFailure = null; goalRows = [clone(goal)]; calls.length = 0
  vi.mocked(api).mockReset().mockImplementation(async (path, body, method) => {
    calls.push({ path, body: body ? clone(body) : body, method })
    if (path === '/learning-path/capabilities') return { enabled, schema_ready: true, signing_configured: enabled } as any
    if (path === '/resumes') return [{ id: 'owner-a', display_name: '合成简历A' }, { id: 'owner-b', display_name: '合成简历B' }] as any
    if (path.startsWith('/knowledge?')) return { scope: path.includes('resume') ? 'resume:owner-a' : 'public', active_release_id: 'graph1', public_base_release_id: null,
      entities: [clone(requirement)], relations: [], unavailable: [] } as any
    if (path.startsWith('/learning-path/goals?')) return { items: clone(goalRows) } as any
    if (path === '/learning-path/compute') {
      if (apiFailure) throw apiFailure
      return clone((body as any).cursor ? { ...result, offset: 2, next_cursor: null, path_ids: ['C', 'D'], steps: [step('C', 2), step('D', 3)] } : result) as any
    }
    if (path === '/learning-path/open/validate') return { allowed: true } as any
    if (path.endsWith('/delete/preview')) return { scope: 'public', action: 'delete', goal_id: 'goal1', request_key: 'server-delete-key', preview: 'signed-delete-preview',
      draft: null, expected_revision_id: 'revision1', expires_at: result.expires_at, deletion_notice: '删除正文；最小退役占键无限期保留，旧备份不随删除清理。' } as any
    if (path.endsWith('/preview')) return { scope: 'public', action: 'create', goal_id: 'goal2', request_key: 'server-new-key', preview: 'signed-new-preview',
      draft: clone((body as any).draft), expected_revision_id: null, expires_at: result.expires_at } as any
    if (method === 'DELETE') { if (apiFailure) throw apiFailure; goalRows = []; return { deleted: true } as any }
    if (path === '/learning-path/goals/confirm') { if (apiFailure) throw apiFailure; return clone(goal) as any }
    return {} as any
  })
})
afterEach(() => { wrapper?.unmount(); wrapper = undefined; vi.unstubAllGlobals() })
async function storeReady() { const store = useLearningPathStore(); await store.loadCapabilities(); await store.loadScope(); return store }
async function render() { wrapper = mount(LearningPathPage, { global: { plugins: [pinia] } }); await flushPromises(); return wrapper }
async function click(text: string) {
  const found = wrapper!.findAll('button').find(b => b.text() === text)
  expect(found, text).toBeDefined(); await found!.trigger('click'); await flushPromises()
}

describe('path pages and goal operations', () => {
  it('shows API project explanations and sources without adding a practice entrance', async () => {
    const mock = vi.mocked(api).getMockImplementation()!
    const response = { ...clone(result), reason_dag: projectFixture('resume:owner-a', 'unavailable', true) }
    vi.mocked(api).mockImplementation((path, ...args) => path === '/learning-path/compute' ? Promise.resolve(response) as any : mock(path, ...args))
    await render(); await click('生成 / 刷新路径')
    const projects = wrapper!.get('[data-testid="path-project-context"]')
    expect(projects.text()).toContain('失效原因：SOURCE_STALE')
    expect(projects.text()).toContain('合成项目原文：处理事务与重试。')
    expect(projects.text()).toContain('合并后对应 合成知识K')
    expect(projects.findAll('button').length).toBe(0)
    expect(wrapper!.findAll('button').filter(b => b.text() === '打开题目练习')).toHaveLength(1)
    expect(calls.some(c => c.path.includes('/ratings') || c.path.includes('/policy/confirm'))).toBe(false)
  })
  it('uses anchor/offset replacement and never appends duplicate pages', async () => {
    const store = await storeReady(); await store.compute(); await store.compute('signed-page2'); await store.compute('signed-page2')
    expect(store.steps.map(s => s.id)).toEqual(['A', 'B', 'C', 'D'])
    expect(Object.keys(store.pages)).toEqual(['0', '2'])
  })
  it('clears every page after invalidation instead of mixing anchors', async () => {
    const store = await storeReady(); await store.compute(); await store.compute('signed-page2')
    apiFailure = new ApiError('changed', 409, 'PATH_INPUT_CHANGED')
    await expect(store.compute('signed-page2')).rejects.toThrow()
    expect(store.current).toBeNull(); expect(store.steps).toEqual([])
  })
  it('discards a late response after switching owner scope', async () => {
    const store = await storeReady()
    let resolve: (value: unknown) => void = () => {}
    const pending = new Promise(r => { resolve = r })
    const mock = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation((path, ...args) => path === '/learning-path/compute' ? pending as any : mock(path, ...args))
    const old = store.compute(); await store.loadScope('resume:owner-a'); resolve(clone(result)); await old
    expect(store.scope).toBe('resume:owner-a'); expect(store.current).toBeNull()
  })
  it('keeps the exact server-issued command on an ambiguous network failure', async () => {
    const store = await storeReady(); await store.previewGoal(clone(draft) as any)
    apiFailure = new Error('network lost')
    await expect(store.confirm('测试模拟', true)).rejects.toThrow()
    expect(store.pending?.body.request_key).toBe('server-new-key')
    apiFailure = null; await store.sendPending()
    const confirmations = calls.filter(c => c.path === '/learning-path/goals/confirm')
    expect(confirmations).toHaveLength(2); expect(confirmations[0]!.body).toEqual(confirmations[1]!.body)
    expect(store.pending).toBeNull()
  })
  it('does not silently recreate a goal after a retired delete retry', async () => {
    const store = await storeReady(); await store.previewDelete()
    apiFailure = new Error('delete reply lost')
    await expect(store.confirm('测试模拟', true)).rejects.toThrow()
    goalRows = []; apiFailure = new ApiError('retired', 409, 'REQUEST_KEY_RETIRED')
    await expect(store.sendPending()).rejects.toThrow()
    expect(store.pending).toBeNull(); expect(store.selected).toBeNull()
    expect(calls.filter(c => c.path === '/learning-path/goals/confirm')).toHaveLength(0)
  })
  it('shows fixed limits, self report and ancestors while keeping one primary entrance', async () => {
    await render(); await click('生成 / 刷新路径')
    expect(wrapper!.text()).toContain('打卡或自报掌握不会自动完成先修')
    expect(wrapper!.text()).toContain('自报掌握'); expect(wrapper!.text()).toContain('尚未满足的祖先')
    expect(wrapper!.findAll('button').filter(b => b.text() === '打开题目练习')).toHaveLength(1)
    expect(wrapper!.text()).toContain('定位共用练习入口')
    await click('打开题目练习')
    expect(calls.some(c => c.path === '/learning-path/open/validate')).toBe(true)
    expect(wrapper!.emitted('open')).toHaveLength(1)
    expect(calls.some(c => c.path.includes('/ratings') || c.path.includes('/policy/confirm'))).toBe(false)
  })
  it('requires explicit goal confirmation and preserves the selected exact revisions', async () => {
    await render(); await click('新建目标')
    await wrapper!.get('#path-role').setValue('合成测试目标')
    await wrapper!.get('#path-reference').setValue('self-authored-version-1')
    await wrapper!.get('#path-required-R').setValue('must')
    await wrapper!.get('.path-check input').setValue(true)
    await wrapper!.get('[data-testid="path-goal-editor"]').trigger('submit'); await flushPromises()
    const preview = calls.find(c => c.path === '/learning-path/goals/preview')!
    expect(preview.body.draft.requirements[0]).toMatchObject(draft.requirements[0]!)
    expect(preview.body.request_key).toBeUndefined()
    await wrapper!.get('#path-reviewer').setValue('测试模拟核对')
    expect(wrapper!.findAll('button').find(b => b.text() === '确认保存目标')!.attributes('disabled')).toBeDefined()
    await wrapper!.get('#path-confirmed').setValue(true)
    await wrapper!.get('[data-testid="path-goal-preview"]').trigger('submit'); await flushPromises()
    expect(calls.find(c => c.path === '/learning-path/goals/confirm')!.body.request_key).toBe('server-new-key')
  })
  it('describes deletion retention before requiring explicit confirmation', async () => {
    await render(); await click('删除目标')
    expect(wrapper!.text()).toContain('最小退役占键无限期保留')
    expect(calls.some(c => c.method === 'DELETE')).toBe(false)
    await wrapper!.get('#path-reviewer').setValue('模拟核对人'); await wrapper!.get('#path-confirmed').setValue(true)
    await wrapper!.get('[data-testid="path-goal-preview"]').trigger('submit'); await flushPromises()
    expect(calls.find(c => c.method === 'DELETE')!.body.request_key).toBe('server-delete-key')
  })
  it('clears rendered old pages and shows a useful invalidation message', async () => {
    await render(); await click('生成 / 刷新路径')
    expect(wrapper!.find('[data-testid="path-results"]').exists()).toBe(true)
    apiFailure = new ApiError('changed', 409, 'PATH_INPUT_CHANGED')
    await click('加载下一页')
    expect(wrapper!.find('[data-testid="path-results"]').exists()).toBe(false)
    expect(wrapper!.get('[role="alert"]').text()).toContain('旧页面已清除')
  })
  it('hides navigation with the feature disabled and does not load private data', async () => {
    const nav = mount(AppNavigation, { props: { page: 'all', due: 0, pathEnabled: false } })
    expect(nav.text()).not.toContain('学习路径'); await nav.setProps({ pathEnabled: true }); expect(nav.text()).toContain('学习路径'); nav.unmount()
    enabled = false; await render(); expect(wrapper!.text()).toContain('学习路径暂不可用')
    expect(calls.some(c => c.path.startsWith('/knowledge?') || c.path === '/resumes')).toBe(false)
  })
  it('shows private read-only actions without claiming public ratings prove private mastery', async () => {
    const mock = vi.mocked(api).getMockImplementation()!
    const privateResult = clone(result) as any
    privateResult.steps = [{ ...step('A', 0), action: 'read_only_gap', executable_now: false,
      question: { ...clone(q), id: 'private-a', scope: 'resume:owner-a', kind: 'resume_question' } }]
    privateResult.path_ids = ['A']; privateResult.total_count = 1; privateResult.next_cursor = null
    vi.mocked(api).mockImplementation((path, ...args) => path === '/learning-path/compute' ? Promise.resolve(privateResult) as any : mock(path, ...args))
    await render(); await click('生成 / 刷新路径')
    expect(wrapper!.text()).toContain('阅读及公共原题反馈不计入本题掌握证据')
    expect(wrapper!.text()).toContain('先修可执行：否')
    await click('阅读私有题目')
    expect(wrapper!.emitted('open')![0]).toEqual([{ id: 'private-a', kind: 'resume_question', scope: 'resume:owner-a' }])
    expect(calls.some(c => c.path.includes('/ratings') || c.path.includes('/policy/confirm'))).toBe(false)
  })
  it('never emits a late open after the page is unmounted', async () => {
    await render(); await click('生成 / 刷新路径')
    let resolve: (value: unknown) => void = () => {}
    const pending = new Promise(r => { resolve = r })
    const mock = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation((path, ...args) => path === '/learning-path/open/validate' ? pending as any : mock(path, ...args))
    const old = wrapper!
    await old.findAll('button').find(b => b.text() === '打开题目练习')!.trigger('click')
    old.unmount(); wrapper = undefined; resolve({ allowed: true }); await flushPromises()
    expect(old.emitted('open')).toBeUndefined()
  })
})
