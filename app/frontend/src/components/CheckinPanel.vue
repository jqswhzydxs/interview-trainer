<script setup lang="ts">
import { CircleCheck } from 'lucide-vue-next'
import type { ReviewSummary } from '../types'
defineProps<{ review: ReviewSummary; busy: boolean }>()
defineEmits<{ action: [value: string] }>()
</script>
<template>
  <section class="checkin-panel" aria-label="今日打卡">
    <div>
      <p>
        <strong>累计打卡 {{ review.count }} 次</strong
        ><span v-if="review.nextDate" class="next-date">下次复习 {{ review.nextDate }}</span>
      </p>
    </div>
    <div class="checkin-actions">
      <button
        class="primary"
        :disabled="busy || review.checkedToday"
        @click="$emit('action', 'checkin')"
      >
        <CircleCheck :size="18" />{{
          review.checkedToday ? '今日已打卡' : '今日已背，打卡'
        }}</button
      ><button
        v-if="review.checkedToday"
        :disabled="busy"
        class="text-button"
        @click="$emit('action', 'undo-checkin')"
      >
        撤销今日打卡</button
      ><button
        v-if="review.count"
        :disabled="busy"
        class="text-button"
        @click="$emit('action', review.forgottenToday ? 'undo-forget' : 'forget')"
      >
        {{ review.forgottenToday ? '撤销本次忘记' : '忘记，重新开始' }}
      </button>
    </div>
  </section>
</template>
