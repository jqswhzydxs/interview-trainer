<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { FileText, Upload, FolderPlus } from 'lucide-vue-next'
import { api } from '../api/client'
import MarkdownContent from '../components/MarkdownContent.vue'
import ResumeQuestionCard from '../components/ResumeQuestionCard.vue'
import ResumeQuestionEditor from '../components/ResumeQuestionEditor.vue'
import ResumeQuestionImport from '../components/ResumeQuestionImport.vue'
import CatalogTree from '../components/CatalogTree.vue'
import { resumeCatalog } from '../resume/catalog'
import {
  directoryOptions,
  type ResumeDetail,
  type ResumeDirectory,
  type ResumeQuestion,
  type ResumeSummary,
} from '../resume/types'
import { readResume } from '../resume/upload'

const props = defineProps<{ knowledgeEnabled?: boolean; initialResumeId?: string; initialQuestionId?: string }>()
const emit = defineEmits<{ open: [id: string]; knowledge: [resumeId: string] }>()
const resumes = ref<ResumeSummary[]>([]),
  current = ref<ResumeDetail | null>(null)
const loading = ref(true),
  busy = ref(false),
  error = ref(''),
  notice = ref('')
const importOpen = ref(false),
  importer = ref<InstanceType<typeof ResumeQuestionImport>>()
const fileInput = ref<HTMLInputElement>(),
  directoryFilter = ref('all'),
  search = ref(''),
  creating = ref(false)
const editingQuestions = reactive(new Set<string>())
const hasQuestionDraft = computed(() => creating.value || editingQuestions.size > 0)
const mobileSection = ref<'resume' | 'directories' | 'questions'>('questions')
function tabKey(event: KeyboardEvent) {
  const sections = ['resume', 'directories', 'questions'] as const
  const index = sections.indexOf(mobileSection.value)
  const next =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? 2
        : event.key === 'ArrowRight'
          ? (index + 1) % 3
          : event.key === 'ArrowLeft'
            ? (index + 2) % 3
            : -1
  if (next < 0) return
  event.preventDefault()
  mobileSection.value = sections[next]!
  ;(event.currentTarget as HTMLElement)
    .querySelectorAll<HTMLButtonElement>('[role=tab]')
    [next]?.focus()
}
const rename = ref(false),
  displayName = ref('')
const directoryForm = ref<{
  id: string | null
  name: string
  parent_id: string
  oldParent: string | null
} | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined,
  disposed = false,
  requestVersion = 0
const active = computed(
  () =>
    !!current.value &&
    ['uploaded', 'analyzing', 'retrieving', 'assembling'].includes(current.value.status),
)
const options = computed(() => directoryOptions(current.value?.directories || []))
const tree = computed(() =>
  resumeCatalog(current.value?.directories || [], current.value?.questions || []),
)
const catalogQuestions = computed(() =>
  (current.value?.questions || []).map((q) => ({
    id: q.id,
    title: q.title,
    progress: q.learning_state,
  })),
)
const currentQuestion = ref<string | null>(null)
watch(
  () => current.value?.id,
  () => {
    currentQuestion.value = null
  },
)
function chooseDirectory(id: string) {
  if (busy.value || hasQuestionDraft.value) return
  directoryFilter.value = id
  currentQuestion.value = null
}
async function openQuestion(id: string) {
  if (busy.value || hasQuestionDraft.value) return
  const question = current.value?.questions.find((q) => q.id === id)
  if (!question) return
  directoryFilter.value = question.directory_id || 'uncategorized'
  search.value = ''
  currentQuestion.value = id
  mobileSection.value = 'questions'
  await nextTick()
  const card = document.getElementById('resume-question-' + id)
  card?.scrollIntoView?.({ block: 'start' })
  card?.focus({ preventScroll: true })
}
const selectedDirectory = computed(() =>
  current.value?.directories.find((d) => d.id === directoryFilter.value),
)
const steps: Record<string, string> = {
  uploaded: '等待分析',
  analyzing: '识别项目与知识点',
  retrieving: '检索知识库并重排',
  assembling: '整理专属目录',
  completed: '分析完成',
  failed: '分析失败',
  needs_ai_config: '等待模型配置',
}

function descendants(id: string): Set<string> {
  const ids = new Set([id])
  let previous = 0
  while (previous !== ids.size) {
    previous = ids.size
    current.value?.directories.forEach((d) => {
      if (d.parent_id && ids.has(d.parent_id)) ids.add(d.id)
    })
  }
  return ids
}
const parentOptions = computed(() => {
  const excluded = directoryForm.value?.id ? descendants(directoryForm.value.id) : new Set<string>()
  return options.value.filter((d) => !excluded.has(d.id))
})
const questions = computed(() => {
  const scope = directoryFilter.value === 'all' ? null : descendants(directoryFilter.value)
  const term = search.value.trim().toLocaleLowerCase()
  return (current.value?.questions || []).filter(
    (q) =>
      (!scope ||
        (directoryFilter.value === 'uncategorized'
          ? !q.directory_id
          : scope.has(q.directory_id || ''))) &&
      (!term || `${q.title}\n${q.answer}`.toLocaleLowerCase().includes(term)),
  )
})
function apply(detail: ResumeDetail) {
  if (current.value?.id !== detail.id) return
  current.value = detail
  resumes.value = resumes.value.map((r) => (r.id === detail.id ? detail : r))
  if (
    !['all', 'uncategorized'].includes(directoryFilter.value) &&
    !detail.directories.some((d) => d.id === directoryFilter.value)
  )
    directoryFilter.value = 'all'
}
function canLeave(): boolean {
  if (importOpen.value && importer.value && !importer.value.canLeave()) return false
  if (
    (creating.value || editingQuestions.size || directoryForm.value || rename.value) &&
    !window.confirm('有尚未保存的编辑，确定放弃并离开吗？')
  )
    return false
  editingQuestions.clear()
  creating.value = false
  directoryForm.value = null
  rename.value = false
  importOpen.value = false
  return true
}
defineExpose({ canLeave })

function openImport() {
  if (canLeave()) importOpen.value = true
}
function imported(detail: ResumeDetail) {
  current.value = detail
  resumes.value = [detail, ...resumes.value.filter((r) => r.id !== detail.id)]
  directoryFilter.value = 'all'
  search.value = ''
  importOpen.value = false
  notice.value = '简历题已导入，可继续编辑或删除。'
  mobileSection.value = 'questions'
  try {
    localStorage.setItem('resume-notebook:selected', detail.id)
  } catch {}
}

async function chooseResume(id: string) {
  if (busy.value || !canLeave()) return
  const version = ++requestVersion
  error.value = ''
  loading.value = true
  try {
    const detail = await api<ResumeDetail>('/resumes/' + id)
    if (version !== requestVersion || disposed) return
    current.value = detail
    mobileSection.value = 'questions'
    directoryFilter.value = 'all'
    search.value = ''
    try {
      localStorage.setItem('resume-notebook:selected', id)
    } catch {}
  } catch (e) {
    if (version === requestVersion) error.value = '加载失败：' + (e as Error).message
  } finally {
    if (version === requestVersion) loading.value = false
  }
}
async function selectResume(event: Event) {
  const select = event.target as HTMLSelectElement
  await chooseResume(select.value)
  select.value = current.value?.id || ''
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    resumes.value = await api<ResumeSummary[]>('/resumes')
    let selected = ''
    try {
      selected = localStorage.getItem('resume-notebook:selected') || ''
    } catch {}
    const target = props.initialResumeId
      ? resumes.value.find(r => r.id === props.initialResumeId)
      : resumes.value.find((r) => r.id === selected) || resumes.value[0]
    if (props.initialResumeId && !target) throw new Error('目标简历不存在或不可访问。')
    if (target) await chooseResume(target.id)
    if (props.initialQuestionId && current.value?.id === props.initialResumeId) await openQuestion(props.initialQuestionId)
  } catch (e) {
    error.value = '加载失败：' + (e as Error).message
  } finally {
    loading.value = false
  }
}
async function perform(label: string, work: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = label + '中…'
  try {
    await work()
    notice.value = label + '成功'
    return true
  } catch (e) {
    error.value = label + '失败：' + (e as Error).message
    notice.value = ''
    return false
  } finally {
    busy.value = false
  }
}
function schedulePoll() {
  clearTimeout(timer)
  if (!active.value || disposed) return
  timer = setTimeout(async () => {
    const id = current.value?.id
    if (!id) return
    try {
      const state = await api<ResumeSummary>(`/resumes/${id}/analysis-status`)
      if (disposed || id !== current.value?.id) return
      current.value = { ...current.value, ...state }
      resumes.value = resumes.value.map((r) => (r.id === id ? state : r))
      if (!['uploaded', 'analyzing', 'retrieving', 'assembling'].includes(state.status)) {
        const detail = await api<ResumeDetail>('/resumes/' + id)
        if (!disposed) apply(detail)
      }
    } catch (e) {
      if (!disposed && id === current.value?.id)
        error.value = '分析状态读取失败：' + (e as Error).message
    } finally {
      schedulePoll()
    }
  }, 1200)
}
watch(() => [current.value?.id, current.value?.status], schedulePoll)
async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !canLeave()) return
  await perform('上传', async () => {
    const body = await readResume(file)
    const detail = await api<ResumeDetail>('/resumes', body)
    current.value = detail
    resumes.value.unshift(detail)
    directoryFilter.value = 'all'
    search.value = ''
    try {
      localStorage.setItem('resume-notebook:selected', detail.id)
    } catch {}
  })
}
async function analyze() {
  const id = current.value!.id
  await perform('提交分析', async () => {
    const state = await api<ResumeSummary>(`/resumes/${id}/analyze`, {})
    if (current.value?.id === id) current.value = { ...current.value, ...state }
  })
}
async function deleteResume() {
  if (!window.confirm('删除这份笔记及其中的全部题目、上传文件和私有知识关系（含来源摘录、审核及版本历史）？此操作无法恢复。已导出的 ZIP 和既有自动 SQLite 快照不会随之删除，请自行清理。')) return
  if (!canLeave()) return
  const id = current.value!.id
  const ok = await perform('删除', async () => {
    await api('/resumes/' + id, undefined, 'DELETE')
    resumes.value = resumes.value.filter((r) => r.id !== id)
    current.value = null
  })
  if (ok && resumes.value[0]) await chooseResume(resumes.value[0].id)
}
async function saveName() {
  await perform('保存', async () => {
    apply(
      await api<ResumeDetail>(
        '/resumes/' + current.value!.id,
        { display_name: displayName.value.trim() },
        'PATCH',
      ),
    )
    rename.value = false
  })
}
function beginRename() {
  displayName.value = current.value!.display_name
  rename.value = true
}
function newDirectory(child: boolean) {
  directoryForm.value = {
    id: null,
    name: '',
    parent_id: child ? selectedDirectory.value?.id || '' : '',
    oldParent: null,
  }
}
function editDirectory() {
  const d = selectedDirectory.value!
  directoryForm.value = {
    id: d.id,
    name: d.name,
    parent_id: d.parent_id || '',
    oldParent: d.parent_id,
  }
}
async function saveDirectory() {
  const form = directoryForm.value!,
    id = current.value!.id
  await perform('保存', async () => {
    const body = form.id
      ? {
          resume_id: id,
          name: form.name.trim(),
          ...((form.parent_id || null) !== form.oldParent
            ? { parent_id: form.parent_id || null }
            : {}),
        }
      : { name: form.name.trim(), parent_id: form.parent_id || null }
    const path = form.id ? '/resume-directories/' + form.id : `/resumes/${id}/directories`
    apply(await api<ResumeDetail>(path, body, form.id ? 'PATCH' : 'POST'))
    directoryForm.value = null
  })
}
async function removeDirectory() {
  const d = selectedDirectory.value!
  if (!window.confirm(`删除目录“${d.name}”？其中题目和子目录将移到上级，内容会保留。`)) return
  await perform('删除', async () => {
    apply(
      await api<ResumeDetail>(
        `/resume-directories/${d.id}?resume_id=${current.value!.id}&strategy=move_to_parent`,
        undefined,
        'DELETE',
      ),
    )
  })
}
const ordered = <T extends { position: number; id: string }>(items: T[]) =>
  [...items].sort((a, b) => a.position - b.position || a.id.localeCompare(b.id))
const directorySiblings = computed(() =>
  ordered(
    current.value?.directories.filter((d) => d.parent_id === selectedDirectory.value?.parent_id) ||
      [],
  ),
)
function siblings(question: ResumeQuestion) {
  return ordered(
    current.value?.questions.filter((q) => q.directory_id === question.directory_id) || [],
  )
}
async function shift(
  items: (ResumeQuestion | ResumeDirectory)[],
  item: ResumeQuestion | ResumeDirectory,
  offset: number,
  directories = false,
) {
  const ids = items.map((q) => q.id),
    from = ids.indexOf(item.id),
    to = from + offset
  if (from < 0 || to < 0 || to >= ids.length) return
  ;[ids[from], ids[to]] = [ids[to]!, ids[from]!]
  const parent = directories
    ? (item as ResumeDirectory).parent_id
    : (item as ResumeQuestion).directory_id
  await perform('保存排序', async () => {
    apply(
      await api<ResumeDetail>(
        `/resumes/${current.value!.id}/${directories ? 'directories' : 'questions'}/reorder`,
        { parent_id: parent, ids },
      ),
    )
  })
}
async function saveQuestion(
  value: { title: string; answer: string; directory_id: string | null },
  question?: ResumeQuestion,
  done?: () => void,
) {
  const id = current.value!.id
  await perform('保存', async () => {
    const body = question
      ? {
          resume_id: id,
          title: value.title,
          answer: value.answer,
          ...(value.directory_id !== question.directory_id
            ? { directory_id: value.directory_id }
            : {}),
        }
      : value
    apply(
      await api<ResumeDetail>(
        question ? '/resume-questions/' + question.id : `/resumes/${id}/questions`,
        body,
        question ? 'PATCH' : 'POST',
      ),
    )
    creating.value = false
    if (question) editingQuestions.delete(question.id)
    done?.()
  })
}
async function removeQuestion(q: ResumeQuestion) {
  if (!window.confirm('删除这道简历题目？全局题库会保留。此题的私有知识关系和历史来源摘录保留，但将标记当前不可用；如需清除这些私有历史，请删除整份笔记。已导出的 ZIP 和既有自动 SQLite 快照需自行清理。')) return
  await perform('删除', async () => {
    apply(
      await api<ResumeDetail>(
        `/resume-questions/${q.id}?resume_id=${current.value!.id}`,
        undefined,
        'DELETE',
      ),
    )
    editingQuestions.delete(q.id)
  })
}
async function restore(q: ResumeQuestion) {
  if (!window.confirm('用保存的来源快照恢复标题和答案？当前副本的修改将被替换。')) return
  await perform('恢复原文', async () => {
    apply(
      await api<ResumeDetail>(`/resume-questions/${q.id}/restore-source`, {
        resume_id: current.value!.id,
      }),
    )
  })
}
function openGlobal(id: string) {
  if (canLeave()) emit('open', id)
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (creating.value || editingQuestions.size || directoryForm.value || rename.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}
onMounted(() => {
  load()
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => {
  disposed = true
  requestVersion++
  clearTimeout(timer)
  window.removeEventListener('beforeunload', beforeUnload)
})
</script>

<template>
  <section class="resume-notebook" aria-label="简历专属面试笔记">
    <div class="resume-toolbar">
      <div>
        <h2>专属面试笔记</h2>
      </div>
      <div class="resume-actions">
        <button :disabled="busy || loading || importOpen" @click="openImport">上传简历题</button>
        <button class="primary" :disabled="busy || importOpen" @click="fileInput?.click()">
          <Upload :size="17" />上传 Markdown 简历
        </button>
        <input
          ref="fileInput"
          class="sr-only"
          type="file"
          accept=".md,text/markdown"
          aria-label="上传 Markdown 简历"
          :disabled="busy"
          @change="upload"
        />
      </div>
    </div>
    <div v-if="error" class="resume-error" role="alert">
      {{ error }}
      <button :disabled="busy" @click="current ? chooseResume(current.id) : load()">
        重新加载
      </button>
    </div>
    <p v-show="notice" class="resume-save-state" role="status" aria-live="polite">{{ notice }}</p>
    <ResumeQuestionImport
      v-if="importOpen"
      ref="importer"
      :current="current"
      :directories="options"
      @close="importOpen = false"
      @imported="imported"
    />
    <template v-else>
      <p v-if="loading" role="status">正在加载简历笔记…</p>
      <div v-else-if="!resumes.length" class="resume-empty">
        <FileText :size="38" aria-hidden="true" />
        <h3>暂无简历笔记</h3>
        <p class="muted">
          仅支持 UTF-8 / UTF-8 BOM 的 .md 文件，最大 2 MB。分析会将简历发送到已配置的模型服务。
        </p>
      </div>
      <p v-if="current && !loading && props.initialQuestionId && current.id === props.initialResumeId" class="muted" role="note">从学习路径打开：此私有题仅供阅读；关联公共原题的学习状态不代表本私有题已掌握，阅读不会新增私有评分。</p>
      <div v-if="current && !loading" :key="current.id" class="resume-layout catalog-layout">
        <div class="resume-mobile-tabs" role="tablist" aria-label="简历笔记视图" @keydown="tabKey">
          <button
            id="resume-tab-document"
            role="tab"
            :aria-selected="mobileSection === 'resume'"
            aria-controls="resume-document-panel"
            @click="mobileSection = 'resume'"
          >
            简历
          </button>
          <button
            id="resume-tab-directories"
            role="tab"
            :aria-selected="mobileSection === 'directories'"
            aria-controls="resume-directory-panel"
            @click="mobileSection = 'directories'"
          >
            目录
          </button>
          <button
            id="resume-tab-questions"
            role="tab"
            :aria-selected="mobileSection === 'questions'"
            aria-controls="resume-question-panel"
            @click="mobileSection = 'questions'"
          >
            题目
          </button>
          <p>{{ current.display_name }} · {{ current.questions.length }} 题</p>
        </div>
        <aside
          id="resume-document-panel"
          class="resume-sidebar"
          :class="{ 'resume-mobile-hidden': mobileSection !== 'resume' }"
          role="tabpanel"
          aria-labelledby="resume-tab-document"
        >
          <div class="resume-selector-field">
            <label for="resume-select">我的简历 · {{ resumes.length }}</label>
            <select id="resume-select" :value="current.id" :disabled="busy" @change="selectResume">
              <option v-for="r in resumes" :key="r.id" :value="r.id">{{ r.display_name }}</option>
            </select>
          </div>
          <div class="resume-actions resume-document-actions">
            <button v-if="knowledgeEnabled" :disabled="busy || hasQuestionDraft" @click="emit('knowledge', current.id)">私有知识关系</button>
            <button :disabled="busy" @click="beginRename">
              {{ current.source_kind === 'questions' ? '重命名笔记' : '重命名简历' }}
            </button>
            <button
              v-if="current.source_kind !== 'questions'"
              :disabled="busy || active"
              @click="analyze"
            >
              重新分析
            </button>
            <button :disabled="busy" @click="deleteResume">
              {{ current.source_kind === 'questions' ? '删除笔记' : '删除简历' }}
            </button>
          </div>
          <form v-if="rename" class="resume-editor resume-rename-form" @submit.prevent="saveName">
            <label for="resume-name">{{
              current.source_kind === 'questions' ? '笔记名称' : '简历名称'
            }}</label><input id="resume-name" v-model="displayName" required maxlength="255" />
            <button class="primary" :disabled="busy || !displayName.trim()">保存名称</button
            ><button type="button" :disabled="busy" @click="rename = false">取消</button>
          </form>
          <details class="resume-original">
            <summary>
              {{ current.source_kind === 'questions' ? '查看题目文档原文' : '查看简历原文' }}
            </summary>
            <p class="muted resume-filename">
              {{ current.filename }} ·
              {{
                current.source_kind === 'questions'
                  ? '已导入'
                  : `第 ${current.analysis_version} 版 · ${steps[current.status]}`
              }}
            </p>
            <MarkdownContent :content="current.content" :image-scope="'resume:' + current.id" />
          </details>
        </aside>
        <div
          id="resume-directory-panel"
          class="resume-directory-panel catalog-panel"
          :class="{ 'resume-mobile-hidden': mobileSection !== 'directories' }"
          role="tabpanel"
          aria-labelledby="resume-tab-directories"
        >
          <CatalogTree
            :nodes="tree"
            :questions="catalogQuestions"
            :selected="directoryFilter === 'all' ? '' : directoryFilter"
            :current="currentQuestion"
            :total="current.questions.length"
            title="笔记目录"
            all-label="全部题目"
            :disabled="busy || hasQuestionDraft"
            @choose="chooseDirectory($event.id)"
            @question="openQuestion"
            @reset="chooseDirectory('all')"
          >
            <div class="resume-actions resume-directory-actions">
              <button :disabled="busy" @click="newDirectory(false)">
                <FolderPlus :size="16" />新建根目录
              </button>
              <button :disabled="busy || !selectedDirectory" @click="newDirectory(true)">
                新建子目录
              </button>
              <button :disabled="busy || !selectedDirectory" @click="editDirectory">
                重命名或移动目录
              </button>
              <button :disabled="busy || !selectedDirectory" @click="removeDirectory">
                删除目录
              </button>
              <button
                :disabled="
                  busy || !selectedDirectory || directorySiblings[0]?.id === selectedDirectory.id
                "
                @click="shift(directorySiblings, selectedDirectory!, -1, true)"
              >
                目录上移
              </button>
              <button
                :disabled="
                  busy ||
                  !selectedDirectory ||
                  directorySiblings.at(-1)?.id === selectedDirectory.id
                "
                @click="shift(directorySiblings, selectedDirectory!, 1, true)"
              >
                目录下移
              </button>
            </div>
            <form v-if="directoryForm" class="resume-editor" @submit.prevent="saveDirectory">
              <label for="directory-name">目录名称</label
              ><input id="directory-name" v-model="directoryForm.name" required maxlength="300" />
              <label for="directory-parent">上级目录</label
              ><select id="directory-parent" v-model="directoryForm.parent_id">
                <option value="">根目录</option>
                <option v-for="d in parentOptions" :key="d.id" :value="d.id">{{ d.path }}</option>
              </select>
              <button class="primary" :disabled="busy || !directoryForm.name.trim()">
                保存目录</button
              ><button type="button" :disabled="busy" @click="directoryForm = null">取消</button>
            </form>
          </CatalogTree>
        </div>
        <main
          id="resume-question-panel"
          class="resume-questions-panel"
          :class="{ 'resume-mobile-hidden': mobileSection !== 'questions' }"
          role="tabpanel"
          aria-labelledby="resume-tab-questions"
        >
          <div v-if="active" class="resume-analysis" role="status">
            <strong>{{ steps[current.status] }} · {{ current.progress }}%</strong
            ><progress :value="current.progress" max="100" :aria-label="steps[current.status]" />
          </div>
          <div v-if="current.error" class="resume-error" role="alert">
            <strong>{{ steps[current.status] }}</strong>
            <p>{{ current.error }}</p>
            <button :disabled="busy || active" @click="analyze">重新分析</button>
          </div>
          <p v-for="warning in current.warnings" :key="warning" class="muted">{{ warning }}</p>
          <div class="resume-question-toolbar">
            <label for="resume-search"
              >搜索当前简历题目<input
                id="resume-search"
                v-model="search"
                type="search"
                :disabled="hasQuestionDraft"
                placeholder="搜索标题或答案" /></label
            ><button :disabled="busy || hasQuestionDraft" @click="creating = true">
              新增自定义题目
            </button>
          </div>
          <p class="muted">
            {{ selectedDirectory?.name || (directoryFilter === 'all' ? '全部题目' : '未分类') }} ·
            {{ questions.length }} 题
          </p>
          <ResumeQuestionEditor
            v-if="creating"
            :directories="options"
            :directory-id="selectedDirectory?.id"
            :busy="busy"
            @save="(value) => saveQuestion(value)"
            @cancel="creating = false"
          />
          <p v-if="!questions.length && !creating" class="resume-empty">
            {{ active ? '正在准备这份简历的题目…' : '暂无题目' }}
          </p>
          <ResumeQuestionCard
            v-for="q in questions"
            :key="q.id"
            :question="q"
            :directories="options"
            :busy="busy"
            :first="siblings(q)[0]?.id === q.id"
            :last="siblings(q).at(-1)?.id === q.id"
            @editing="
              (value) => (value ? editingQuestions.add(q.id) : editingQuestions.delete(q.id))
            "
            @save="(value, done) => saveQuestion(value, q, done)"
            @remove="removeQuestion(q)"
            @restore="restore(q)"
            @shift="(offset) => shift(siblings(q), q, offset)"
            @open="openGlobal"
          />
        </main>
      </div>
    </template>
  </section>
</template>

<style scoped>
.resume-toolbar,
.resume-actions,
.resume-question-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.resume-toolbar {
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}
.resume-toolbar h2 {
  margin: 0;
  font-size: 1.25rem;
}
.resume-save-state {
  min-height: 25px;
  margin: 8px 0;
  color: var(--green);
}
.resume-mobile-tabs {
  display: none;
}
.resume-sidebar,
.resume-questions-panel {
  min-width: 0;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 24px;
}
.resume-sidebar {
  grid-column: 1 / -1;
  display: grid;
  grid-template-columns: minmax(240px, 400px) minmax(0, 1fr) auto;
  align-items: end;
  gap: 16px;
}
.resume-selector-field {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.resume-selector-field > label {
  font-weight: 600;
  font-size: 0.875rem;
  white-space: nowrap;
}
.resume-selector-field > select {
  width: 100%;
  min-height: 48px;
}
.resume-document-actions {
  justify-content: flex-end;
}
.resume-document-actions button,
.resume-question-toolbar > button {
  min-height: 48px;
}
.resume-sidebar > .resume-rename-form {
  grid-column: 1 / -1;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  align-items: end;
  margin: 0;
}
.resume-rename-form label {
  grid-column: 1 / -1;
}
.resume-notebook .resume-directory-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: stretch;
  gap: 8px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
}
.resume-directory-actions button {
  padding-inline: 8px;
  font-size: 0.8125rem;
}
.resume-filename {
  font-size: 0.8rem;
  margin: 12px 0;
  overflow-wrap: anywhere;
}
.resume-error {
  padding: 14px;
  border: 1px solid var(--danger);
  border-radius: 8px;
  color: var(--danger);
  margin-bottom: 12px;
  overflow-wrap: anywhere;
}
.resume-empty {
  text-align: center;
  background: var(--paper);
  border: 1px dashed var(--line);
  border-radius: 12px;
  padding: 36px 20px;
}
.resume-empty h3 {
  margin-top: 12px;
}
.resume-empty svg {
  color: var(--green);
}
.resume-analysis {
  padding: 16px;
  background: var(--green-soft);
  border-radius: 8px;
  margin-bottom: 16px;
}
.resume-analysis p {
  font-size: 0.85rem;
  margin: 8px 0 0;
}
.resume-analysis progress {
  display: block;
  width: 100%;
  height: 9px;
  margin-top: 10px;
  accent-color: var(--green);
}
.resume-question-toolbar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 16px;
  margin-bottom: 20px;
}
.resume-question-toolbar label {
  display: grid;
  gap: 8px;
  font-size: 0.875rem;
  min-width: 0;
}
.resume-question-toolbar input {
  width: 100%;
  min-height: 48px;
}
.resume-original {
  margin: 0;
  min-width: 0;
}
.resume-original summary {
  cursor: pointer;
  font-size: 0.875rem;
  min-height: 48px;
  align-content: center;
  padding: 10px 14px;
  border: 1px solid var(--line);
  border-radius: 7px;
}
.resume-original[open] {
  grid-column: 1 / -1;
}
.resume-original[open] summary {
  width: fit-content;
}
.resume-original :deep(.markdown) {
  max-height: 460px;
  overflow: auto;
  font-size: 0.85rem;
}
.resume-notebook :deep(.resume-editor) {
  display: grid;
  gap: 10px;
  margin: 16px 0;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: 8px;
  min-width: 0;
}
.resume-notebook :deep(textarea) {
  width: 100%;
  resize: vertical;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 12px;
  background: var(--paper);
  line-height: 1.65;
  min-width: 0;
}
.resume-notebook :deep(.resume-preview) {
  padding: 12px;
  min-height: 180px;
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow-wrap: anywhere;
}
.resume-notebook :deep(.resume-question .resume-actions),
.resume-notebook :deep(.resume-editor .resume-actions) {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.resume-notebook :deep(.resume-question) {
  border-top: 1px solid var(--line);
  padding: 28px 0;
  min-width: 0;
  overflow-wrap: anywhere;
}
.resume-notebook :deep(.resume-question h3) {
  font-size: 1.25rem;
  line-height: 1.6;
  margin: 0 0 20px;
}
.resume-notebook :deep(.resume-source) {
  margin-top: 16px;
  font-size: 0.9rem;
}
.resume-notebook :deep(.resume-source summary) {
  cursor: pointer;
  color: var(--green);
  padding: 10px 0;
}
.resume-notebook :deep(.resume-source-location) {
  overflow-wrap: anywhere;
}
.resume-notebook :deep(blockquote) {
  margin: 8px 0;
  padding: 8px 14px;
  border-left: 3px solid var(--line);
  white-space: pre-wrap;
}
.resume-notebook :deep(.markdown) {
  overflow-wrap: anywhere;
  min-width: 0;
}
.resume-notebook :deep(.markdown pre) {
  max-width: 100%;
}
@media (max-width: 1100px) {
  .resume-sidebar {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .resume-original {
    grid-column: 1 / -1;
  }
  .resume-original summary {
    width: fit-content;
  }
  .resume-questions-panel {
    padding: 20px;
  }
}
@media (max-width: 720px) {
  .resume-mobile-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    width: 100%;
  }
  .resume-mobile-tabs button {
    flex: 1;
  }
  .resume-mobile-tabs button[aria-selected='true'] {
    background: var(--green);
    color: var(--paper);
  }
  .resume-mobile-tabs p {
    flex-basis: 100%;
    margin: 0;
    font-size: 0.85rem;
    color: var(--muted);
  }
  .resume-mobile-hidden {
    display: none;
  }
  .resume-layout {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .resume-sidebar,
  .resume-questions-panel {
    width: 100%;
    padding: 16px;
  }
  .resume-sidebar {
    grid-template-columns: minmax(0, 1fr);
  }
  .resume-selector-field {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
  .resume-document-actions {
    justify-content: flex-start;
  }
  .resume-directory-panel {
    width: 100%;
    position: static;
    max-height: none;
  }
  .resume-toolbar > .resume-actions {
    width: 100%;
    display: grid;
    grid-template-columns: 1fr;
  }
  .resume-toolbar button {
    flex: 1;
  }
  .resume-question-toolbar {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
  .resume-notebook :deep(.resume-actions button) {
    padding-inline: 12px;
  }
}
</style>
