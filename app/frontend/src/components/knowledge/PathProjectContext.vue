<script setup lang="ts">
import { computed } from 'vue'
import type { KnowledgeEntity, KnowledgeRelation } from '../../knowledge/types'
import KnowledgeSources from './KnowledgeSources.vue'

const props = defineProps<{ dag: { nodes: KnowledgeEntity[]; relations: KnowledgeRelation[] } }>()
type ProjectState = 'current' | 'unavailable' | 'withdrawn'
const nodes = computed(() => new Map(props.dag.nodes.map(node => [node.id, node])))
function canonical(id: string) {
  const seen = new Set<string>()
  while (nodes.value.get(id)?.revision.payload.merge_to && !seen.has(id)) {
    seen.add(id); id = nodes.value.get(id)!.revision.payload.merge_to!
  }
  return id
}
const contexts = computed(() => props.dag.relations
  .filter(edge => edge.type === 'covers' && nodes.value.get(edge.from_id)?.kind === 'project')
  .map(edge => {
    const project = nodes.value.get(edge.from_id)!
    const target = nodes.value.get(edge.to_id)
    const canonicalId = edge.canonical_to || canonical(edge.to_id)
    const state: ProjectState = edge.revision.payload.action === 'withdraw' ? 'withdrawn'
      : edge.usable === false || project.usable === false ? 'unavailable' : 'current'
    return { edge, project, target, canonicalId, canonicalName: nodes.value.get(canonicalId)?.revision.payload.name || canonicalId,
      state, reasons: [...new Set([...(edge.reasons || []), ...(project.reasons || [])])].sort() }
  }))
const labels = { current: '项目涉及（背景说明）', unavailable: '项目背景当前不可用', withdrawn: '已撤回的项目背景（历史记录）' }
</script>

<template>
  <section v-if="contexts.length" aria-label="项目涉及背景" class="path-panel" data-testid="path-project-context">
    <h3>项目涉及背景</h3>
    <p>项目关联仅说明背景，不计入题目覆盖或掌握证据，不改变岗位权重、先修解锁或练习入口。</p>
    <article v-for="item in contexts" :key="item.edge.id" :data-project-relation-id="item.edge.id" class="project-context">
      <h4>{{ item.project.revision.payload.name }} → {{ item.target?.revision.payload.name || item.edge.to_id }}</h4>
      <p :data-project-state="item.state"><strong>{{ labels[item.state] }}</strong></p>
      <p>{{ item.edge.revision.payload.reason }}</p>
      <p v-if="item.state === 'unavailable'">失效原因：{{ item.reasons.length ? item.reasons.join('、') : '当前来源或端点不可用，需重新核对。' }}</p>
      <p v-if="item.state === 'withdrawn'">此关系已撤回，不作为当前有效的项目涉及；保留原修订用于解释历史。</p>
      <p v-if="item.canonicalId !== item.edge.to_id">原始终点 {{ item.target?.revision.payload.name || item.edge.to_id }}（{{ item.edge.to_id }}）；合并后对应 {{ item.canonicalName }}（{{ item.canonicalId }}）。原关系未改写。</p>
      <details>
        <summary>项目身份、审核修订与来源</summary>
        <p class="project-version">项目 {{ item.project.id }} · 范围 {{ item.project.scope }}</p>
        <p class="project-version">发布项目修订 {{ item.project.revision.id }} · {{ item.project.revision.hash }}</p>
        <p class="project-version">项目审核 {{ item.project.review?.id || '未提供' }} · {{ item.project.review?.reviewer_label }} · {{ item.project.review?.actor_kind === 'test_simulation' ? '工程模拟审核' : '精确修订审核' }}</p>
        <KnowledgeSources :sources="item.project.revision.payload.sources" />
        <p class="project-version">原关系 {{ item.edge.id }} · 修订 {{ item.edge.revision.id }} · {{ item.edge.revision.hash }}</p>
        <p class="project-version">关系审核 {{ item.edge.review?.id || '未提供' }} · {{ item.edge.review?.reviewer_label }} · {{ item.edge.review?.actor_kind === 'test_simulation' ? '工程模拟审核' : '精确修订审核' }}</p>
        <p class="project-version">关系绑定端点 {{ item.edge.revision.payload.endpoint_revisions.from }} → {{ item.edge.revision.payload.endpoint_revisions.to }}</p>
        <KnowledgeSources :sources="item.edge.revision.payload.sources" />
        <template v-if="item.edge.bound_endpoints?.from && item.edge.bound_endpoints.from.revision.id !== item.project.revision.id">
          <p class="project-version">关系绑定的项目修订 {{ item.edge.bound_endpoints.from.revision.id }} · {{ item.edge.bound_endpoints.from.revision.hash }}</p>
          <KnowledgeSources :sources="item.edge.bound_endpoints.from.revision.payload.sources" />
        </template>
      </details>
    </article>
  </section>
</template>

<style scoped>
.project-context { border-top: 1px solid var(--line); padding: .75rem 0; min-width: 0; }
.project-context :deep(pre) { white-space: pre-wrap; overflow-wrap: anywhere; }
.project-version { overflow-wrap: anywhere; color: var(--muted); font-size: .85rem; }
[data-project-state='unavailable'], [data-project-state='withdrawn'] { color: var(--danger); }
</style>
