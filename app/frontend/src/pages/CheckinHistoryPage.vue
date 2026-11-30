<script setup lang="ts">
import { computed, ref } from 'vue'
import { useReviewStore } from '../stores/review'
import { ratingLabels } from '../review/types'
const review = useReviewStore(),
  date = ref(review.data.today)
const entries = computed(() => review.data.history[date.value] || [])
defineEmits<{ open: [id: string] }>()
const kinds: Record<string, string> = {
  first: '首次学习',
  review: '正式复习',
  practice: '提前练习',
  relearn: '重新巩固',
  future: '备份中的未来记录',
}
</script>
<template>
  <main tabindex="-1" id="main-content" class="content-panel history-page">
    <div class="panel-heading">
      <div>
        <h2>
          累计打卡
          {{
            Object.values(review.data.history).reduce((n, list) => n + list.length, 0)
          }}
          次
        </h2>
      </div>
      <label>查看日期<input v-model="date" type="date" :max="review.data.today" /></label>
    </div>
    <div class="history-dates">
      <button
        v-for="day in Object.keys(review.data.history).sort().reverse()"
        :key="day"
        :aria-pressed="date === day"
        @click="date = day"
      >
        {{ day }} <span>{{ review.data.history[day]?.length }} 题</span>
      </button>
    </div>
    <h3>
      {{ date }} <span class="muted">· {{ entries.length }} 道题</span>
    </h3>
    <ol v-if="entries.length" class="history-list">
      <li v-for="entry in entries" :key="entry.id">
        <button :disabled="entry.orphan" @click="$emit('open', entry.id)">
          {{ entry.title
          }}<small>{{ entry.orphan ? '当前题库不存在，记录已保留' : kinds[entry.kind] }}</small>
        </button>
      </li>
    </ol>
    <p v-else class="empty-inline">这一天还没有打卡记录。</p>
    <section aria-label="四级评分历史"><h3>四级评分历史 · 有效 {{ review.ratingHistory.filter(e => e.effective).length }} 次</h3>
      <p>评分次数与成功日期数分别统计，改分和撤销保留原事实。</p>
      <ol><li v-for="entry in review.ratingHistory" :key="entry.event_id"><button type="button" :disabled="entry.orphan" @click="$emit('open', entry.question_uid)">{{ entry.title }}</button> · {{ entry.local_day }} · {{ ratingLabels[entry.rating] }} · {{ entry.effective ? '有效' : '已撤销' }}<small>{{ entry.profile_id }}</small></li></ol>
    </section>
  </main>
</template>
