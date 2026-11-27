<script setup lang="ts">
import { Search, SlidersHorizontal } from 'lucide-vue-next'
import type { Filters } from '../types'
defineProps<{ filters: Filters; modules: [string, string, string][] }>()
defineEmits<{ change: [value: Partial<Filters>]; reset: [] }>()
let timer: ReturnType<typeof setTimeout>
function search(event: Event, emit: (...args: any[]) => void) {
  clearTimeout(timer)
  const value = (event.target as HTMLInputElement).value
  timer = setTimeout(() => emit('change', { search: value }), 220)
}
</script>
<template>
  <section class="filters" aria-label="题目筛选">
    <label class="search-field"
      ><Search :size="18" /><span class="sr-only">搜索题目或知识点</span
      ><input
        type="search"
        :value="filters.search"
        placeholder="搜索题目、知识点…"
        @input="search($event, $emit)"
    /></label>
    <div class="filter-options">
      <SlidersHorizontal :size="16" aria-hidden="true" /><label
        ><span class="sr-only">知识模块</span
        ><select
          aria-label="知识模块"
          :value="filters.module"
          @change="$emit('change', { module: ($event.target as HTMLSelectElement).value })"
        >
          <option value="all">全部模块</option>
          <option v-for="m in modules" :key="m[0]" :value="m[0]">{{ m[1] }}</option>
        </select></label
      ><label
        ><span class="sr-only">出题频率</span
        ><select
          aria-label="出题频率"
          :value="filters.frequency"
          @change="$emit('change', { frequency: ($event.target as HTMLSelectElement).value })"
        >
          <option value="all">全部频率</option>
          <option value="high">高频</option>
          <option value="mid">中频</option>
          <option value="low">低频</option>
          <option value="unrated">未分级</option>
        </select></label
      ><label class="checkbox-label"
        ><input
          type="checkbox"
          :checked="filters.weak"
          @change="$emit('change', { weak: ($event.target as HTMLInputElement).checked })"
        />只看待巩固</label
      ><button class="text-button" @click="$emit('reset')">重置</button>
    </div>
    <slot />
  </section>
</template>
