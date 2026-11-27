<script setup lang="ts">
import { computed, ref } from 'vue'
import StudyWorkspace from '../components/StudyWorkspace.vue'
import { useReviewStore } from '../stores/review'
import { useLearningStore } from '../stores/learning'
import { useUiStore } from '../stores/ui'
const review = useReviewStore(),
  learning = useLearningStore(),
  ui = useUiStore(),
  page = ref(0)
const entries = computed(() => {
  const ids = new Set(learning.pool.map((q) => q.id))
  return (learning.pref.filters.due ? review.data.due : review.data.planned).filter(
    (e) => e.orphan || ids.has(e.id),
  )
})
function choosePlan(due: boolean) {
  page.value = 0
  return ui.run(() => learning.filter({ due }))
}
</script>
<template>
  <main class="review-overview">
    <div class="review-heading">
      <div>
        <h2>复习安排</h2>
      </div>
      <div class="segmented">
        <button :aria-pressed="learning.pref.filters.due" @click="choosePlan(true)">
          到期 {{ review.data.due.length }}</button
        ><button :aria-pressed="!learning.pref.filters.due" @click="choosePlan(false)">
          全部计划 {{ review.data.planned.length }}
        </button>
      </div>
    </div>
    <div class="review-list">
      <button
        v-for="entry in entries.slice(page * 12, (page + 1) * 12)"
        :key="entry.id"
        :disabled="entry.orphan"
        :class="{ selected: entry.id === learning.current?.id }"
        @click="ui.run(() => learning.open(entry.id))"
      >
        <span
          >{{ entry.title
          }}<small>{{
            entry.orphan ? '历史记录已保留，当前题库不存在' : '累计 ' + entry.count + ' 次'
          }}</small></span
        ><span
          >{{ entry.nextDate
          }}<small v-if="entry.overdueDays">逾期 {{ entry.overdueDays }} 天</small></span
        >
      </button>
      <p v-if="!entries.length">
        {{
          review.data.planned.length
            ? '当前筛选下没有复习题目。'
            : '暂无复习计划'
        }}
      </p>
    </div>
    <div v-if="entries.length > 12" class="pagination">
      <button :disabled="page === 0" @click="page--">上一页</button
      ><span>{{ page + 1 }} / {{ Math.ceil(entries.length / 12) }}</span
      ><button :disabled="(page + 1) * 12 >= entries.length" @click="page++">下一页</button>
    </div>
  </main>
  <StudyWorkspace />
</template>
