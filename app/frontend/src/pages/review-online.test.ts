import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import ReviewPlanPage from './ReviewPlanPage.vue'
import { useReviewStore } from '../stores/review'
import { useLearningStore } from '../stores/learning'
import type { QueueItem } from '../review/types'

describe('complete explainable review queue', () => {
  it('keeps every queue item reachable through twelve item pages and separates orphan history', async () => {
    const pinia = createPinia(); setActivePinia(pinia)
    const review = useReviewStore(), learning = useLearningStore()
    learning.view = 'review'
    const items = Array.from({ length: 25 }, (_, index) => ({ id: `q-${index}`, question_uid: `q-${index}`, title: `题目 ${index}`, orphan: false, openable: true,
      due_day: '2026-11-29', overdue_days: 0, reason_codes: ['DUE_TODAY'], profile_id: 'fsrs', profile_hash: 'hash',
      counts: { success_days: 2, effective_rating_days: 3 }, schedule: { converted: true } })) as QueueItem[]
    learning.pool = items.map(item => ({ id: item.id, title: item.title, module: 'all', frequency: '' }))
    review.queues.due = { schema_version: 1, generated_at: '', local_day: '2026-11-29', policy: { profile_id: 'fsrs', profile_hash: 'hash', policy_revision: 1 },
      catalog_hash: '', facts_hash: '', total: 26, actionable_total: 25, queue_hash: '', items,
      orphan_history: [{ ...items[0]!, id: 'orphan', title: '已归档题目', orphan: true, openable: false }] }
    const wrapper = mount(ReviewPlanPage, { global: { plugins: [pinia], stubs: { StudyWorkspace: true, ReviewPolicyPanel: true } } })
    expect(wrapper.findAll('.review-list > button')).toHaveLength(12)
    expect(wrapper.text()).toContain('成功天数 2')
    expect(wrapper.text()).toContain('有效评分天数 3')
    expect(wrapper.text()).toContain('今日到期')
    const next = () => wrapper.findAll('.pagination button')[1]!
    await next().trigger('click'); await next().trigger('click')
    expect(wrapper.findAll('.review-list > button')).toHaveLength(1)
    expect(wrapper.find('.review-list').text()).toContain('题目 24')
    expect(wrapper.get('[data-orphan="orphan"]').attributes('disabled')).toBeDefined()
  })
})
