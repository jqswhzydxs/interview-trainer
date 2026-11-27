<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { useSyncStore } from '../../stores/sync'
import { dateLabel, statusLabels } from '../../sync/types'
import SyncDialog from './SyncDialog.vue'
const sync = useSyncStore()
// Polling is owned by the store: it only runs while a background task is
// active, pauses when the page is hidden and resumes on focus.
onMounted(() => sync.attach())
onUnmounted(() => sync.detach())
</script>
<template>
  <div class="note-sync-entry">
    <button :title="`${statusLabels[sync.status] || sync.status} · 上次同步 ${dateLabel(sync.version?.last_sync_at)}`" @click="sync.open = true">
      <RefreshCw :size="16" :class="{ 'sync-spinning': sync.working }" />笔记同步</button
    ><span v-if="sync.active" class="badge">后台处理中 {{ sync.run?.progress ?? 0 }}%</span
    >
  </div>
  <SyncDialog />
</template>
