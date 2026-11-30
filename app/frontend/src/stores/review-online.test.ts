import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useReviewStore } from './review'

const policy = { profile_id: 'fsrs-test', profile_hash: 'fsrs-hash', policy_revision: 3 }
const state = (active: unknown = null, hash = 'facts-1') => ({
  question_uid: 'q-one', local_day: '2026-11-29', timezone: 'Asia/Singapore', policy,
  question_facts_hash: hash, active_rating: active, last_rating: active,
  counts: { success_days: 2, effective_rating_days: 1 },
  schedule: { due_day: '2026-11-30', converted: true, reason_codes: ['rated'], overdue_days: 0 },
  undo_effects: { checkin: [], forget: [] },
})
const capabilities = {
  typed_rating: true, queue_schema: 1, business_backup_versions: [1, 2, 3], policy, restore: null,
  profiles: { fixed: { id: 'fixed-test', config: {}, config_hash: 'fixed-hash' }, fsrs: { id: 'fsrs-test', config: {}, config_hash: 'fsrs-hash' } },
}
const ok = (data: unknown) => new Response(JSON.stringify(data), { status: 200 })

describe('online review commands', () => {
  beforeEach(() => { setActivePinia(createPinia()); vi.restoreAllMocks() })

  it('reads fresh state without recording a rating', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(ok(state()))
    const store = useReviewStore()
    await store.loadState('q-one')
    expect(store.states['q-one']?.question_facts_hash).toBe('facts-1')
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch.mock.calls[0]?.[1]?.method).toBe('GET')
  })

  it('keeps an uncertain rating request immutable on retry and rereads current state', async () => {
    let fail = true
    const bodies: string[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
      if (String(url).endsWith('/state')) return ok(state(null, bodies.length ? 'facts-2' : 'facts-1'))
      bodies.push(String(init?.body))
      if (fail) { fail = false; throw new TypeError('network interrupted') }
      return ok({ changed: true, event_ids: ['event-1'], state: state(null, 'old-receipt') })
    })
    const store = useReviewStore()
    store.capabilities = capabilities
    await store.loadState('q-one')
    await expect(store.submitRating('q-one', 3)).rejects.toThrow('network interrupted')
    expect(store.pendingRatings['q-one']).toBeDefined()
    await store.retryRating('q-one')
    expect(bodies[0]).toBe(bodies[1])
    expect(JSON.parse(bodies[0]!)).toMatchObject({ rating: 3, observed_local_day: '2026-11-29', expected_question_facts_hash: 'facts-1', expected_policy_revision: 3 })
    expect(JSON.parse(bodies[0]!).request_key).toBeTruthy()
    expect(store.states['q-one']?.question_facts_hash).toBe('facts-2')
    expect(store.pendingRatings['q-one']).toBeUndefined()
  })

  it('uses the active event after a refresh for replacement and retracts without a rating field', async () => {
    const requests: { path: string; body: any }[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
      if (String(url).endsWith('/state')) return ok(state({ event_id: 'existing', rating: 2, local_day: '2026-11-29' }))
      requests.push({ path: String(url), body: JSON.parse(String(init?.body)) })
      return ok({ changed: true, event_ids: ['new'], state: state() })
    })
    const store = useReviewStore(); store.capabilities = capabilities
    await store.loadState('q-one')
    await store.submitRating('q-one', 4)
    await store.retractRating('q-one')
    expect(requests[0]?.path).toBe('/api/review/q-one/ratings/existing/replace')
    expect(requests[1]?.path).toBe('/api/review/q-one/ratings/existing/retract')
    expect(requests[1]?.body).not.toHaveProperty('rating')
    expect(requests[0]?.body.request_key).not.toBe(requests[1]?.body.request_key)
  })

  it('refreshes a stale conflict without replaying the user intent', async () => {
    let reads = 0, writes = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
      if (String(url).endsWith('/state')) return ok(state(null, `facts-${++reads}`))
      writes++
      return new Response(JSON.stringify({ detail: '状态变化，请重新选择', code: 'stale_question', retryable: false }), { status: 409 })
    })
    const store = useReviewStore(); store.capabilities = capabilities
    await store.loadState('q-one')
    await expect(store.submitRating('q-one', 1)).rejects.toThrow('状态变化')
    expect(writes).toBe(1)
    expect(store.states['q-one']?.question_facts_hash).toBe('facts-2')
    expect(store.pendingRatings['q-one']).toBeUndefined()
  })

  it('rejects new typed ratings in fixed mode and legacy actions in FSRS mode', async () => {
    const store = useReviewStore(); store.capabilities = capabilities
    const fetch = vi.spyOn(globalThis, 'fetch')
    await expect(store.act('q-one', 'checkin')).rejects.toThrow('四级评分')
    store.capabilities = { ...capabilities, policy: { ...policy, profile_id: 'fixed-test' } }
    await expect(store.submitRating('q-one', 3)).rejects.toThrow('固定间隔')
    expect(fetch).not.toHaveBeenCalled()
  })

  it('loads and confirms the exact current restore context explicitly', async () => {
    const restore = { restore_id: 'restore-new', archive_sha256: 'archive-hash', status: 'pending', source_policy: policy }
    const posts: any[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
      if (String(url).endsWith('/capabilities')) return ok({ ...capabilities, restore })
      if (String(url).endsWith('/restore/confirm')) { posts.push(JSON.parse(String(init?.body))); return ok({ ...restore, status: 'confirmed' }) }
      if (String(url).endsWith('/restore')) return ok({ ...restore, status: posts.length ? 'confirmed' : 'pending' })
      throw new Error(String(url))
    })
    const store = useReviewStore(); await store.loadCapabilities()
    expect(store.readOnly).toBe(true)
    expect(posts).toHaveLength(0)
    await expect(store.submitRating('q-one', 2)).rejects.toThrow('恢复')
    await store.confirmRestore()
    expect(posts[0]).toMatchObject({ restore_id: 'restore-new', archive_sha256: 'archive-hash' })
    expect(store.readOnly).toBe(false)
  })
})
