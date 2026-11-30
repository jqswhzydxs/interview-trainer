<script setup lang="ts">
import { CalendarDays, ArrowUpRight } from 'lucide-vue-next'
import type { ReviewEntry } from '../types'
import type { QueueItem } from '../review/types'
import { reasonLabel } from '../review/types'
defineProps<{ due: (ReviewEntry | QueueItem)[] }>()
defineEmits<{ start: []; open: [id: string] }>()
</script>
<template>
  <aside v-if="due.length" class="due-banner" aria-label="待复习提醒">
    <div class="due-title">
      <CalendarDays :size="20" />
      <div>
        <strong>{{ due.length }} 道题待复习</strong>
      </div>
      <button @click="$emit('start')">开始复习<ArrowUpRight :size="17" /></button>
    </div>
    <details>
      <summary>查看待复习清单</summary>
      <ul>
        <li v-for="item in due" :key="item.id">
          <button :disabled="item.orphan" @click="$emit('open', item.id)">
            {{ item.title }} · {{ 'due_day' in item ? item.due_day : item.nextDate
            }}<span v-if="'overdue_days' in item ? item.overdue_days : item.overdueDays"> · 逾期 {{ 'overdue_days' in item ? item.overdue_days : item.overdueDays }} 天</span><small v-if="'reason_codes' in item">{{ item.reason_codes.map(reasonLabel).join(' · ') }}</small>
          </button>
        </li>
      </ul>
    </details>
  </aside>
</template>
