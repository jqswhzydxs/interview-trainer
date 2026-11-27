<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api } from '../../api/client'
import { useLearningStore } from '../../stores/learning'
import type { DraftItem, ImportRun } from '../../imports/types'
import { statusLabels } from '../../imports/types'
import ImportItemEditor, { type EditorSave } from './ImportItemEditor.vue'
import ZipImport from '../ZipImport.vue'
import ImageStatus from '../ImageStatus.vue'
import MarkdownContent from '../MarkdownContent.vue'
const PAGE = 20
const configured = ref(false),
  busy = ref(false),
  error = ref(''),
  notice = ref('')
const docs = ref<{
  registered: { key: string; name: string }[]
  uploaded: { id: string; name: string }[]
}>({ registered: [], uploaded: [] })
const history = ref<ImportRun[]>([]),
  run = ref<ImportRun | null>(null)
const registered = ref(''),
  documentId = ref(''),
  generation = ref(false),
  confirm = ref(false)
const status = ref('pending'),
  module = ref(''),
  query = ref('')
const page = ref(0)
const selected = ref(new Set<string>())
const detailId = ref('')
const preview = ref<ImportRun['preview'] | null>(null)
const detail = computed(() => run.value?.items?.find((i) => i.id === detailId.value))
const modules = computed(() =>
  [...new Set((run.value?.items || []).map((i) => i.data.module))].filter(Boolean),
)
const counts = computed(() => {
  const items = run.value?.items || []
  return {
    total: items.length,
    pending: items.filter((i) => i.status === 'pending').length,
    accepted: items.filter((i) => i.status === 'accepted').length,
    excluded: items.filter((i) => i.status === 'excluded').length,
    blocking: items.filter((i) => i.blockers.length).length,
  }
})
const filtered = computed(() => {
  const needle = query.value.trim().toLowerCase()
  return (run.value?.items || []).filter(
    (i) =>
      (!status.value || i.status === status.value) &&
      (!module.value || i.data.module === module.value) &&
      (!needle ||
        i.data.title.toLowerCase().includes(needle) ||
        i.data.module.toLowerCase().includes(needle)),
  )
})
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / PAGE)))
const pageItems = computed(() => {
  const start = Math.min(page.value, pages.value - 1) * PAGE
  return filtered.value.slice(start, start + PAGE)
})
const pageSelected = computed(() => pageItems.value.filter((i) => selected.value.has(i.id)).length)
const pageAll = computed(
  () => pageItems.value.length > 0 && pageSelected.value === pageItems.value.length,
)
const readonly = computed(() =>
  ['parsing', 'publishing', 'published', 'cancelled'].includes(run.value?.status || ''),
)
watch([status, module, query], () => {
  page.value = 0
})
watch([() => run.value?.id, () => run.value?.status === 'published'], () => {
  page.value = 0
  selected.value = new Set()
  detailId.value = ''
  preview.value = null
  confirm.value = false
  if (run.value?.status === 'published') status.value = 'accepted'
})
async function act(work: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await work()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function refreshHistory() {
  history.value = await api('/imports')
  docs.value = await api('/imports/documents')
}
function setRun(value: ImportRun) {
  run.value = value
  if (!value.items?.some((i) => i.id === detailId.value)) detailId.value = ''
  for (const id of [...selected.value])
    if (!value.items?.some((i) => i.id === id)) selected.value.delete(id)
}
async function open(id: string) {
  setRun(await api<ImportRun>('/imports/' + id))
}
async function create(payload: object) {
  const result = await api<ImportRun>('/imports', {
    ...payload,
    allow_generation: generation.value,
  })
  await api(`/imports/${result.id}/parse`, {})
  await open(result.id)
  await refreshHistory()
}
async function openPackage(id: string) {
  await open(id)
  await refreshHistory()
  if (configured.value && ['parsed', 'failed'].includes(run.value?.status || '')) {
    await api(`/imports/${id}/parse`, {})
    await open(id)
  }
}
async function upload(event: Event) {
  const input = event.target as HTMLInputElement,
    file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.md') || file.size > 2_000_000)
    throw new Error('请选择不超过 2 MB 的 .md 文件')
  const bytes = new Uint8Array(await file.arrayBuffer())
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  await create({
    filename: file.name,
    content_base64: btoa(binary),
    document_id: documentId.value || null,
  })
}
function toggle(id: string) {
  const next = new Set(selected.value)
  next.has(id) ? next.delete(id) : next.add(id)
  selected.value = next
}
function selectPage() {
  const next = new Set(selected.value)
  if (pageAll.value) for (const item of pageItems.value) next.delete(item.id)
  else for (const item of pageItems.value) next.add(item.id)
  selected.value = next
}
async function save(payload: EditorSave) {
  if (!run.value || !detail.value) return
  const title = detail.value.data.title
  setRun(
    await api(
      `/imports/${run.value.id}/items/${detail.value.id}`,
      {
        revision: run.value.revision,
        fields: payload.fields,
        status: payload.status,
        confirm_generated: payload.status === 'accepted',
        acknowledge_warnings: payload.status === 'accepted',
        resolution: payload.resolution || null,
      },
      'PATCH',
    ),
  )
  notice.value =
    payload.status === 'accepted'
      ? `已接受「${title}」`
      : payload.status === 'excluded'
        ? `已排除「${title}」`
        : `已保存「${title}」`
}
async function batch(next: 'accepted' | 'excluded') {
  if (!run.value || !selected.value.size) return
  const ids = [...selected.value]
  setRun(
    await api(`/imports/${run.value.id}/items/batch`, {
      item_ids: ids,
      min_confidence: 0,
      status: next,
    }),
  )
  selected.value = new Set()
  const result = run.value.summary?.batch
  if (next === 'excluded') {
    notice.value = `已排除 ${result?.excluded ?? ids.length} 条草稿`
    return
  }
  const accepted = result?.accepted ?? 0
  const reasons = Object.entries(result?.blocked || {})
    .map(([reason, count]) => `${count} 条${reason}`)
    .join('、')
  notice.value = accepted
    ? `已接受 ${accepted} 条${reasons ? `；${ids.length - accepted} 条未处理：${reasons}` : ''}`
    : `所选 ${ids.length} 条都还需要处理：${reasons || '请逐条打开详情确认'}`
}
async function confirmOne(item: DraftItem) {
  if (!run.value) return
  setRun(
    await api(`/imports/${run.value.id}/items/batch`, {
      item_ids: [item.id],
      min_confidence: 0,
      status: 'accepted',
    }),
  )
  const batch = run.value.summary?.batch
  if (batch?.accepted) {
    notice.value = `已接受「${item.data.title}」`
    return
  }
  const reason = Object.keys(batch?.blocked || {})[0] || '需要选择身份'
  notice.value = `「${item.data.title}」还需要处理：${reason}`
  // Ambiguous identity: open the detail so the reviewer can pick in one place.
  detailId.value = item.id
}
async function loadPreview() {
  if (!run.value) return
  const result = await api<ImportRun>('/imports/' + run.value.id + '/preview')
  setRun({ ...run.value, ...result, items: run.value.items })
  preview.value = result.preview || null
  notice.value = result.summary.can_publish
    ? '预览校验通过，可以发布'
    : `还有 ${result.summary.blocking} 条草稿存在阻断项`
}
async function publish() {
  if (!run.value || !confirm.value) return
  if (!preview.value) await loadPreview()
  if (!run.value?.summary.can_publish) {
    error.value = run.value?.summary.plan_error || '仍有阻断项，不能发布'
    return
  }
  await api(`/imports/${run.value.id}/publish`, { revision: run.value.revision, confirmed: true })
  await open(run.value.id)
  await useLearningStore().reloadCatalog()
  await refreshHistory()
  notice.value = '已发布，题库和目录已刷新。可通过笔记同步的历史与回滚恢复版本。'
}
let timer: ReturnType<typeof setInterval>
onMounted(() => {
  void act(async () => {
    configured.value = (await api<{ configured: boolean }>('/ai/status')).configured
    docs.value = await api('/imports/documents')
    await refreshHistory()
    if (history.value[0]) await open(history.value[0].id)
  })
  timer = setInterval(() => {
    if (run.value?.status === 'parsing' && !busy.value) void act(() => open(run.value!.id))
  }, 1500)
})
onUnmounted(() => clearInterval(timer))
</script>
<template>
  <section
    class="content-panel ai-import-panel"
    aria-label="AI 识别 Markdown 并审核发布"
    :aria-busy="busy"
  >
    <div class="import-panel-heading">
      <h2>AI 识别与审核</h2>
      <div class="import-model-tools">
    <span role="status">
      模型：{{
        configured
          ? '已配置'
          : '未配置，请在后端 .env 设置 LLM_API_KEY、LLM_BASE_URL 和 LLM_MODEL，并重启后端'
      }}
    </span>
    <button
      :disabled="busy || !configured"
      @click="
        act(async () => {
          await api('/ai/test', {})
          notice = '模型连接成功'
        })
      "
    >
      测试连接
    </button>
      </div>
    </div>
    <p v-if="error" class="import-warnings" role="alert">{{ error }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <fieldset :disabled="busy || !configured" class="import-create">
      <div class="import-source-group">
      <label
        >已登记 Markdown<select v-model="registered">
          <option value="">选择文档</option>
          <option v-for="doc in docs.registered" :key="doc.key" :value="doc.key">
            {{ doc.name }}
          </option>
        </select></label
      >
      <button :disabled="!registered" @click="act(() => create({ registered_key: registered }))">
        识别已登记文档
      </button>
      </div>
      <div class="import-source-group">
      <label
        >上传所属文档<select v-model="documentId">
          <option value="">新文档（相同内容自动识别）</option>
          <option v-for="doc in docs.uploaded" :key="doc.id" :value="doc.id">{{ doc.name }}</option>
        </select></label
      >
      <label
        >上传 Markdown<input
          type="file"
          accept=".md,text/markdown"
          aria-label="上传 Markdown"
          title="UTF-8 .md，最大 2 MB"
          @change="act(() => upload($event))"
      /></label>
      </div>
      <label class="checkbox-label"
        ><input v-model="generation" type="checkbox" />使用 AI 补全缺失内容（须逐题确认）</label
      >
    </fieldset>
    <ZipImport target="catalog" :document-id="documentId" :allow-generation="generation" :disabled="busy" @created="(id) => act(() => openPackage(id))" />
    <label
      class="import-history-field">继续审核 / 导入历史<select
        :value="run?.id || ''"
        :disabled="busy"
        @change="act(() => open(($event.target as HTMLSelectElement).value))"
      >
        <option value="" disabled>选择草稿</option>
        <option v-for="entry in history" :key="entry.id" :value="entry.id">
          {{ entry.filename }} · {{ statusLabels[entry.status] }} · {{ entry.id.slice(-6) }}
        </option>
      </select></label
    >
    <template v-if="run">
      <ImageStatus :key="run.id" :scope="'import:' + run.id" />
      <details><summary>预览完整上传原文</summary><MarkdownContent :content="run.content || ''" :image-scope="'import:' + run.id" /></details>
      <p role="status">
        {{ statusLabels[run.status] }} · {{ run.filename }} · 解析 {{ run.progress }}%
      </p>
      <progress
        v-if="run.status === 'parsing'"
        :value="run.progress"
        max="100"
        aria-label="解析进度"
      />
      <p v-if="run.error" class="import-warnings" role="alert">{{ run.error }}</p>
      <p v-if="run.summary.message" role="status">{{ run.summary.message }}</p>
      <p v-if="run.summary.plan_error" class="import-warnings" role="alert">
        {{ run.summary.plan_error }}
      </p>
      <div class="import-actions">
        <button
          v-if="['failed', 'parsed'].includes(run.status)"
          :disabled="busy || !configured"
          @click="
            act(async () => {
              await api(`/imports/${run!.id}/parse`, {})
              await open(run!.id)
            })
          "
        >
          开始 / 重试解析</button
        ><button
          v-if="!['published', 'cancelled', 'publishing'].includes(run.status)"
          :disabled="busy"
          @click="
            act(async () => {
              setRun(await api(`/imports/${run!.id}/cancel`, {}))
              await refreshHistory()
            })
          "
        >
          取消导入
        </button>
      </div>
      <details>
        <summary>来源与版本信息</summary>
        <p>文档 ID：{{ run.document_id }}</p>
        <p class="import-hash">SHA-256：{{ run.sha256 }}</p>
        <p>基于版本：{{ run.base_version }} · 发布版本：{{ run.target_version || '尚未发布' }}</p>
      </details>
      <template v-if="run.items?.length">
        <section class="import-queue" aria-label="待确认题目">
          <h3>
            待确认清单 · 共 {{ counts.total }} 条
            <small
              >待确认 {{ counts.pending }} · 已接受 {{ counts.accepted }} · 已排除
              {{ counts.excluded }} · 有阻断 {{ counts.blocking }}</small
            >
          </h3>
          <div class="import-filters">
            <label
              >状态<select v-model="status" aria-label="审核状态筛选">
                <option value="">全部状态</option>
                <option value="pending">待确认</option>
                <option value="accepted">已接受</option>
                <option value="excluded">已排除</option>
              </select></label
            >
            <label
              >模块<select v-model="module" aria-label="模块筛选">
                <option value="">全部模块</option>
                <option v-for="name in modules" :key="name" :value="name">{{ name }}</option>
              </select></label
            >
            <label
              >搜索<input
                v-model="query"
                type="search"
                aria-label="搜索题目"
                placeholder="题目或模块"
              />
            </label>
          </div>
          <div class="import-queue-bar">
            <label class="checkbox-label"
              ><input
                type="checkbox"
                :checked="pageAll"
                :indeterminate.prop="pageSelected > 0 && !pageAll"
                aria-label="全选本页"
                @change="selectPage"
              />全选本页</label
            >
            <span>已选择 {{ selected.size }} 条</span>
            <button
              type="button"
              class="primary"
              :disabled="busy || readonly || !selected.size"
              @click="act(() => batch('accepted'))"
            >
              批量确认 {{ selected.size }} 条
            </button>
            <button
              type="button"
              :disabled="busy || readonly || !selected.size"
              @click="act(() => batch('excluded'))"
            >
              批量排除
            </button>
            <button type="button" :disabled="!selected.size" @click="selected = new Set()">
              清空选择
            </button>
          </div>
          <div class="import-queue-head">
            <span></span><span>题目</span><span>模块</span><span>展示目录</span><span>状态</span>
          </div>
          <ul class="import-queue-list">
            <li
              v-for="item in pageItems"
              :key="item.id"
              class="import-row"
              :class="{ 'import-row-active': item.id === detailId }"
            >
              <input
                type="checkbox"
                class="import-select"
                :checked="selected.has(item.id)"
                :aria-label="'选择 ' + item.data.title"
                @change="toggle(item.id)"
              />
              <button type="button" class="import-row-title" @click="detailId = item.id">
                {{ item.data.title || '（未命名）' }}
              </button>
              <span class="import-row-module">{{ item.data.module || '未分模块' }}</span>
              <span class="import-row-dir">
                {{ item.data.directory_paths.map((p) => p.join(' / ')).join('；') || '未设置' }}
              </span>
              <span class="import-row-state">
                <span v-if="item.status === 'accepted'" class="ok">已接受</span>
                <span v-else-if="item.status === 'excluded'" class="muted">已排除</span>
                <span v-else>待确认</span>
                <span v-if="item.blockers.length" class="warn"
                  >· {{ item.blockers.length }} 项待处理</span
                >
                <button
                  v-if="item.status === 'pending'"
                  type="button"
                  class="import-row-confirm"
                  :disabled="busy || readonly"
                  :aria-label="'确认 ' + item.data.title"
                  @click="confirmOne(item)"
                >
                  确认
                </button>
              </span>
            </li>
          </ul>
          <p v-if="!filtered.length" class="muted">当前筛选条件下没有草稿。</p>
          <div v-if="pages > 1" class="import-pager">
            <button type="button" :disabled="page <= 0" @click="page--">上一页</button>
            <span>第 {{ Math.min(page, pages - 1) + 1 }} / {{ pages }} 页</span>
            <button type="button" :disabled="page >= pages - 1" @click="page++">下一页</button>
          </div>
          <section v-if="detail" class="import-detail" aria-label="题目详情">
            <div class="import-detail-head">
              <h4>审核详情</h4>
              <button type="button" @click="detailId = ''">关闭</button>
            </div>
            <ImportItemEditor
              :image-scope="'import:' + run.id"
              :key="detail.id + ':' + run.revision"
              :item="detail"
              :busy="busy"
              :readonly="readonly"
              @save="(payload) => act(() => save(payload))"
            />
          </section>
        </section>
        <section
          class="import-publish"
          :aria-label="run.status === 'published' ? '发布结果' : '发布前预览'"
        >
          <h3>{{ run.status === 'published' ? '发布结果' : '发布前预览' }}</h3>
          <p>
            {{ counts.total }} 条草稿 · 接受 {{ counts.accepted }} · 排除 {{ counts.excluded }} ·
            有阻断项 {{ counts.blocking }}
          </p>
          <div v-if="run.status === 'published'" class="sync-success" role="status">
            <strong>已发布成功，题目和目录已更新，无需重复发布。</strong>
            <p v-if="run.target_version">
              发布版本：<code>{{ run.target_version }}</code>
            </p>
            <p>可前往“全部题库”查看；上方清单可继续查看已接受题目。</p>
          </div>
          <template v-else>
            <p v-if="run.summary.plan_checked === false" class="muted">
              发布预览会完整校验题库，可能需要几秒。
            </p>
            <button :disabled="busy || readonly" @click="act(loadPreview)">生成发布预览</button>
            <template v-if="preview">
              <p>
                新增 {{ preview.new_questions }} 道唯一题目，发布后共
                {{ preview.questions }} 题；新增 {{ preview.directories_added.length }} 个目录，移除
                {{ preview.directories_removed.length }} 个空目录。
              </p>
              <details>
                <summary>目录变化</summary>
                <p>新增：{{ preview.directories_added.map((n) => n.name).join(' / ') || '无' }}</p>
                <p>
                  移除：{{ preview.directories_removed.map((n) => n.name).join(' / ') || '无' }}
                </p>
              </details>
              <details>
                <summary>题目变化（更新 {{ preview.modified_questions }} 题）</summary>
                <ul>
                  <li
                    v-for="change in preview.question_changes"
                    :key="change.question_uid + change.title"
                  >
                    {{ change.action }} · {{ change.title }}
                  </li>
                </ul>
                <p v-for="rename in preview.directories_renamed" :key="rename.id">
                  目录重命名：{{ rename.before }} → {{ rename.after }}
                </p>
              </details>
            </template>
            <label class="checkbox-label"
              ><input
                v-model="confirm"
                type="checkbox"
                :disabled="readonly || busy || !run.summary.can_publish"
              />已逐题审核，确认发布题目和目录</label
            >
            <button
              class="primary"
              :disabled="busy || readonly || !run.summary.can_publish || !confirm"
              @click="act(publish)"
            >
              确认发布
            </button>
          </template>
        </section>
      </template>
    </template>
  </section>
</template>
