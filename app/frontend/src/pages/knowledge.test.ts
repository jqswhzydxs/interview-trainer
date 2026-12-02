import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { api, ApiError } from '../api/client'
import KnowledgePage from './KnowledgePage.vue'
import { useKnowledgeStore } from '../stores/knowledge'
import AppNavigation from '../components/AppNavigation.vue'

vi.mock('../api/client', async importOriginal => {
  const original = await importOriginal<typeof import('../api/client')>()
  return { ...original, api: vi.fn() }
})

const entity = {
  id: 'k-transactions', scope: 'public', kind: 'knowledge', external_id: null,
  revision: { id: 'er-1', ordinal: 1, hash: 'exact-entity-hash', payload: {
    name: '事务', domain: '数据库', aliases: ['transaction'], active: true, merge_to: null,
    sources: [{ kind: 'manual', reference: '公开示例 §1', text: '事务确保操作的原子性。', content_hash: 'source-hash' }], prepared_by_kind: 'ai',
  } }, review: null,
}
const relation = {
  id: 'rel-1', scope: 'public', type: 'covers', from_id: 'q-1', to_id: 'k-transactions',
  revision: { id: 'rr-1', ordinal: 1, hash: 'exact-relation-hash', payload: {
    action: 'assert', sources: [{ kind: 'manual', reference: '示例题 L2', text: '解释事务。' }],
    reason: '题面明确询问事务', endpoint_revisions: { from: 'er-q', to: 'er-1' }, prepared_by_kind: 'ai',
  } }, review: null,
  bound_endpoints: {
    from: { ...entity, id: 'q-1', revision: { ...entity.revision, id: 'er-q', payload: { ...entity.revision.payload, name: 'q-1' } } },
    to: entity,
  }, public_base_release_id: 'bound-public-release',
}
const preview = {
  scope: 'public', mode: 'publish', head_revision: 3, active_release_id: null, public_base_release_id: null,
  entity_revision_ids: ['er-1'], relation_revision_ids: [], rollback_release_id: null,
  input_hash: 'input-hash', preview_digest: 'preview-hash', changes: { added_entities: 1 }, impacts: ['旧学习记录不变'],
  graph: { entities: [entity], relations: [], unavailable: [] },
}
const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value))
let enabled = true, testMode = false, conflict = false
let wrapper: VueWrapper | undefined
const calls: { path: string; body: any }[] = []

beforeEach(() => {
  setActivePinia(createPinia())
  enabled = true; testMode = false; conflict = false; calls.length = 0
  vi.mocked(api).mockReset().mockImplementation(async (path, body) => {
    calls.push({ path, body: body ? clone(body) : undefined })
    if (path === '/knowledge/capabilities') return { enabled, schema_ready: true, test_mode: testMode, normalization_version: 'n1', rule_version: 'r1' } as any
    if (path === '/resumes') return [{ id: 'resume-a', display_name: '公开合成简历' }] as any
    const privateScope = path.includes('resume%3Aresume-a')
    const scope = privateScope ? 'resume:resume-a' : 'public'
    if (path.startsWith('/knowledge/candidates?')) return { scope, head_revision: 3, active_release_id: null,
      entities: privateScope ? [] : clone([entity]), relations: privateScope ? [] : clone([relation]), public_entities: privateScope ? clone([entity]) : [] } as any
    if (path.startsWith('/knowledge/releases?')) return { items: [{ id: 'release-1', scope, parent_id: null, public_base_release_id: null, hash: 'release-hash', created_at: '2026-11-30T00:00:00Z' }], active_release_id: null, head_revision: 3 } as any
    if (path.startsWith('/knowledge/source-options?')) return { questions: [{ id: privateScope ? 'rq-1' : 'q-uid-1', title: '事务题面', kind: privateScope ? 'resume_question' : 'question' }] } as any
    if (path.startsWith('/knowledge?')) return { scope, head_revision: 3, active_release_id: null, public_base_release_id: null, entities: [], relations: [], unavailable: [], historical: path.includes('release_id=') } as any
    if (path === '/knowledge/publish/preview') return clone({ ...preview, ...(body as any).rollback_release_id ? { mode: 'rollback', rollback_release_id: (body as any).rollback_release_id } : {} }) as any
    if (path === '/knowledge/publish/confirm' && conflict) throw new ApiError('预览已过期，请重新预览', 409)
    return {} as any
  })
})
afterEach(() => { wrapper?.unmount(); wrapper = undefined })
async function render() { wrapper = mount(KnowledgePage, { global: { plugins: [createPinia()] } }); await flushPromises(); return wrapper }
async function click(text: string) {
  const button = wrapper!.findAll('button').find(button => button.text() === text)
  expect(button, `button ${text}`).toBeDefined()
  await button!.trigger('click'); await flushPromises()
}

describe('knowledge review boundaries', () => {
  it('hides navigation unless enabled and never loads candidates with the feature off', async () => {
    const nav = mount(AppNavigation, { props: { page: 'all', due: 0, knowledgeEnabled: false } })
    expect(nav.text()).not.toContain('知识关系')
    await nav.setProps({ knowledgeEnabled: true })
    expect(nav.text()).toContain('知识关系')
    nav.unmount()
    enabled = false; await render()
    expect(wrapper!.text()).toContain('知识关系功能未启用')
    expect(calls.some(call => call.path.startsWith('/knowledge/candidates'))).toBe(false)
  })

  it('shows evidence and requires explicit attestation before reviewing the exact entity revision', async () => {
    await render()
    expect(calls.some(call => call.path === '/knowledge/reviews')).toBe(false)
    await wrapper!.get('[data-entity-id="k-transactions"] [data-action="review"]').trigger('click')
    await flushPromises()
    expect(wrapper!.get('[data-testid="knowledge-review"]').text()).toContain('事务确保操作的原子性。')
    expect(wrapper!.text()).toContain('exact-entity-hash')
    await wrapper!.get('#knowledge-reviewer').setValue('真实审核人')
    await wrapper!.get('#knowledge-review-reason').setValue('已核对公开原文')
    const submit = wrapper!.get('[data-testid="submit-review"]')
    expect(submit.attributes('disabled')).toBeDefined()
    await wrapper!.get('#knowledge-review-confirmed').setValue(true)
    await submit.trigger('submit'); await flushPromises()
    const review = calls.find(call => call.path === '/knowledge/reviews')!
    expect(review.body).toMatchObject({ scope: 'public', target_kind: 'entity', revision_id: 'er-1', expected_hash: 'exact-entity-hash', decision: 'accept', reviewer_label: '真实审核人', confirmed: true })
    expect(review.body.actor_kind).toBeUndefined()
  })

  it('labels server test mode and reviews relation direction and endpoint revisions separately', async () => {
    testMode = true; await render()
    expect(wrapper!.get('[data-testid="test-review-banner"]').text()).toContain('测试模拟审核')
    await wrapper!.get('[data-relation-id="rel-1"] [data-action="review"]').trigger('click'); await flushPromises()
    const panel = wrapper!.get('[data-testid="knowledge-review"]')
    expect(panel.text()).toContain('q-1 → 事务')
    expect(panel.text()).toContain('er-q')
    expect(panel.text()).toContain('er-1')
    expect((wrapper!.get('#knowledge-reviewer').element as HTMLInputElement).value).toContain('测试模拟')
    await wrapper!.get('#knowledge-review-reason').setValue('合成工程场景')
    await wrapper!.get('#knowledge-review-confirmed').setValue(true)
    await wrapper!.get('[data-testid="submit-review"]').trigger('submit'); await flushPromises()
    expect(calls.find(call => call.path === '/knowledge/reviews')!.body).toMatchObject({ target_kind: 'relation', revision_id: 'rr-1', expected_hash: 'exact-relation-hash' })
  })

  it('keeps bound endpoint names and versions when a newer candidate has another meaning', async () => {
    await render()
    const store = useKnowledgeStore()
    store.candidates!.entities[0]!.revision.payload.name = 'UNREVIEWED_NEW_NAME'
    await wrapper!.get('[data-relation-id="rel-1"] [data-action="review"]').trigger('click'); await flushPromises()
    const panel = wrapper!.get('[data-testid="knowledge-review"]')
    expect(panel.text()).toContain('q-1 → 事务')
    expect(panel.text()).not.toContain('UNREVIEWED_NEW_NAME')
    expect(panel.text()).toContain('bound-public-release')
    expect(panel.text()).toContain('领域 数据库')
    expect(panel.text()).toContain('别名 transaction')
  })

  it('renders final withdrawal and rollback removal with exact before/after revisions', async () => {
    await render()
    vi.mocked(api).mockResolvedValueOnce({ ...preview, mode: 'rollback', changes: { entries: [{
      kind: 'relation', id: relation.id, action: 'remove', operation: 'rollback',
      old_revision_id: 'rr-withdrawn', new_revision_id: null, before: relation, after: null,
    }] } } as any)
    await click('预览发布')
    const change = wrapper!.get('[data-change-id="rel-1"]')
    expect(change.text()).toContain('回滚 · 移除')
    expect(change.text()).toContain('旧修订 rr-withdrawn → 新修订 无')
    expect(change.text()).toContain('q-1 → 事务')
    expect(change.text()).toContain('解释事务。')
  })

  it('clears review and preview when switching scope and requests only the chosen private scope', async () => {
    await render(); await click('预览发布')
    expect(wrapper!.find('[data-testid="release-preview"]').exists()).toBe(true)
    await wrapper!.get('#knowledge-scope').setValue('resume:resume-a'); await flushPromises()
    expect(wrapper!.find('[data-testid="release-preview"]').exists()).toBe(false)
    expect(wrapper!.find('[data-testid="knowledge-review"]').exists()).toBe(false)
    expect(wrapper!.find('[data-entity-id="k-transactions"]').exists()).toBe(false)
    const lastCandidates = calls.filter(call => call.path.startsWith('/knowledge/candidates')).at(-1)!
    expect(lastCandidates.path).toBe('/knowledge/candidates?scope=resume%3Aresume-a')
    expect(wrapper!.text()).toContain('私有')
  })

  it('posts the whole preview and forces re-preview after stale confirmation', async () => {
    await render(); await click('预览发布')
    await wrapper!.get('#knowledge-publish-reviewer').setValue('发布核对人')
    await wrapper!.get('#knowledge-publish-confirmed').setValue(true)
    conflict = true
    await click('确认发布')
    expect(calls.find(call => call.path === '/knowledge/publish/confirm')!.body.preview).toEqual(preview)
    expect(wrapper!.text()).toContain('预览已过期')
    expect(wrapper!.find('[data-testid="release-preview"]').exists()).toBe(false)
    expect(calls.filter(call => call.path === '/knowledge/publish/confirm')).toHaveLength(1)
  })

  it('saves aliases as a candidate and keeps merge and inactive changes on the same stable identity', async () => {
    const normal = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async (path, ...args) => {
      const result = await normal(path, ...args)
      if (path === '/knowledge/candidates?scope=public') (result as any).entities.push({ ...clone(entity), id: 'k-canonical', revision: { ...clone(entity.revision), id: 'er-2', payload: { ...clone(entity.revision.payload), name: '事务规范名称' } } })
      return result
    })
    await render(); await click('新增节点')
    await wrapper!.get('#knowledge-name').setValue('原子性')
    await wrapper!.get('#knowledge-domain').setValue('数据库')
    await wrapper!.get('#knowledge-aliases').setValue('atomicity\n原子操作')
    await wrapper!.get('#knowledge-reference').setValue('公开文档 L1')
    await wrapper!.get('#knowledge-evidence').setValue('事务具有原子性。')
    await wrapper!.get('[data-testid="entity-form"]').trigger('submit'); await flushPromises()
    expect(calls.find(call => call.path === '/knowledge/entities')!.body).toMatchObject({ scope: 'public', kind: 'knowledge', payload: {
      name: '原子性', domain: '数据库', aliases: ['atomicity', '原子操作'], active: true, merge_to: null,
      sources: [{ kind: 'manual', reference: '公开文档 L1', text: '事务具有原子性。' }],
    } })
    await wrapper!.get('[data-entity-id="k-transactions"] button').trigger('click'); await flushPromises()
    await wrapper!.get('#knowledge-name').setValue('数据库事务')
    await wrapper!.get('#knowledge-active').setValue(false)
    await wrapper!.get('#knowledge-merge').setValue('k-canonical')
    expect(wrapper!.get('[data-testid="entity-form"]').text()).toContain('exact-entity-hash')
    await wrapper!.get('[data-testid="entity-form"]').trigger('submit'); await flushPromises()
    expect(calls.find(call => call.path === '/knowledge/entities/k-transactions/revisions')!.body).toMatchObject({ expected_revision_id: 'er-1', payload: { name: '数据库事务', active: false, merge_to: 'k-canonical' } })
    expect(calls.some(call => call.path === '/knowledge/reviews')).toBe(false)
  })

  it('creates a relation then submits withdrawal as a new unreviewed revision', async () => {
    const normal = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async (path, ...args) => {
      const result = await normal(path, ...args)
      if (path === '/knowledge/candidates?scope=public') (result as any).entities.push({ ...clone(entity), id: 'k-atomicity' })
      return result
    })
    await render(); await click('新增关系')
    await wrapper!.get('#knowledge-from').setValue('k-transactions')
    await wrapper!.get('#knowledge-to').setValue('k-atomicity')
    await wrapper!.get('#knowledge-relation-type').setValue('related_to')
    await wrapper!.get('#knowledge-relation-reason').setValue('事务与原子性相关')
    await wrapper!.get('[data-testid="relation-form"]').trigger('submit'); await flushPromises()
    expect(calls.find(call => call.path === '/knowledge/relations')!.body).toMatchObject({ scope: 'public', type: 'related_to', from_id: 'k-transactions', to_id: 'k-atomicity', sources: [] })
    await click('撤回候选')
    await wrapper!.get('#knowledge-relation-reason').setValue('原始证据不足，撤回')
    await wrapper!.get('[data-testid="relation-form"]').trigger('submit'); await flushPromises()
    expect(calls.find(call => call.path === '/knowledge/relations/rel-1/revisions')!.body).toMatchObject({ expected_revision_id: 'rr-1', action: 'withdraw', reason: '原始证据不足，撤回' })
    expect(calls.some(call => call.path === '/knowledge/reviews')).toBe(false)
  })

  it('keeps published unavailable reasons visible and confirms rollback through a fresh preview', async () => {
    const normal = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async (path, ...args) => {
      const result = await normal(path, ...args)
      if (path.startsWith('/knowledge?')) return { ...(result as any), unavailable: [{ ...relation, usable: false, reasons: ['SOURCE_CHANGED'], canonical_from: 'q-1', canonical_to: 'k-transactions' }] }
      return result
    })
    await render(); await click('已发布关系')
    expect(wrapper!.text()).toContain('当前不可用 1')
    expect(wrapper!.text()).toContain('SOURCE_CHANGED')
    await click('版本历史'); await click('查看此版本')
    expect(calls.some(call => call.path === '/knowledge?scope=public&release_id=release-1')).toBe(true)
    await click('版本历史'); await click('预览回滚')
    expect(calls.find(call => call.path === '/knowledge/publish/preview')!.body).toEqual({ scope: 'public', rollback_release_id: 'release-1' })
    await wrapper!.get('#knowledge-publish-reviewer').setValue('回滚核对人')
    expect(wrapper!.findAll('button').find(button => button.text() === '确认回滚')!.attributes('disabled')).toBeDefined()
    await wrapper!.get('#knowledge-publish-confirmed').setValue(true); await click('确认回滚')
    expect(calls.find(call => call.path === '/knowledge/rollback')!.body).toMatchObject({ scope: 'public', confirmed: true, preview: { mode: 'rollback', rollback_release_id: 'release-1' } })
  })

  it('shows unavailable source reasons for a published node even when it has no relations', async () => {
    const normal = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async (path, ...args) => {
      const result = await normal(path, ...args)
      if (path.startsWith('/knowledge?')) return { ...(result as any), entities: [{ ...clone(entity), usable: false, reasons: ['QUESTION_RETIRED'], canonical_id: 'k-canonical' }] }
      return result
    })
    await render(); await click('已发布关系')
    const node = wrapper!.get('[data-published-entity="k-transactions"]')
    expect(node.text()).toContain('当前不可用')
    expect(node.text()).toContain('QUESTION_RETIRED')
    expect(node.text()).toContain('k-canonical')
    expect(wrapper!.findAll('[data-published-relation]')).toHaveLength(0)
  })

  it.each(['reject', 'request_changes'])('records %s without replacing it with accept', async decision => {
    await render()
    await wrapper!.get('[data-entity-id="k-transactions"] [data-action="review"]').trigger('click')
    await wrapper!.get('#knowledge-review-decision').setValue(decision)
    await wrapper!.get('#knowledge-reviewer').setValue('审核人')
    await wrapper!.get('#knowledge-review-reason').setValue('依据不充分')
    await wrapper!.get('#knowledge-review-confirmed').setValue(true)
    await wrapper!.get('[data-testid="knowledge-review"]').trigger('submit'); await flushPromises()
    expect(calls.find(call => call.path === '/knowledge/reviews')!.body.decision).toBe(decision)
  })
})

describe('knowledge store scope races', () => {
  it('ignores an old public response arriving after the private scope has loaded', async () => {
    const store = useKnowledgeStore()
    await store.loadCapabilities()
    let releasePublic!: (value: any) => void
    const normal = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation((path, ...args) => path === '/knowledge/candidates?scope=public'
      ? new Promise(resolve => { releasePublic = resolve }) : normal(path, ...args))
    const old = store.loadScope('public')
    await store.loadScope('resume:resume-a')
    releasePublic({ scope: 'public', entities: [entity], relations: [relation], public_entities: [], head_revision: 3, active_release_id: null })
    await old
    expect(store.scope).toBe('resume:resume-a')
    expect(store.candidates!.entities).toEqual([])
    expect(store.candidates!.scope).toBe('resume:resume-a')
  })

  it('retains an uncertain command for exact retry and blocks crossing into another private scope', async () => {
    const store = useKnowledgeStore(); await store.loadCapabilities(); await store.loadScope('public')
    const normal = vi.mocked(api).getMockImplementation()!
    let attempts = 0
    const sent: any[] = []
    vi.mocked(api).mockImplementation(async (path, body, ...args) => {
      if (path === '/knowledge/reviews') {
        sent.push(clone(body)); attempts += 1
        if (attempts === 1) throw new TypeError('network response lost')
      }
      return normal(path, body, ...args)
    })
    await expect(store.command('/knowledge/reviews', { revision_id: 'er-1', expected_hash: 'exact-entity-hash', confirmed: true })).rejects.toThrow('network response lost')
    expect(store.pending).not.toBeNull()
    await expect(store.loadScope('resume:resume-a')).rejects.toThrow('上次操作结果尚未确认')
    await store.retryPending()
    expect(sent).toHaveLength(2)
    expect(sent[1]).toEqual(sent[0])
    expect(store.pending).toBeNull()
  })
})
