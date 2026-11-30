<script setup lang="ts">
import { computed } from 'vue'
import { ListTree } from 'lucide-vue-next'
import CatalogBranch from './CatalogBranch.vue'
import type { CatalogQuestion, TreeNode } from '../types'
const props = withDefaults(
  defineProps<{
    nodes: TreeNode[]
    questions: CatalogQuestion[]
    selected: string
    current: string | null
    total: number
    title?: string
    allLabel?: string
    disabled?: boolean
  }>(),
  { title: '知识目录', allLabel: '全部学习范围', disabled: false },
)
const questionMap = computed(() => new Map(props.questions.map((q) => [q.id, q])))
defineEmits<{ choose: [node: TreeNode]; question: [id: string]; reset: [] }>()
</script>
<template>
  <div class="catalog-tree">
    <div class="catalog-heading">
      <ListTree :size="18" />
      <h2>{{ title }}</h2>
      <span>{{ total }} 题</span>
    </div>
    <nav :aria-label="title">
      <button
        type="button"
        class="catalog-all"
        :class="{ selected: !selected }"
        :aria-label="allLabel"
        :aria-current="!selected ? 'true' : undefined"
        :disabled="disabled"
        @click="$emit('reset')"
      >
        {{ allLabel }} <span>{{ total }}</span>
      </button>
      <ul class="tree-root">
        <CatalogBranch
          v-for="node in nodes"
          :key="node.id"
          :node="node"
          :selected="selected"
          :current="current"
          :questions="questionMap"
          :disabled="disabled"
          @choose="$emit('choose', $event)"
          @question="$emit('question', $event)"
        />
      </ul>
    </nav>
    <slot />
  </div>
</template>
