<script setup lang="ts">
import { ref } from 'vue'
import type { RestoreContext } from '../review/types'
defineProps<{ context: RestoreContext; busy: boolean; pending?: boolean }>()
defineEmits<{ confirm: [] }>()
const acknowledged = ref(false)
</script>
<template>
  <section class="content-panel restore-gate" role="region" aria-label="完整备份恢复确认">
    <h2>本次完整备份恢复待确认 · 只读模式</h2>
    <p>数据已恢复。核对本次恢复来源和保留的复习策略后，再启用写入；每次恢复都需要重新确认。</p>
    <dl><dt>本次恢复 ID</dt><dd>{{ context.restore_id }}</dd><dt>备份 SHA256</dt><dd class="review-hash">{{ context.archive_sha256 }}</dd><dt>源复习策略</dt><dd>{{ context.source_policy.profile_id }} · 版本 {{ context.source_policy.policy_revision }}</dd></dl>
    <p class="review-hash">策略配置哈希：{{ context.source_policy.profile_hash }}</p>
    <label class="review-confirm-label"><input v-model="acknowledged" type="checkbox" :disabled="busy" />我已核对本次恢复和复习策略，确认启用写入</label>
    <button type="button" class="primary" :disabled="busy || !acknowledged" @click="$emit('confirm')">{{ pending ? '重试本次恢复确认' : '确认本次恢复并启用写入' }}</button>
    <p v-if="pending" role="status">确认结果尚未收到；重试使用同一本次恢复请求。</p>
  </section>
</template>
