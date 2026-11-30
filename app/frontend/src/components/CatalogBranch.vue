<script setup lang="ts">
import { computed } from 'vue'
import type { CatalogQuestion, TreeNode } from '../types'
const props = defineProps<{
  node: TreeNode
  selected: string
  current: string | null
  questions: ReadonlyMap<string, CatalogQuestion>
  disabled: boolean
}>()
defineEmits<{ choose: [node: TreeNode]; question: [id: string] }>()
const metrics = computed(() => ({
  total: props.node.ids.length,
  viewed: props.node.ids.filter((id) => props.questions.get(id)?.progress?.viewed).length,
  mastered: props.node.ids.filter((id) => props.questions.get(id)?.progress?.status === 'mastered')
    .length,
}))
const direct = computed(() => {
  const childIds = new Set(props.node.children.flatMap((c) => c.ids))
  return props.node.ids.filter((i) => !childIds.has(i))
})
const selectedBranch = computed(() => props.selected === props.node.id || contains(props.node))
function contains(n: TreeNode): boolean {
  return n.children.some((c) => c.id === props.selected || contains(c))
}
</script>
<template>
  <li class="catalog-branch" :data-node-id="node.id">
    <details :open="selectedBranch">
      <summary>
        <span class="chevron" aria-hidden="true">›</span
        ><button
          type="button"
          :disabled="disabled"
          :aria-label="node.name"
          :class="{ selected: selected === node.id }"
          :title="`已看 ${metrics.viewed} · 掌握 ${metrics.mastered}`"
          :aria-current="selected === node.id ? 'true' : undefined"
          @click.stop.prevent="$emit('choose', node)"
        >
          <span class="branch-label">{{ node.name }}</span><span class="branch-count">{{
            metrics.total
          }}</span
          ><span v-if="node.status && node.status !== '已收录'" class="coverage">{{
            node.status
          }}</span>
        </button>
      </summary>
      <ul>
        <CatalogBranch
          v-for="child in node.children"
          :key="child.id"
          :node="child"
          :selected="selected"
          :current="current"
          :questions="questions"
          :disabled="disabled"
          @choose="$emit('choose', $event)"
          @question="$emit('question', $event)"
        />
        <li v-for="id in direct" :key="id">
          <button
            type="button"
            :disabled="disabled"
            class="catalog-question"
            :class="{ selected: current === id }"
            :aria-current="current === id ? 'true' : undefined"
            @click="$emit('question', id)"
          >
            <span class="question-dot" :class="questions.get(id)?.progress?.status" />{{
              questions.get(id)?.title
            }}
          </button>
        </li>
      </ul>
    </details>
  </li>
</template>
