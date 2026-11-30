<script setup lang="ts">
import { ref, watch } from 'vue'
import type { QuestionReviewState, Rating } from '../review/types'
import { ratingLabels, reasonLabel } from '../review/types'
const props = defineProps<{ state: QuestionReviewState; busy: boolean; pending?: boolean; readonly?: boolean }>()
defineEmits<{ rate: [rating: Rating]; retract: []; retry: []; cancel: [] }>()
const editing = ref(false)
watch(() => props.state, () => { editing.value = false })
const ratings: Rating[] = [1, 2, 3, 4]
</script>
<template>
  <section class="checkin-panel rating-panel" aria-label="学习评分">
    <div>
      <strong>学习反馈 · FSRS 自适应复习</strong>
      <p>成功天数 {{ state.counts.success_days }} · 有效评分天数 {{ state.counts.effective_rating_days }}</p>
      <p v-if="state.schedule.due_day">下次复习 {{ state.schedule.due_day }}<span v-if="state.schedule.overdue_days"> · 逾期 {{ state.schedule.overdue_days }} 天</span></p>
      <p v-else>尚无复习计划，请根据这次回忆情况评分。</p>
      <p v-if="state.schedule.reason_codes.length" class="muted">{{ state.schedule.reason_codes.map(reasonLabel).join(' · ') }}</p>
      <p v-if="state.active_rating" role="status">今日评分：{{ ratingLabels[state.active_rating.rating] }}</p>
      <p v-else-if="state.last_rating" class="muted">上次评分：{{ state.last_rating.local_day }} · {{ ratingLabels[state.last_rating.rating] }}</p>
    </div>
    <div class="checkin-actions rating-actions">
      <template v-if="!state.active_rating || editing">
        <button v-for="rating in ratings" :key="rating" type="button" :data-rating="rating" :disabled="busy || pending || readonly" @click="$emit('rate', rating)">{{ ratingLabels[rating] }}</button>
      </template>
      <button v-if="state.active_rating" type="button" data-action="edit-rating" :disabled="busy || pending || readonly" @click="editing = !editing">{{ editing ? '取消改分' : '修改今日评分' }}</button>
      <button v-if="state.active_rating" type="button" data-action="retract-rating" :disabled="busy || pending || readonly" @click="$emit('retract')">撤销今日评分</button>
      <template v-if="pending">
        <p role="status">上次请求结果尚未确认；重试会使用同一请求，不会重复评分。</p>
        <button type="button" data-action="retry-rating" :disabled="busy || readonly" @click="$emit('retry')">重试原评分请求</button>
        <button type="button" :disabled="busy || readonly" @click="$emit('cancel')">取消重试并刷新</button>
      </template>
    </div>
    <small class="muted">评分用于复习安排；“待巩固 / 已掌握”由你单独标记。查看答案和切换题目不会评分。</small>
  </section>
</template>
<style scoped>
.rating-panel { flex-wrap: wrap; gap: 1rem; align-items: start; }
.rating-panel small { flex-basis: 100%; }
.rating-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
</style>
