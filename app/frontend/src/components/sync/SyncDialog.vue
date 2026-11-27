<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import { useSyncStore } from '../../stores/sync'
import {
  actionLabels,
  dateLabel,
  reasonActions,
  reasonDescriptions,
  reasonLabel,
  statusLabels,
  type AnomalyItem,
  type SyncAnomaly,
} from '../../sync/types'
import SyncSummary from './SyncSummary.vue'
import SyncChangesTable from './SyncChangesTable.vue'
import MatchingResolutionPanel from './MatchingResolutionPanel.vue'
import SyncHistory from './SyncHistory.vue'
const sync = useSyncStore(),
  dialog = ref<HTMLDialogElement>(),
  tab = ref('preview'),
  confirm = ref(false)
const fileLabels: Record<string, string> = {
  unchanged: '无变化',
  modified: '内容修改',
  renamed: '重命名',
  added: '新增',
  removed: '缺失',
}
const resolvedOpen = ref(false)
const impactOpen = ref(false)
const batchHint = ref('')
const detailOpen = ref(false)
watch(
  () => sync.run?.target_version,
  () => {
    confirm.value = false
  },
)
watch(resolvedOpen, (value) => {
  if (value) void sync.loadResolved()
})
watch(
  () => sync.open,
  async (value) => {
    if (value) {
      await nextTick()
      dialog.value?.showModal()
      // Load the preview once per run; a later re-open reuses the loaded page
      // and only refreshes the lightweight version through tick().
      if (sync.run && !sync.groups.length) await sync.preview()
      else await sync.tick()
    } else {
      detailOpen.value = false
      dialog.value?.close()
    }
  },
)
const groupNote = computed(() => {
  const code = sync.reason
  if (!code) return ''
  const actions = reasonActions(code).map((item) => actionLabels[item] || item)
  const needsIdentity = !['source_missing', 'answer_removed', 'file_split', 'file_merged'].includes(
    code,
  )
  if (needsIdentity)
    return '该分组需要旧题身份或候选位置，请在“查看详情”中逐条处理；批量只提供“暂不处理”。'
  return `本分组可批量执行：${actions.join(' / ')}。`
})
function close() {
  sync.open = false
}
function pendingFor(key: string) {
  return sync.pending.get(key)
}
/** Rows show the local pending decision first, then the saved one. */
function rowAction(item: AnomalyItem): string {
  return pendingFor(item.key)?.action || item.action || ''
}
function rowState(item: AnomalyItem): string {
  const action = rowAction(item)
  if (action) return (pendingFor(item.key) ? '待应用：' : '已处理：') + (actionLabels[action] || action)
  if (sync.pendingBatch && sync.batchCovers(item))
    return '待应用：' + (actionLabels[sync.pendingBatch.action] || sync.pendingBatch.action)
  return item.resolved ? '已处理' : '未处理'
}
function batch(action: string) {
  batchHint.value = ''
  const { staged, skipped } = sync.stageAction(action)
  if (!staged) {
    batchHint.value = `当前选择中没有可“${actionLabels[action] || action}”的未处理项${
      skipped ? `（已跳过 ${skipped} 项）` : ''
    }`
  }
}
async function apply() {
  if (!sync.pendingCount) return
  if (sync.pendingBatch?.action === 'deleted' || actionHasDelete()) {
    // Marking sources deleted is the only destructive draft action: confirm the
    // impact before saving the batch.
    await sync.guard(async () => {
      await sync.previewImpact()
    })
    if (sync.impact) impactOpen.value = true
    return
  }
  await sync.applyPending()
}
function actionHasDelete() {
  return [...sync.pending.values()].some((d) => d.action === 'deleted')
}
async function confirmApply() {
  impactOpen.value = false
  await sync.applyPending()
}
function onResolvedToggle(event: Event) {
  resolvedOpen.value = (event.target as HTMLDetailsElement).open
}
async function showDetail(item: AnomalyItem) {
  detailOpen.value = true
  await sync.openDetail(item.key)
}
function closeDetail() {
  detailOpen.value = false
  sync.closeDetail()
}
const detail = computed(() => sync.details.get(sync.detailKey) as SyncAnomaly | undefined)
const detailSources = computed(() => {
  const old = (sync.details.get(sync.detailKey)?.details?.old_question || {}) as Record<
    string,
    any
  >
  return (old.sources || []) as Array<Record<string, any>>
})
const detailCandidates = computed(() => {
  const data = sync.details.get(sync.detailKey)?.details || {}
  const olds = (data.old_questions || []) as Array<Record<string, any>>
  const candidates = (data.candidates || []) as Array<Record<string, any>>
  return [...olds, ...candidates]
})
const detailMessage = computed(
  () => (sync.details.get(sync.detailKey)?.details?.message as string) || '',
)
const groupDescription = computed(() => {
  if (!sync.reason) return '服务端未提供分组信息，以下为未分组列表，仍可逐条处理。'
  return reasonDescriptions[sync.reason] || '请按分组选择处理方式，或打开单条详情逐条处理。'
})
const groupActions = computed(() =>
  sync.reason ? reasonActions(sync.reason) : sync.scopeActions,
)
function pageCheckbox(event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  if (checked) sync.selectPage()
  else sync.clearPage()
}
</script>
<template>
  <dialog
    ref="dialog"
    class="sync-dialog"
    aria-labelledby="sync-title"
    @cancel.prevent="close"
    @close="sync.open = false"
  >
    <header class="sync-dialog-header">
      <div>
        <h2 id="sync-title">笔记同步</h2>
      </div>
      <button aria-label="关闭笔记同步，继续阅读" @click="close"><X :size="20" /></button>
    </header>
    <div class="sync-dialog-body">
      <div class="sync-action-row">
        <span class="badge" role="status">{{
          statusLabels[sync.status] || sync.status
        }}</span><small>上次同步：{{ dateLabel(sync.version?.last_sync_at) }}</small>
      </div>
      <p class="sync-path muted">当前题库版本：{{ sync.version?.version || '正在读取' }}</p>
      <p v-if="sync.version?.rag_index_status === 'pending'" class="sync-rag-notice muted">
        题库已更新，AI 索引待重建。
      </p>
      <nav class="sync-tabs" aria-label="同步面板内容">
        <button :aria-pressed="tab === 'preview'" @click="tab = 'preview'">检查与预览</button
        ><button :aria-pressed="tab === 'history'" @click="tab = 'history'">历史与回滚</button>
      </nav>
      <p v-if="sync.error" class="sync-alert" role="alert">{{ sync.error }}</p>
      <p v-if="sync.notice" class="sync-success" role="status">{{ sync.notice }}</p>
      <template v-if="tab === 'preview'">
        <ol class="sync-steps" aria-label="同步步骤">
          <li>1 检查笔记</li>
          <li>2 解析与预览</li>
          <li>3 处理匹配</li>
          <li>4 确认发布</li>
        </ol>
        <div class="sync-action-row">
          <button class="primary" :disabled="sync.working" @click="sync.scan">检查笔记更新</button
          ><button @click="close">收起并继续阅读</button>
        </div>
        <template v-if="sync.run">
          <section class="sync-section" aria-live="polite">
            <h3>{{ sync.run.message }}</h3>
            <progress :value="sync.run.progress" max="100" aria-label="笔记同步进度" />
            <p v-if="sync.run.status === 'resolving'" class="muted">
              决定已保存，后台正在重新生成预览；可以关闭面板继续学习，完成后这里会自动更新。
            </p>
            <p v-if="sync.run.error" class="sync-alert" role="alert">{{ sync.run.error }}</p>
          </section>
          <SyncSummary v-if="sync.run.summary?.before" :summary="sync.run.summary" />
          <details v-if="sync.run.files?.length" class="sync-section">
            <summary>登记文件与扫描结果（{{ sync.run.files.length }}）</summary>
            <ul class="sync-file-list">
              <li v-for="file in sync.run.files" :key="file.id">
                <span class="badge">{{ fileLabels[file.change] || file.change }}</span><span
                  class="sync-path"
                  >{{
                    file.previous_path && file.previous_path !== file.path
                      ? file.previous_path + ' → '
                      : ''
                  }}{{ file.path }}</span
                >
              </li>
            </ul>
          </details>

          <!-- grouped anomalies: one reason header, ten compact rows per page -->
          <section v-if="sync.overall.total" class="sync-section sync-anomaly-grouped">
            <header class="sync-anomaly-head">
              <h3>异常处理 · {{ sync.overall.unresolved }} 项待处理</h3>
              <p class="muted">
                共 {{ sync.overall.total }} 项 · 未处理 {{ sync.overall.unresolved }} · 已处理
                {{ sync.overall.resolved }} · 提示 {{ sync.overall.warnings }}
              </p>
              <div class="sync-action-row">
                <label
                  >状态<select
                    :value="sync.anomalyStatus"
                    @change="
                      sync.setAnomalyStatus(
                        ($event.target as HTMLSelectElement).value as
                          | 'unresolved'
                          | 'resolved'
                          | 'all',
                      )
                    "
                  >
                    <option value="unresolved">仅未处理</option>
                    <option value="all">全部</option>
                    <option value="resolved">仅已处理</option>
                  </select></label
                >
                <button
                  :disabled="!sync.overall.unresolved || sync.working"
                  @click="sync.selectAllPending()"
                >
                  全选全部待处理异常（{{ sync.overall.unresolved }} 项）
                </button>
              </div>
            </header>
            <nav class="sync-group-tabs" aria-label="异常原因分组">
              <button
                v-for="item in sync.groups"
                :key="item.reason_code"
                class="sync-group-tab"
                :aria-pressed="sync.reason === item.reason_code"
                :data-reason="item.reason_code"
                @click="sync.setReason(item.reason_code)"
              >
                {{ reasonLabel(item.reason_code) }}（{{ item.total }}）
              </button>
            </nav>
            <section
              v-if="sync.reason || sync.anomalies.length"
              class="sync-group"
              :data-group="sync.reason || 'all'"
            >
              <h4 class="sync-group-title">
                {{ sync.reason ? reasonLabel(sync.reason) : '全部待处理异常' }}（{{
                  sync.anomalyTotal
                }}）
              </h4>
              <p v-if="groupDescription" class="sync-group-description muted">
                {{ groupDescription }}
              </p>
              <p v-if="groupNote" class="sync-group-note muted">{{ groupNote }}</p>
              <div class="sync-action-row">
                <label class="sync-choice sync-page-select"
                  ><input
                    type="checkbox"
                    :checked="sync.pageAllSelected"
                    :indeterminate="sync.pageSomeSelected"
                    aria-label="全选本页"
                    @change="pageCheckbox"
                  />全选本页</label
                >
                <button
                  :disabled="!sync.anomalyTotal || sync.working"
                  @click="sync.selectGroup()"
                >
                  全选当前分组 {{ sync.anomalyTotal }} 条
                </button>
                <button :disabled="!sync.selectedCount" @click="sync.clearSelection()">
                  清空选择
                </button>
              </div>
              <ol class="sync-anomaly-list">
                <li
                  v-for="item in sync.anomalies"
                  :key="item.key"
                  class="sync-anomaly-row"
                  :data-anomaly-key="item.key"
                >
                  <input
                    type="checkbox"
                    class="sync-select"
                    :checked="sync.isSelected(item.key)"
                    :aria-label="'选择异常 ' + (item.title || item.key)"
                    @change="sync.toggleSelected(item.key)"
                  />
                  <button
                    class="sync-row-title"
                    :title="'查看详情 ' + (item.title || item.key)"
                    @click="showDetail(item)"
                  >
                    {{ item.title || item.key }}
                  </button>
                  <span class="sync-row-state" :data-state="rowAction(item) || 'open'">
                    {{ rowState(item) }}
                  </span>
                  <button class="sync-row-more" @click="showDetail(item)">查看详情</button>
                  <button
                    v-if="pendingFor(item.key)"
                    class="sync-undo"
                    @click="sync.unstage(item.key)"
                  >
                    撤销
                  </button>
                </li>
              </ol>
              <p v-if="!sync.anomalies.length" class="muted">当前分组没有符合条件的异常。</p>
              <nav v-if="sync.anomalyTotalPages > 1" class="sync-pager" aria-label="异常分页">
                <button
                  :disabled="sync.busy || sync.anomalyPageNo <= 1"
                  @click="sync.goPage(sync.anomalyPageNo - 1)"
                >
                  上一页
                </button>
                <span>第 {{ sync.anomalyPageNo }} / {{ sync.anomalyTotalPages }} 页</span>
                <button
                  :disabled="sync.busy || sync.anomalyPageNo >= sync.anomalyTotalPages"
                  @click="sync.goPage(sync.anomalyPageNo + 1)"
                >
                  下一页
                </button>
                <small class="muted">每页 {{ sync.anomalyPageSize }} 条 · 共 {{ sync.anomalyTotal }} 条</small>
              </nav>

              <aside v-if="detailOpen && sync.detailKey" class="sync-detail" role="region" aria-label="异常详情">
                <header>
                  <h4>异常详情</h4>
                  <button aria-label="关闭详情" @click="closeDetail"><X :size="16" /></button>
                </header>
                <p v-if="sync.detailLoading" class="muted">正在加载详情…</p>
                <template v-else-if="sync.details.get(sync.detailKey)">
                  <dl>
                    <dt>旧题</dt>
                    <dd>{{ sync.details.get(sync.detailKey)!.title || sync.detailKey }}</dd>
                    <dt>来源文件</dt>
                    <dd>
                      <template v-if="detailSources.length">
                        <span v-for="(source, index) in detailSources" :key="index" class="sync-path">
                          {{ source.file }}:{{ source.line }}
                          <template v-if="source.section">（{{ source.section }}）</template>
                        </span>
                      </template>
                      <span v-else class="muted">未记录来源位置</span>
                    </dd>
                    <dt v-if="detailCandidates.length">候选匹配</dt>
                    <dd v-if="detailCandidates.length">
                      <span v-for="(item, index) in detailCandidates" :key="index" class="sync-path">
                        {{ item.title }}
                        <template v-if="item.source">（{{ item.source.file }}:{{ item.source.line }}）</template>
                      </span>
                    </dd>
                    <dt>异常说明</dt>
                    <dd>{{ detailMessage || reasonDescriptions[sync.details.get(sync.detailKey)!.reason_code || ''] || '请按下方按钮处理。' }}</dd>
                    <dt>已有处理决定</dt>
                    <dd>
                      <template v-if="sync.details.get(sync.detailKey)!.decision?.action">
                        {{ actionLabels[sync.details.get(sync.detailKey)!.decision!.action] }}
                      </template>
                      <template v-else>尚未处理</template>
                    </dd>
                  </dl>
                  <MatchingResolutionPanel
                    v-if="detail"
                    :anomaly="detail"
                    :busy="sync.busy"
                    @resolve="sync.resolve"
                  />
                </template>
                <p v-else class="muted">详情加载失败，请重试。</p>
              </aside>
            </section>
          </section>

          <details
            v-if="sync.overall.resolved"
            class="sync-section"
            @toggle="onResolvedToggle"
          >
            <summary>已处理决定与来源提示（{{ sync.overall.resolved }}）</summary>
            <template v-if="resolvedOpen">
              <p v-if="sync.resolvedLoading" class="muted">正在加载已处理项…</p>
              <ul class="sync-anomaly-list">
                <li
                  v-for="item in sync.resolvedItems"
                  :key="item.key"
                  class="sync-anomaly-row"
                  :data-anomaly-key="item.key"
                >
                  <span class="sync-row-title">{{ item.title || item.key }}</span>
                  <span class="sync-row-state">{{ rowState(item) }}</span>
                  <button class="sync-row-more" @click="showDetail(item)">查看详情</button>
                </li>
              </ul>
              <p v-if="!sync.resolvedLoading && !sync.resolvedItems.length" class="muted">
                没有已处理的异常。
              </p>
            </template>
          </details>

          <section
            v-if="impactOpen && sync.impact"
            class="sync-confirm"
            role="alertdialog"
            aria-label="批量删除影响确认"
          >
            <h3>确认批量删除影响</h3>
            <ul>
              <li>本次将处理 {{ sync.impact.count }} 条决定（{{ sync.impact.sources }} 个来源）</li>
              <li>
                处理后没有当前有效来源的题目：{{ sync.impact.questions_without_source }} 道
              </li>
              <li>
                处理后还有其他来源的题目：{{ sync.impact.questions_with_other_sources }} 道
              </li>
              <li>本操作只修改预览草稿，正式题库要到最终发布时才更新。</li>
            </ul>
            <button class="primary" :disabled="sync.busy" @click="confirmApply">
              确认应用 {{ sync.pendingCount }} 项决定
            </button>
            <button @click="impactOpen = false">取消</button>
          </section>
          <SyncChangesTable
            v-if="sync.run.phase === 'preview' || sync.run.status === 'published'"
          />
          <section
            v-if="sync.run.status === 'ready' || sync.run.status === 'blocked'"
            class="sync-confirm"
          >
            <h3>确认发布新版本</h3>
            <p>发布前会自动备份数据库。确认后更新题库内容与来源，保留学习、打卡和复习记录。</p>
            <p v-if="sync.revisionMismatch" class="coverage">
              决定尚未应用到预览（已保存
              {{ sync.run.decision_revision ?? 0 }} / 已生成
              {{ sync.run.preview_revision ?? 0 }}），请先应用待保存的决定并等待重算完成。
            </p>
            <p v-if="!sync.run.summary.canPublish" class="coverage">
              仍有 {{ sync.run.summary.confirmations }} 项需要处理。暂不处理的匹配不能发布。
            </p>
            <label class="sync-choice"
              ><input
                v-model="confirm"
                type="checkbox"
                :disabled="!sync.canPublish"
              />我已核对差异与匹配决定，确认应用候选题库。</label
            >
            <button class="primary" :disabled="!confirm || !sync.canPublish" @click="sync.publish">
              确认发布新版本
            </button>
          </section>
        </template>
      </template>
      <SyncHistory v-else />
    </div>

    <!-- fixed batch bar: appears only once something is selected or staged -->
    <footer
      v-if="sync.selectedCount || sync.pendingCount"
      class="sync-batch-bar"
      role="region"
      aria-label="批量处理"
    >
      <div class="sync-batch-summary">
        <strong>已选择 {{ sync.selectedCount }} 条</strong>
        <span v-if="sync.pendingCount"> · 有 {{ sync.pendingCount }} 项决定尚未应用</span>
        <small v-if="sync.selectionHint" class="muted">{{ sync.selectionHint }}</small>
        <small v-if="batchHint" class="muted">{{ batchHint }}</small>
      </div>
      <div class="sync-action-row">
        <button
          v-for="action in groupActions"
          :key="action"
          :disabled="!sync.selectedCount || sync.busy || !sync.scopeActions.includes(action)"
          :title="
            !sync.scopeActions.includes(action)
              ? `当前分组不支持“${actionLabels[action] || action}”`
              : ''
          "
          @click="batch(action)"
        >
          {{ actionLabels[action] || action }}
        </button>
        <button :disabled="!sync.selectedCount" @click="sync.clearSelection()">清空选择</button>
        <button
          class="primary"
          :disabled="!sync.pendingCount || sync.busy"
          @click="apply"
        >
          {{ sync.busy ? '正在提交…' : sync.pendingCount ? `应用 ${sync.pendingCount} 项决定` : '应用决定' }}
        </button>
        <button
          v-if="sync.pendingCount"
          :disabled="sync.busy"
          @click="sync.clearPending()"
        >
          撤销全部决定
        </button>
      </div>
    </footer>
  </dialog>
</template>
