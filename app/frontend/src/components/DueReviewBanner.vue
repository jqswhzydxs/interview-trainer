<script setup lang="ts">
import { CalendarDays, ArrowUpRight } from 'lucide-vue-next'
import type { ReviewEntry } from '../types'
defineProps<{ due: ReviewEntry[] }>()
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
            {{ item.title }} · {{ item.nextDate
            }}<span v-if="item.overdueDays"> · 逾期 {{ item.overdueDays }} 天</span>
          </button>
        </li>
      </ul>
    </details>
  </aside>
</template>
