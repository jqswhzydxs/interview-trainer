<script setup lang="ts">
import { ListTree } from 'lucide-vue-next'
import CatalogBranch from './CatalogBranch.vue'
import type { TreeNode } from '../types'
defineProps<{ nodes: TreeNode[]; selected: string; current: string | null; total: number }>()
defineEmits<{ choose: [node: TreeNode]; question: [id: string]; reset: [] }>()
</script>
<template>
  <div class="catalog-tree">
    <div class="catalog-heading">
      <ListTree :size="18" />
      <h2>知识目录</h2>
      <span>{{ total }} 题</span>
    </div>
    <button class="catalog-all" :class="{ selected: !selected }" @click="$emit('reset')">
      全部学习范围 <span>{{ total }}</span>
    </button>
    <ul class="tree-root" aria-label="知识目录">
      <CatalogBranch
        v-for="node in nodes"
        :key="node.id"
        :node="node"
        :selected="selected"
        :current="current"
        @choose="$emit('choose', $event)"
        @question="$emit('question', $event)"
      />
    </ul>
  </div>
</template>
