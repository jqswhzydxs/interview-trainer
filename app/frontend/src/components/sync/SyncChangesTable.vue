<script setup lang="ts">
import { watch } from 'vue'
import { useSyncStore } from '../../stores/sync'
import { kindLabels } from '../../sync/types'
import MarkdownDiffViewer from './MarkdownDiffViewer.vue'
const sync = useSyncStore()
watch(
  () => [sync.risk, sync.kind],
  () => {
    sync.offset = 0
    void sync.guard(sync.fetchChanges)
  },
)
function show(value: Record<string, any>) {
  return value.raw || value.markdown || JSON.stringify(value, null, 2)
}
async function page(delta: number) {
  sync.offset += delta
  await sync.guard(sync.fetchChanges)
}
</script>
<template>
  <section class="sync-section">
    <h3>
      变更明细 <span class="muted">{{ sync.total }} 条</span>
    </h3>
    <div class="sync-action-row">
      <label
        >风险<select v-model="sync.risk">
          <option value="">全部风险</option>
          <option value="safe">安全更新</option>
          <option value="confirm">需要确认</option>
          <option value="warning">提示</option>
        </select></label
      >
      <label
        >类型<select v-model="sync.kind">
          <option value="">全部类型</option>
          <option v-for="(label, key) in kindLabels" :key="key" :value="key">{{ label }}</option>
        </select></label
      >
    </div>
    <p v-if="!sync.changes.length">当前筛选下没有变更。</p>
    <details v-for="change in sync.changes" :key="change.key" class="sync-change">
      <summary>
        <span class="badge">{{
          change.risk === 'confirm' ? '需要确认' : change.risk === 'warning' ? '提示' : '安全更新'
        }}</span><strong>{{ kindLabels[change.kind] || change.kind }}</strong
        ><span>{{ change.title || change.details.topic }}</span>
      </summary>
      <p v-if="change.after.file || change.before.file" class="sync-path">
        {{ change.before.file }}{{ change.before.line ? ' · L' + change.before.line : '' }} →
        {{ change.after.file }}{{ change.after.line ? ' · L' + change.after.line : '' }}
      </p>
      <MarkdownDiffViewer
        :diff="change.diff"
        :before="show(change.before)"
        :after="show(change.after)"
      />
    </details>
    <nav v-if="sync.total > 20" class="sync-action-row" aria-label="变更分页">
      <button :disabled="sync.busy || sync.offset === 0" @click="page(-20)">上一页</button>
      <span
        >{{ sync.offset + 1 }}–{{ Math.min(sync.offset + 20, sync.total) }} / {{ sync.total }}</span
      >
      <button :disabled="sync.busy || sync.offset + 20 >= sync.total" @click="page(20)">
        下一页
      </button>
    </nav>
  </section>
</template>
