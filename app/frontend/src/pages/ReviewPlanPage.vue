<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StudyWorkspace from '../components/StudyWorkspace.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import ReviewPolicyPanel from '../components/ReviewPolicyPanel.vue'
import { reasonLabel } from '../review/types'
import { useReviewStore } from '../stores/review'
import { useLearningStore } from '../stores/learning'
import { useUiStore } from '../stores/ui'
const review = useReviewStore(),
  learning = useLearningStore(),
  ui = useUiStore(),
  page = ref(0)
const queue = computed(() => review.queues[learning.pref.filters.due ? 'due' : 'planned'])
const entries = computed(() => {
  const ids = new Set(learning.pool.map((q) => q.id))
  return (queue.value?.items || []).filter((e) => ids.has(e.id))
})
watch(entries, () => { page.value = Math.min(page.value, Math.max(0, Math.ceil(entries.value.length / 12) - 1)) })
function choosePlan(due: boolean) {
  page.value = 0
  return ui.run(() => learning.filter({ due }))
}
</script>
<template>
  <main class="review-overview">
    <ReviewPolicyPanel />
    <div class="review-heading">
      <div>
        <h2>复习安排</h2>
      </div>
      <SegmentedControl
        :model-value="learning.pref.filters.due"
        label="复习范围"
        :options="[
          { value: true, label: `到期 ${review.queues.due?.actionable_total || 0}` },
          { value: false, label: `全部计划 ${review.queues.planned?.actionable_total || 0}` },
        ]"
        @update:model-value="choosePlan"
      />
    </div>
    <p v-if="queue" class="muted">当前筛选 {{ entries.length }} 道 / 可复习 {{ queue.actionable_total }} 道 · 历史孤立 {{ queue.orphan_history.length }} 道 · {{ queue.policy.profile_id }} · 策略版本 {{ queue.policy.policy_revision }}</p>
    <div class="review-list">
      <button
        v-for="entry in entries.slice(page * 12, (page + 1) * 12)"
        :key="entry.id"
        :disabled="!entry.openable || entry.orphan"
        :class="{ selected: entry.id === learning.current?.id }"
        @click="ui.run(() => learning.open(entry.id))"
      >
        <span
          >{{ entry.title
          }}<small>{{
            '成功天数 ' + entry.counts.success_days + ' · 有效评分天数 ' + entry.counts.effective_rating_days
          }}</small></span
        ><span
          >{{ entry.due_day
          }}<small v-if="entry.overdue_days">逾期 {{ entry.overdue_days }} 天</small><small>{{ entry.reason_codes.map(reasonLabel).join(' · ') }}</small><small>{{ entry.profile_id }} · {{ entry.schedule_source === 'fsrs' ? '明确评分计划' : entry.schedule_source === 'fixed-shadow' ? '四级反馈兼容投影' : '旧计划过渡' }}</small></span
        >
      </button>
      <p v-if="!entries.length">
        {{ review.queues.planned?.total ? '当前筛选下没有复习题目。' : '暂无复习计划' }}
      </p>
    </div>
    <details v-if="queue?.orphan_history.length" class="orphan-history"><summary>历史孤立记录（{{ queue.orphan_history.length }}，不可打开）</summary><ul><li v-for="entry in queue.orphan_history" :key="entry.id"><button type="button" :data-orphan="entry.id" disabled>{{ entry.title }} · {{ entry.due_day }} · 成功天数 {{ entry.counts.success_days }} · 有效评分天数 {{ entry.counts.effective_rating_days }}</button></li></ul></details>
    <div v-if="entries.length > 12" class="pagination">
      <button :disabled="page === 0" @click="page--">上一页</button
      ><span>{{ page + 1 }} / {{ Math.ceil(entries.length / 12) }}</span
      ><button :disabled="(page + 1) * 12 >= entries.length" @click="page++">下一页</button>
    </div>
  </main>
  <StudyWorkspace />
</template>
