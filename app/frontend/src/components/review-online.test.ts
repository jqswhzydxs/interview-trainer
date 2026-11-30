import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import RatingPanel from './RatingPanel.vue'
import ReviewPolicyPanel from './ReviewPolicyPanel.vue'
import RestoreConfirmation from './RestoreConfirmation.vue'
import { useReviewStore } from '../stores/review'
import type { QuestionReviewState } from '../review/types'

const state: QuestionReviewState = {
  question_uid: 'q-one', local_day: '2026-11-29', timezone: 'Asia/Singapore',
  policy: { profile_id: 'fsrs-test', profile_hash: 'hash', policy_revision: 1 },
  question_facts_hash: 'facts', active_rating: null, last_rating: null,
  counts: { success_days: 3, effective_rating_days: 2 },
  schedule: { due_day: '2026-11-30', converted: true, reason_codes: [], overdue_days: 0 },
  undo_effects: { checkin: [], forget: [] },
}
describe('explicit four level feedback', () => {
  it('does not rate on mount and exposes four deliberate feedback choices', async () => {
    const wrapper = mount(RatingPanel, { props: { state, busy: false } })
    expect(wrapper.emitted('rate')).toBeUndefined()
    expect(wrapper.text()).toContain('成功天数 3')
    expect(wrapper.text()).toContain('有效评分天数 2')
    await wrapper.get('[data-rating="1"]').trigger('click')
    expect(wrapper.emitted('rate')).toEqual([[1]])
  })
  it('shows today rating with deliberate replacement and retraction after a refresh', async () => {
    const wrapper = mount(RatingPanel, { props: { state: { ...state, active_rating: { event_id: 'old', rating: 2, local_day: state.local_day } }, busy: false } })
    expect(wrapper.text()).toContain('今日评分：困难')
    expect(wrapper.find('[data-rating="3"]').exists()).toBe(false)
    await wrapper.get('[data-action="edit-rating"]').trigger('click')
    await wrapper.get('[data-rating="3"]').trigger('click')
    expect(wrapper.emitted('rate')).toEqual([[3]])
    await wrapper.get('[data-action="retract-rating"]').trigger('click')
    expect(wrapper.emitted('retract')).toHaveLength(1)
  })
  it('disables all scoring while a request is uncertain and offers the same request retry', async () => {
    const wrapper = mount(RatingPanel, { props: { state, busy: false, pending: true } })
    expect(wrapper.get('[data-rating="1"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-action="retry-rating"]').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
    expect(wrapper.emitted('rate')).toBeUndefined()
  })
})

describe('explicit policy and restore confirmation', () => {
  it('shows policy differences and first Again fixed losses before enabling confirmation', async () => {
    const pinia = createPinia(); setActivePinia(pinia)
    const store = useReviewStore()
    store.capabilities = { typed_rating: true, queue_schema: 1, business_backup_versions: [1, 2, 3], restore: null,
      policy: state.policy, profiles: { fixed: { id: 'fixed', config: {}, config_hash: 'fixed-hash' }, fsrs: { id: 'fsrs-test', config: {}, config_hash: 'hash' } } }
    store.preview = { preview_token: 'token', preview_digest: 'digest', loss_digest: 'loss', losses: ['q-first-again'],
      changes: [{ question_uid: 'q-one', before: '2026-11-30', after: null, converted: false }],
      unconverted: 1, due_distribution: {}, generated_at: 'now', expires_at: 'later', local_day: state.local_day,
      source_policy: state.policy, target_policy: { profile_id: 'fixed', profile_hash: 'fixed-hash', policy_revision: 2 } }
    const confirm = vi.spyOn(store, 'confirmPolicy').mockResolvedValue()
    const wrapper = mount(ReviewPolicyPanel, { global: { plugins: [pinia] } })
    expect(wrapper.text()).toContain('q-first-again')
    expect(wrapper.text()).toContain('首次“忘记”')
    expect(wrapper.get('[data-action="confirm-policy"]').attributes('disabled')).toBeDefined()
    await wrapper.get('input[type="checkbox"]').setValue(true)
    await wrapper.get('[data-action="confirm-policy"]').trigger('click')
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('2026-11-30')
  })
  it('renders the current restore identity without confirming it on mount', async () => {
    const wrapper = mount(RestoreConfirmation, { props: {
      context: { restore_id: 'restore-new', archive_sha256: 'archive-hash', status: 'pending', source_policy: state.policy }, busy: false,
    } })
    expect(wrapper.text()).toContain('只读')
    expect(wrapper.text()).toContain('restore-new')
    expect(wrapper.emitted('confirm')).toBeUndefined()
    expect(wrapper.get('button').attributes('disabled')).toBeDefined()
    await wrapper.get('input').setValue(true)
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('confirm')).toHaveLength(1)
  })
})
