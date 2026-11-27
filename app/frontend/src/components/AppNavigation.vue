<script setup lang="ts">
import { Library, FileUser, CalendarDays, History, Database } from 'lucide-vue-next'
import type { Page } from '../types'
defineProps<{ page: Page; due: number }>()
defineEmits<{ change: [value: Page] }>()
const items = [
  { id: 'all', name: '全部题库', icon: Library },
  { id: 'resume', name: '简历相关', icon: FileUser },
  { id: 'review', name: '复习计划', icon: CalendarDays },
  { id: 'history', name: '打卡历史', icon: History },
  { id: 'data', name: '数据管理', icon: Database },
] as const
</script>
<template>
  <nav class="app-nav" aria-label="主导航">
    <button
      v-for="item in items"
      :key="item.id"
      :class="{ active: page === item.id }"
      :aria-current="page === item.id ? 'page' : undefined"
      @click="$emit('change', item.id)"
    >
      <component :is="item.icon" :size="18" /><span>{{ item.name }}</span
      ><span v-if="item.id === 'review' && due" class="nav-count">{{ due }}</span>
    </button>
  </nav>
</template>
