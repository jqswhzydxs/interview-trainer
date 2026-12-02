<script setup lang="ts">
import type { KnowledgeRelation } from '../../knowledge/types'
defineProps<{ relation: KnowledgeRelation }>()
</script>

<template>
  <div class="bound-endpoints" :data-bound-relation="relation.id">
    <p v-if="relation.public_base_release_id" class="knowledge-id">绑定公共基础版本 {{ relation.public_base_release_id }}</p>
    <p v-for="side in (['from', 'to'] as const)" :key="side" :data-bound-side="side">
      {{ side === 'from' ? '起点' : '终点' }}：
      <template v-if="relation.bound_endpoints?.[side]">
        {{ relation.bound_endpoints[side].revision.payload.name }} · 领域 {{ relation.bound_endpoints[side].revision.payload.domain }}
        · 别名 {{ relation.bound_endpoints[side].revision.payload.aliases.join('、') || '无' }}
        · 修订 {{ relation.bound_endpoints[side].revision.id }}
        · 所属版本 {{ relation.bound_endpoints[side].release_ids?.join('、') || '尚未发布' }}
      </template>
      <template v-else>{{ side === 'from' ? relation.from_id : relation.to_id }} · 绑定修订 {{ relation.revision.payload.endpoint_revisions[side] }}（端点详情未返回）</template>
    </p>
  </div>
</template>
