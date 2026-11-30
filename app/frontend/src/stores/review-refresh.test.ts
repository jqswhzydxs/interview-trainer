import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api, setRestoreReadOnly } from '../api/client'
import { useCatalogStore } from './catalog'
import { useLearningStore } from './learning'
import { useReviewStore } from './review'

const fixed = { profile_id: 'fixed', profile_hash: 'fixed-hash', policy_revision: 0 }
const fsrs = { profile_id: 'fsrs', profile_hash: 'fsrs-hash', policy_revision: 1 }
const question = { id: 'q-public', title: 'public', progress: { viewed: false, status: '' }, state: 'active' }
const ok = (data: unknown) => new Response(JSON.stringify(data), { status: 200 })
function server() {
  let changed = false, removed = false, adaptive = false, revision = 0
  const calls: { path: string; method: string }[] = []
  const policy = () => ({ ...(adaptive ? fsrs : fixed), policy_revision: revision })
  const items = () => (changed || adaptive) && !removed ? [question] : []
  const queues = () => ({ items: items(), actionable_total: items().length, total: items().length, orphan_history: [], policy: policy() })
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url).replace('/api', '')
    calls.push({ path, method: init?.method || 'GET' })
    if (path === '/backup/import') { changed = true; return ok({}) }
    if (path === '/sync/publish') { removed = true; return ok({}) }
    if (path === '/review/policy/preview') return ok({ preview_token: 'preview', preview_digest: 'digest', loss_digest: 'loss' })
    if (path === '/review/policy/confirm') { adaptive = !adaptive; revision++; return ok({ changed: true, policy: policy() }) }
    if (path === '/review/capabilities') return ok({ policy: policy(), typed_rating: true, restore: null,
      profiles: { fixed: { id: 'fixed', config_hash: 'fixed-hash' }, fsrs: { id: 'fsrs', config_hash: 'fsrs-hash' } } })
    if (path.startsWith('/review/queue')) return ok(queues())
    if (path === '/review/ratings/history') return ok({ items: changed ? [{ event_id: 'rating', question_uid: question.id, effective: true }] : [] })
    if (path === '/review') return ok({ today: '2026-11-30', due: items(), planned: items(), history: {} })
    if (path === '/review/q-public/state') return removed ? new Response(JSON.stringify({ detail: '题目已归档' }), { status: 404 }) : ok({
      question_uid: question.id, policy: policy(), question_facts_hash: changed ? 'new' : 'old', counts: { success_days: changed ? 1 : 0, effective_rating_days: changed ? 1 : 0 } })
    if (path === '/catalog/bootstrap') return ok({ questions: removed ? [] : [question], nodes: [], topics: [], modules: [], progress: {}, settings: {}, report: {}, todayViewed: 0,
      review: { today: '2026-11-30', due: items(), planned: items(), history: {} } })
    if (path === '/catalog/questions') return ok(items())
    if (path === '/catalog/questions/q-public') return ok(question)
    if (path === '/learning/navigate') return ok({ id: items()[0]?.id || null, index: items().length ? 0 : -1, total: items().length, round: 0 })
    if (path.startsWith('/learning/preferences/')) return ok({})
    throw new Error('Unexpected real store request: ' + path)
  })
  return calls
}

describe('catalog and policy refresh wiring', () => {
  beforeEach(() => { setActivePinia(createPinia()); setRestoreReadOnly(false); vi.restoreAllMocks() })
  it('refreshes queues, history and previously read state through the catalog path', async () => {
    server()
    const catalog = useCatalogStore(), review = useReviewStore()
    await catalog.refresh(); await review.refresh(); await review.loadState(question.id)
    await api('/backup/import', {})
    await catalog.refresh()
    expect(review.queues.due?.actionable_total).toBe(1)
    expect(review.queues.planned?.actionable_total).toBe(1)
    expect(review.ratingHistory.map(e => e.event_id)).toEqual(['rating'])
    expect(review.states[question.id]?.question_facts_hash).toBe('new')
  })
  it('drops a retired cached state on the existing catalog reload path without resetting filters', async () => {
    server()
    const learning = useLearningStore(), review = useReviewStore()
    await review.refresh(); await review.loadState(question.id)
    await learning.enter('all'); await learning.filter({ search: 'public' })
    await api('/sync/publish', {})
    await learning.reloadCatalog()
    expect(review.states[question.id]).toBeUndefined()
    expect(learning.pref.filters.search).toBe('public')
    expect(learning.pool).toEqual([])
  })
  it('reconciles the review pool and position on both policy transitions without extra ratings', async () => {
    const calls = server()
    const catalog = useCatalogStore(), learning = useLearningStore(), review = useReviewStore()
    await catalog.refresh(); await review.refresh(); await learning.enter('review'); await learning.filter({ search: 'public' })
    expect(learning.pool).toEqual([])
    await review.previewPolicy('fsrs'); await review.confirmPolicy()
    expect(learning.pool.map(q => q.id)).toEqual([question.id])
    expect(learning.current?.id).toBe(question.id)
    expect(learning.position).toMatchObject({ total: 1, index: 0 })
    await review.previewPolicy('fixed'); await review.confirmPolicy()
    expect(learning.pool).toEqual([])
    expect(learning.current).toBeNull()
    expect(learning.position.total).toBe(0)
    expect(learning.pref.filters.search).toBe('public')
    expect(calls.filter(c => c.path.includes('/ratings') && c.method !== 'GET')).toEqual([])
    expect(calls.length).toBeLessThan(60)
  })
})
