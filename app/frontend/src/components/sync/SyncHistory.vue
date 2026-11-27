<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useSyncStore } from '../../stores/sync'
import { dateLabel, statusLabels } from '../../sync/types'
const sync = useSyncStore(),
  selected = ref(''),
  confirmed = ref(false)
function choose(id: string) {
  selected.value = id
  confirmed.value = false
}
onMounted(() => sync.guard(() => sync.refreshHistory()))
async function rollback() {
  await sync.rollback(selected.value)
  if (!sync.error) {
    selected.value = ''
    confirmed.value = false
  }
}
</script>
<template>
  <section class="sync-section">
    <h3>同步历史与版本回滚</h3>
    <p>回滚恢复所选版本的题目、答案、来源、目录和简历关联；学习、打卡与复习记录继续保留。</p>
    <p v-if="!sync.history">正在读取历史…</p>
    <template v-else>
      <ul class="sync-history-list">
        <li v-for="version in sync.history.versions" :key="version.id">
          <div>
            <strong>{{
              version.id === sync.history.current_version ? '当前版本' : '历史版本'
            }}</strong><code>{{ version.id }}</code
            ><small
              >{{ dateLabel(version.created_at) }} · {{ version.report.allQuestions }} 道题</small
            >
          </div>
          <button
            :disabled="
              sync.working ||
              !version.rollback_available ||
              version.id === sync.history.current_version
            "
            @click="choose(version.id)"
          >
            回滚到此版本
          </button>
          <small v-if="!version.rollback_available">此旧版本尚无完整回滚快照</small>
        </li>
      </ul>
      <section v-if="selected" class="sync-confirm" role="region" aria-label="回滚确认">
        <h4>确认回滚题库版本</h4>
        <p class="sync-path">目标版本：{{ selected }}</p>
        <label class="sync-choice"
          ><input
            v-model="confirmed"
            type="checkbox"
          />已核对目标版本，确认恢复题库内容并保留全部学习记录。</label
        >
        <div class="sync-action-row">
          <button class="primary" :disabled="!confirmed || sync.working" @click="rollback">
            确认回滚</button
          ><button :disabled="sync.working" @click="selected = ''">取消</button>
        </div>
      </section>
      <h4>操作记录</h4>
      <p v-if="!sync.history.runs.length">暂无同步操作记录。</p>
      <ol class="sync-run-list">
        <li v-for="run in sync.history.runs" :key="run.id">
          <strong
            >{{ run.operation === 'rollback' ? '版本回滚' : run.operation === 'ai-import' ? 'AI 审核发布' : '笔记扫描' }} ·
            {{ statusLabels[run.status] || run.status }}</strong
          ><span>{{ dateLabel(run.created_at) }}</span>
          <p>{{ run.error || run.message }}</p>
          <small class="sync-path"
            >{{ run.base_version }}{{ run.target_version ? ' → ' + run.target_version : '' }}</small
          ><button :disabled="sync.working" @click="sync.guard(() => sync.refreshRun(run.id))">
            查看此记录
          </button>
        </li>
      </ol>
      <nav v-if="sync.history.total > 10" class="sync-action-row" aria-label="同步历史分页">
        <button
          :disabled="sync.busy || sync.history.offset === 0"
          @click="sync.guard(() => sync.refreshHistory(sync.history!.offset - 10))"
        >
          上一页</button
        ><span>{{ sync.history.offset + 1 }} / {{ sync.history.total }}</span
        ><button
          :disabled="sync.busy || sync.history.offset + 10 >= sync.history.total"
          @click="sync.guard(() => sync.refreshHistory(sync.history!.offset + 10))"
        >
          下一页
        </button>
      </nav>
    </template>
  </section>
</template>
