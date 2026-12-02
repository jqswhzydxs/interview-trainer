<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api/client'
import { useKnowledgeStore } from '../stores/knowledge'
import KnowledgeSources from '../components/knowledge/KnowledgeSources.vue'
import BoundEndpoints from '../components/knowledge/BoundEndpoints.vue'
import type { EntityKind, KnowledgeEntity, KnowledgeRelation, KnowledgeScope, KnowledgeSource, RelationType, ReviewDecision } from '../knowledge/types'

const knowledge = useKnowledgeStore()
const resumes = ref<{ id: string; display_name: string }[]>([])
const busy = ref(false), error = ref(''), notice = ref(''), loading = ref(true)
const tab = ref<'candidates' | 'published' | 'history'>('candidates')
const selectedReview = ref<{ kind: 'entity' | 'relation'; item: KnowledgeEntity | KnowledgeRelation } | null>(null)
const review = reactive({ reviewer: '', reason: '', decision: 'accept' as ReviewDecision, confirmed: false })
const publish = reactive({ reviewer: '', confirmed: false })
const entityForm = ref<{
  original: KnowledgeEntity | null; kind: EntityKind; external_id: string; name: string; domain: string; aliases: string;
  active: boolean; merge_to: string; sourceMode: string; sourceQuestion: string; reference: string; text: string
} | null>(null)
const relationForm = ref<{
  original: KnowledgeRelation | null; type: RelationType; from_id: string; to_id: string;
  action: 'assert' | 'withdraw'; reason: string; reference: string; text: string
} | null>(null)
const entities = computed(() => [...(knowledge.candidates?.entities || []), ...(knowledge.candidates?.public_entities || [])])
const privateScope = computed(() => knowledge.scope !== 'public')
const locked = computed(() => busy.value || !!knowledge.pending)
const entityKinds = computed<EntityKind[]>(() => privateScope.value ? ['knowledge', 'resume_question', 'project', 'requirement'] : ['knowledge', 'question', 'requirement'])
const kindNames: Record<EntityKind, string> = { knowledge: '知识点', question: '公开题目', resume_question: '简历题目', project: '项目', requirement: '岗位要求' }
const relationNames: Record<RelationType, string> = { covers: '覆盖', prerequisite: '先修', related_to: '相关' }
const decisionNames = { accept: '接受', reject: '驳回', request_changes: '要求补证' }
const name = (id: string) => (tab.value === 'published' ? [...(knowledge.graph?.entities || []), ...entities.value] : entities.value).find(entity => entity.id === id)?.revision.payload.name || id
const relationTitle = (item: KnowledgeRelation) => `${item.bound_endpoints?.from.revision.payload.name || item.from_id} → ${item.bound_endpoints?.to.revision.payload.name || item.to_id}`
const changeNames: Record<string, string> = { add: '新增', remove: '移除', revise: '修订', stop: '停用', merge: '合并', withdraw: '撤回' }
const isQuestion = (kind: EntityKind) => kind === 'question' || kind === 'resume_question'
function pretty(value: unknown) { return JSON.stringify(value, null, 2) }
const entityChanges = computed(() => {
  const form = entityForm.value, old = form?.original?.revision.payload
  if (!form || !old) return []
  const values = [
    ['名称', old.name, form.name], ['命名领域', old.domain, form.domain],
    ['别名', old.aliases.join('、'), form.aliases.split(/\n|,/).map(alias => alias.trim()).filter(Boolean).join('、')],
    ['启用', old.active ? '是' : '否', form.active ? '是' : '否'], ['合并目标', old.merge_to || '无', form.merge_to || '无'],
  ]
  return values.filter(([, before, after]) => before !== after)
})
function closePanels() { selectedReview.value = null; entityForm.value = null; relationForm.value = null; publish.confirmed = false; publish.reviewer = '' }
async function run(work: () => Promise<unknown>, message = '') {
  if (busy.value) return
  error.value = ''; notice.value = ''; busy.value = true
  try { await work(); if (message) notice.value = message }
  catch (failure) { error.value = failure instanceof Error ? failure.message : '操作失败，请重试。' }
  finally { busy.value = false }
}
async function init() {
  loading.value = true
  await run(async () => {
    await knowledge.loadCapabilities()
    if (knowledge.enabled) {
      resumes.value = await api('/resumes')
      const scope = knowledge.scope === 'public' || resumes.value.some(resume => knowledge.scope === `resume:${resume.id}`) ? knowledge.scope : 'public'
      await knowledge.loadScope(scope)
    }
  })
  loading.value = false
}
async function chooseScope(event: Event) {
  const scope = (event.target as HTMLSelectElement).value as KnowledgeScope
  closePanels(); tab.value = 'candidates'
  await run(() => knowledge.loadScope(scope))
}
function editEntity(original: KnowledgeEntity | null = null) {
  closePanels(); knowledge.clearPreview()
  const payload = original?.revision.payload
  const manual = payload?.sources.find(source => source.kind === 'manual')
  entityForm.value = { original, kind: original?.kind || 'knowledge', external_id: original?.external_id || '',
    name: payload?.name || '', domain: payload?.domain || '', aliases: payload?.aliases.join('\n') || '',
    active: payload?.active ?? true, merge_to: payload?.merge_to || '', sourceMode: 'manual', sourceQuestion: '',
    reference: typeof manual?.reference === 'string' ? manual.reference : '', text: typeof manual?.text === 'string' ? manual.text : '' }
}
function entitySources(): KnowledgeSource[] {
  const form = entityForm.value!
  if (isQuestion(form.kind)) return []
  if (form.sourceMode === 'question') {
    if (!form.sourceQuestion) throw new Error('请选择用于取证的当前题目。')
    return privateScope.value
      ? [{ kind: 'resume_question_current', resume_id: knowledge.scope.slice(7), resume_question_id: form.sourceQuestion }]
      : [{ kind: 'catalog_question', question_uid: form.sourceQuestion }]
  }
  if (!form.reference.trim() || !form.text.trim()) throw new Error('请填写来源定位和原文摘录。')
  return [{ kind: 'manual', reference: form.reference.trim(), text: form.text }]
}
async function saveEntity() {
  await run(async () => {
    const form = entityForm.value!
    const payload = { name: form.name.trim(), domain: form.domain.trim(), aliases: form.aliases.split(/\n|,/).map(alias => alias.trim()).filter(Boolean),
      active: form.active, merge_to: form.merge_to || null, sources: entitySources() }
    await knowledge.command(form.original ? '/knowledge/entities/' + encodeURIComponent(form.original.id) + '/revisions' : '/knowledge/entities', {
      ...(form.original ? { expected_revision_id: form.original.revision.id } : { kind: form.kind, ...(form.external_id ? { external_id: form.external_id } : {}) }), payload,
    })
    entityForm.value = null
  }, '候选修订已保存，仍须逐条审核后预览发布。')
}
function editRelation(original: KnowledgeRelation | null = null, withdraw = false) {
  closePanels(); knowledge.clearPreview()
  relationForm.value = { original, type: original?.type || 'covers', from_id: original?.from_id || '', to_id: original?.to_id || '',
    action: withdraw ? 'withdraw' : 'assert', reason: original?.revision.payload.reason || '', reference: '', text: '' }
}
async function saveRelation() {
  await run(async () => {
    const form = relationForm.value!
    if (!!form.reference.trim() !== !!form.text.trim()) throw new Error('补充证据时请同时填写来源定位和原文。')
    const sources = form.reference.trim() ? [{ kind: 'manual', reference: form.reference.trim(), text: form.text }] : []
    await knowledge.command(form.original ? '/knowledge/relations/' + encodeURIComponent(form.original.id) + '/revisions' : '/knowledge/relations', {
      ...(form.original ? { expected_revision_id: form.original.revision.id, action: form.action } : { type: form.type, from_id: form.from_id, to_id: form.to_id }),
      sources, reason: form.reason.trim(),
    })
    relationForm.value = null
  }, '关系候选已保存。撤回和补证修订同样需要审核及发布。')
}
function openReview(kind: 'entity' | 'relation', item: KnowledgeEntity | KnowledgeRelation) {
  closePanels(); knowledge.clearPreview()
  selectedReview.value = { kind, item }
  review.reviewer = knowledge.capabilities?.test_mode ? '测试模拟审核人' : ''
  review.reason = ''; review.decision = 'accept'; review.confirmed = false
}
async function submitReview() {
  if (!review.confirmed || !review.reviewer.trim() || !review.reason.trim()) return
  await run(async () => {
    const target = selectedReview.value!
    await knowledge.command('/knowledge/reviews', { target_kind: target.kind, revision_id: target.item.revision.id,
      expected_hash: target.item.revision.hash, decision: review.decision, reviewer_label: review.reviewer.trim(), reason: review.reason.trim(), confirmed: true })
    selectedReview.value = null
  }, knowledge.capabilities?.test_mode ? '测试模拟审核已记录，不计入真实人工审核结果。' : '审核已记录；候选尚未自动发布。')
}
async function previewRelease(id?: string) {
  closePanels()
  await run(() => knowledge.previewRelease(id))
  publish.reviewer = knowledge.capabilities?.test_mode ? '测试模拟发布核对人' : ''
}
async function confirmRelease() {
  if (!publish.confirmed || !publish.reviewer.trim()) return
  const rollback = knowledge.preview?.mode === 'rollback'
  await run(async () => { await knowledge.confirmRelease(publish.reviewer); publish.confirmed = false }, rollback ? '回滚版本已发布，历史记录保留。' : '知识版本已发布。')
}
function reviewLabel(item: KnowledgeEntity | KnowledgeRelation) {
  if (!item.review) return '待审核'
  return `${item.review.actor_kind === 'test_simulation' ? '测试模拟 · ' : ''}${decisionNames[item.review.decision]}`
}
onMounted(init)
</script>

<template>
  <main id="main-content" class="knowledge-page" aria-label="知识关系管理">
    <p v-if="loading" role="status">正在读取知识关系…</p>
    <div v-if="error" class="knowledge-alert" role="alert">{{ error }} <button type="button" :disabled="busy" @click="init">重新加载</button></div>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="!loading && !knowledge.enabled">{{ knowledge.capabilities?.enabled ? '知识关系数据库尚未准备好，请完成迁移后重试。' : '知识关系功能未启用。' }}</p>
    <template v-if="knowledge.enabled">
      <div v-if="knowledge.capabilities?.test_mode" class="knowledge-alert" data-testid="test-review-banner" role="status">
        测试模拟审核模式：本页决策记录为 test_simulation，不代表真实用户已核验关系语义。
      </div>
      <div class="knowledge-toolbar">
        <label for="knowledge-scope">数据范围
          <select id="knowledge-scope" :value="knowledge.scope" :disabled="locked" @change="chooseScope">
            <option value="public">公开题库</option>
            <option v-for="resume in resumes" :key="resume.id" :value="'resume:' + resume.id">私有 · {{ resume.display_name }}</option>
          </select>
        </label>
        <span class="knowledge-badge">{{ privateScope ? '简历私有范围' : '公开范围' }}</span>
        <button type="button" :disabled="locked" @click="run(() => knowledge.loadScope())">刷新</button>
      </div>
      <p class="muted">候选与已发布关系分开保存。每次审核绑定精确修订与原文；目录层级和 AI 整理均不代表关系已被证实。</p>
      <p v-if="privateScope" class="muted">私有关系只属于当前简历，可引用已发布公共知识点。整份简历删除会清除其私有知识历史；已导出的完整备份需单独清理。</p>
      <div v-if="knowledge.pending" class="knowledge-alert" role="alert">
        上次操作结果尚未确认。重试将使用相同请求标识，不会重复创建事实。
        <button type="button" :disabled="busy" @click="run(async () => { await knowledge.retryPending(); closePanels() }, '原请求结果已确认。')">重试原请求</button>
        <button type="button" :disabled="busy" @click="run(() => knowledge.cancelPending())">取消重试并刷新</button>
      </div>
      <nav class="knowledge-tabs" aria-label="知识关系视图">
        <button v-for="item in [{ id: 'candidates', label: '候选与审核' }, { id: 'published', label: '已发布关系' }, { id: 'history', label: '版本历史' }]" :key="item.id" type="button"
          :aria-pressed="tab === item.id" :disabled="locked" @click="tab = item.id as typeof tab">{{ item.label }}</button>
      </nav>

      <section v-if="tab === 'candidates'" aria-label="候选与审核">
        <div class="knowledge-toolbar">
          <h2>待核对候选</h2><button type="button" :disabled="locked" @click="editEntity()">新增节点</button>
          <button type="button" :disabled="locked" @click="editRelation()">新增关系</button>
          <button type="button" :disabled="locked" @click="previewRelease()">预览发布</button>
        </div>
        <p class="muted">节点 {{ knowledge.candidates?.entities.length || 0 }} · 关系 {{ knowledge.candidates?.relations.length || 0 }} · 活动版本 {{ knowledge.candidates?.active_release_id || '尚未发布' }}</p>
        <div class="knowledge-candidate-grid">
          <section aria-label="节点候选"><h3>节点</h3>
            <p v-if="!knowledge.candidates?.entities.length" class="muted">此范围暂无节点候选。</p>
            <article v-for="item in knowledge.candidates?.entities" :key="item.id" class="knowledge-card" :data-entity-id="item.id">
              <h4>{{ item.revision.payload.name }} <span class="knowledge-badge">{{ kindNames[item.kind] }}</span></h4>
              <p>{{ item.revision.payload.domain }} · 修订 {{ item.revision.ordinal }} · {{ reviewLabel(item) }}</p>
              <p v-if="item.revision.payload.aliases.length">别名：{{ item.revision.payload.aliases.join('、') }}</p>
              <p v-if="!item.revision.payload.active">已停用候选：发布后相关边将按可用性规则排除。</p>
              <p v-if="item.revision.payload.merge_to">合并指向：{{ name(item.revision.payload.merge_to) }}</p>
              <details><summary>身份、修订与来源</summary><p class="knowledge-id">{{ item.id }} / {{ item.revision.id }} / {{ item.revision.hash }}</p><KnowledgeSources :sources="item.revision.payload.sources" /></details>
              <div class="knowledge-actions"><button type="button" :disabled="locked" @click="editEntity(item)">编辑修订</button><button type="button" data-action="review" :disabled="locked" @click="openReview('entity', item)">审核节点</button></div>
            </article>
          </section>
          <section aria-label="关系候选"><h3>关系</h3>
            <p v-if="!knowledge.candidates?.relations.length" class="muted">此范围暂无关系候选。</p>
            <article v-for="item in knowledge.candidates?.relations" :key="item.id" class="knowledge-card" :data-relation-id="item.id">
              <h4>{{ relationTitle(item) }}</h4>
              <p>{{ relationNames[item.type] }} · {{ item.revision.payload.action === 'withdraw' ? '撤回待发布' : '声明关系' }} · {{ reviewLabel(item) }}</p>
              <p>{{ item.revision.payload.reason }}</p>
              <details><summary>端点修订与来源</summary><p class="knowledge-id">{{ item.revision.payload.endpoint_revisions.from }} → {{ item.revision.payload.endpoint_revisions.to }}</p><KnowledgeSources :sources="item.revision.payload.sources" /></details>
              <div class="knowledge-actions"><button type="button" :disabled="locked" @click="editRelation(item)">补证修订</button><button type="button" :disabled="locked" @click="editRelation(item, true)">撤回候选</button><button type="button" data-action="review" :disabled="locked" @click="openReview('relation', item)">审核关系</button></div>
            </article>
          </section>
        </div>
      </section>

      <form v-if="entityForm" class="knowledge-panel" data-testid="entity-form" @submit.prevent="saveEntity">
        <h2>{{ entityForm.original ? '新增节点修订' : '新增节点候选' }}</h2>
        <p v-if="entityForm.original" class="knowledge-id">保留稳定身份 {{ entityForm.original.id }}；基于 {{ entityForm.original.revision.id }} 创建新修订。</p>
        <div class="knowledge-form-grid">
          <label for="knowledge-kind">类型<select id="knowledge-kind" v-model="entityForm.kind" :disabled="!!entityForm.original || locked"><option v-for="kind in entityKinds" :key="kind" :value="kind">{{ kindNames[kind] }}</option></select></label>
          <label v-if="isQuestion(entityForm.kind)" for="knowledge-external">当前题目<select id="knowledge-external" v-model="entityForm.external_id" required :disabled="!!entityForm.original || locked"><option value="">请选择</option><option v-for="question in knowledge.sourceOptions" :key="question.id" :value="question.id">{{ question.title }} · {{ question.id }}</option></select></label>
          <label for="knowledge-name">名称<input id="knowledge-name" v-model="entityForm.name" required :disabled="locked" /></label>
          <label for="knowledge-domain">命名领域<input id="knowledge-domain" v-model="entityForm.domain" required :disabled="locked" /></label>
          <label for="knowledge-aliases">别名（每行一个）<textarea id="knowledge-aliases" v-model="entityForm.aliases" :disabled="locked" /></label>
          <label for="knowledge-merge">合并目标<select id="knowledge-merge" v-model="entityForm.merge_to" :disabled="locked"><option value="">不合并</option><option v-for="target in (knowledge.candidates?.entities || []).filter(item => item.id !== entityForm?.original?.id && item.kind === entityForm?.kind)" :key="target.id" :value="target.id">{{ target.revision.payload.name }} · {{ target.id }}</option></select></label>
        </div>
        <label class="knowledge-check"><input id="knowledge-active" v-model="entityForm.active" type="checkbox" :disabled="locked" />节点启用（取消后提交停用修订，历史保留）</label>
        <template v-if="!isQuestion(entityForm.kind)">
          <label for="knowledge-source-mode">证据类型<select id="knowledge-source-mode" v-model="entityForm.sourceMode" :disabled="locked"><option value="manual">人工提供原文</option><option value="question">当前范围题目原文</option></select></label>
          <label v-if="entityForm.sourceMode === 'question'" for="knowledge-source-question">来源题目<select id="knowledge-source-question" v-model="entityForm.sourceQuestion" required :disabled="locked"><option value="">请选择</option><option v-for="question in knowledge.sourceOptions" :key="question.id" :value="question.id">{{ question.title }}</option></select></label>
          <template v-else><label for="knowledge-reference">来源定位（文件、章节或链接）<input id="knowledge-reference" v-model="entityForm.reference" required :disabled="locked" /></label><label for="knowledge-evidence">原文摘录<textarea id="knowledge-evidence" v-model="entityForm.text" required rows="4" :disabled="locked" /></label></template>
        </template>
        <p v-else class="muted">保存时由服务端捕获当前题目完整内容及不可变来源；选择题目不会自动批准。</p>
        <template v-if="entityForm.original">
          <h3>本次修订差异</h3>
          <table v-if="entityChanges.length"><thead><tr><th>字段</th><th>修改前</th><th>本次修改</th></tr></thead><tbody><tr v-for="[field, before, after] in entityChanges" :key="field"><th>{{ field }}</th><td>{{ before }}</td><td>{{ after }}</td></tr></tbody></table>
          <p v-else class="muted">名称、别名、启用和合并目标尚无修改；来源将在保存时重新捕获。</p>
          <details><summary>修改前的精确修订</summary><pre>{{ pretty(entityForm.original.revision) }}</pre></details>
        </template>
        <div class="knowledge-actions"><button type="submit" :disabled="locked">保存节点候选</button><button type="button" :disabled="locked" @click="entityForm = null">取消编辑</button></div>
      </form>

      <form v-if="relationForm" class="knowledge-panel" data-testid="relation-form" @submit.prevent="saveRelation">
        <h2>{{ relationForm.original ? '新增关系修订' : '新增关系候选' }}</h2>
        <div class="knowledge-form-grid">
          <label for="knowledge-relation-type">关系<select id="knowledge-relation-type" v-model="relationForm.type" :disabled="!!relationForm.original || locked"><option value="covers">覆盖 covers</option><option value="prerequisite">先修 prerequisite（前置 → 后续）</option><option value="related_to">相关 related_to</option></select></label>
          <label for="knowledge-from">起点<select id="knowledge-from" v-model="relationForm.from_id" required :disabled="!!relationForm.original || locked"><option value="">请选择</option><option v-for="item in entities" :key="item.id" :value="item.id">{{ item.scope === 'public' && privateScope ? '公共 · ' : '' }}{{ kindNames[item.kind] }} · {{ item.revision.payload.name }}</option></select></label>
          <label for="knowledge-to">终点<select id="knowledge-to" v-model="relationForm.to_id" required :disabled="!!relationForm.original || locked"><option value="">请选择</option><option v-for="item in entities" :key="item.id" :value="item.id">{{ item.scope === 'public' && privateScope ? '公共 · ' : '' }}{{ kindNames[item.kind] }} · {{ item.revision.payload.name }}</option></select></label>
          <label v-if="relationForm.original" for="knowledge-relation-action">修订动作<select id="knowledge-relation-action" v-model="relationForm.action" :disabled="locked"><option value="assert">重新声明并绑定当前端点修订</option><option value="withdraw">撤回关系</option></select></label>
        </div>
        <p>方向：{{ name(relationForm.from_id) || '起点' }} → {{ name(relationForm.to_id) || '终点' }}</p>
        <label for="knowledge-relation-reason">关系依据 / 撤回理由<textarea id="knowledge-relation-reason" v-model="relationForm.reason" required :disabled="locked" /></label>
        <p class="muted">补充来源可留空以继承端点证据。先修语义仍须有充分原文，不能从目录推断。</p>
        <label for="knowledge-relation-reference">补充来源定位<input id="knowledge-relation-reference" v-model="relationForm.reference" :disabled="locked" /></label>
        <label for="knowledge-relation-evidence">补充原文<textarea id="knowledge-relation-evidence" v-model="relationForm.text" :disabled="locked" /></label>
        <details v-if="relationForm.original"><summary>修改前的精确修订</summary><pre>{{ pretty(relationForm.original.revision) }}</pre></details>
        <div class="knowledge-actions"><button type="submit" :disabled="locked">保存关系候选</button><button type="button" :disabled="locked" @click="relationForm = null">取消编辑</button></div>
      </form>

      <form v-if="selectedReview" class="knowledge-panel" data-testid="knowledge-review" @submit.prevent="submitReview">
        <h2>核对{{ selectedReview.kind === 'entity' ? '节点' : '关系' }}的精确修订</h2>
        <p v-if="selectedReview.kind === 'relation'">{{ relationTitle(selectedReview.item as KnowledgeRelation) }}</p>
        <BoundEndpoints v-if="selectedReview.kind === 'relation'" :relation="selectedReview.item as KnowledgeRelation" />
        <p class="knowledge-id">修订 {{ selectedReview.item.revision.id }} · 哈希 {{ selectedReview.item.revision.hash }}</p>
        <p v-if="selectedReview.item.revision.payload.prepared_by_kind === 'ai'">由 AI 整理；本次审核需独立核对原文与语义。</p>
        <pre>{{ pretty(selectedReview.item.revision.payload) }}</pre>
        <KnowledgeSources :sources="selectedReview.item.revision.payload.sources" />
        <label for="knowledge-review-decision">审核决定<select id="knowledge-review-decision" v-model="review.decision" :disabled="locked"><option value="accept">接受</option><option value="reject">驳回</option><option value="request_changes">要求补证</option></select></label>
        <label for="knowledge-reviewer">{{ knowledge.capabilities?.test_mode ? '测试模拟审核人' : '审核人' }}<input id="knowledge-reviewer" v-model="review.reviewer" required :disabled="locked" /></label>
        <label for="knowledge-review-reason">核对理由<textarea id="knowledge-review-reason" v-model="review.reason" required :disabled="locked" /></label>
        <label class="knowledge-check"><input id="knowledge-review-confirmed" v-model="review.confirmed" type="checkbox" :disabled="locked" />我已逐条核对以上精确修订、来源和关系方向，并确认此决定{{ knowledge.capabilities?.test_mode ? '仅作测试模拟' : '' }}。</label>
        <div class="knowledge-actions"><button type="submit" data-testid="submit-review" :disabled="locked || !review.confirmed || !review.reviewer.trim() || !review.reason.trim()">提交审核</button><button type="button" :disabled="locked" @click="selectedReview = null">取消审核</button></div>
      </form>

      <section v-if="knowledge.preview" class="knowledge-panel" data-testid="release-preview" aria-label="发布差异预览">
        <h2>{{ knowledge.preview.mode === 'rollback' ? '回滚差异预览' : '发布差异预览' }}</h2>
        <p>范围 {{ knowledge.preview.scope }} · 基于活动版本 {{ knowledge.preview.active_release_id || '无' }} · 公共基础版本 {{ knowledge.preview.public_base_release_id || '无' }}</p>
        <p>节点修订 {{ knowledge.preview.entity_revision_ids.length }} · 关系修订 {{ knowledge.preview.relation_revision_ids.length }}</p>
        <h3>变更</h3>
        <article v-for="change in knowledge.preview.changes.entries || []" :key="`${change.kind}:${change.id}`" class="knowledge-card" :data-change-id="change.id">
          <h4>{{ change.operation === 'rollback' ? '回滚 · ' : '' }}{{ changeNames[change.action] || change.action }} · {{ change.id }}</h4>
          <p>旧修订 {{ change.old_revision_id || '无' }} → 新修订 {{ change.new_revision_id || '无' }}</p>
          <section v-for="side in (['before', 'after'] as const)" :key="side" :aria-label="side === 'before' ? '变更前' : '变更后'">
            <template v-if="change[side]">
              <p>{{ side === 'before' ? '变更前' : '变更后' }}：{{ change.kind === 'entity' ? (change[side] as KnowledgeEntity).revision.payload.name : relationTitle(change[side] as KnowledgeRelation) }}</p>
              <BoundEndpoints v-if="change.kind === 'relation'" :relation="change[side] as KnowledgeRelation" />
              <KnowledgeSources :sources="change[side]!.revision.payload.sources" />
            </template>
          </section>
        </article>
        <details><summary>变更统计与完整差异</summary><pre>{{ pretty(knowledge.preview.changes) }}</pre></details>
        <h3>影响与不可用原因</h3><pre>{{ pretty(knowledge.preview.impacts) }}</pre>
        <details><summary>完整候选图与版本摘要</summary><pre>{{ pretty(knowledge.preview) }}</pre></details>
        <label for="knowledge-publish-reviewer">{{ knowledge.capabilities?.test_mode ? '测试模拟发布核对人' : '发布核对人' }}<input id="knowledge-publish-reviewer" v-model="publish.reviewer" :disabled="locked" /></label>
        <label class="knowledge-check"><input id="knowledge-publish-confirmed" v-model="publish.confirmed" type="checkbox" :disabled="locked" />已核对上述差异与影响，确认切换活动知识版本。{{ knowledge.capabilities?.test_mode ? '此操作为测试模拟。' : '' }}</label>
        <div class="knowledge-actions"><button type="button" :disabled="locked || !publish.confirmed || !publish.reviewer.trim()" @click="confirmRelease">{{ knowledge.preview.mode === 'rollback' ? '确认回滚' : '确认发布' }}</button><button type="button" :disabled="locked" @click="knowledge.clearPreview()">取消预览</button></div>
      </section>

      <section v-if="tab === 'published'" aria-label="已发布关系">
        <div class="knowledge-toolbar"><h2>{{ knowledge.graph?.historical ? '历史版本的当前可用性' : '当前已发布关系' }}</h2><button v-if="knowledge.graph?.historical" type="button" :disabled="locked" @click="run(() => knowledge.loadScope())">返回活动版本</button></div>
        <p>活动版本 {{ knowledge.graph?.active_release_id || '无' }} · 公共基础版本 {{ knowledge.graph?.public_base_release_id || '无' }}</p>
        <p>可用关系 {{ knowledge.graph?.relations.length || 0 }} · 当前不可用 {{ knowledge.graph?.unavailable.length || 0 }} · 节点 {{ knowledge.graph?.entities.length || 0 }}</p>
        <section v-if="knowledge.graph?.entities.length" aria-label="已发布节点">
          <h3>已发布节点</h3>
          <div class="knowledge-candidate-grid">
            <article v-for="item in knowledge.graph.entities" :key="item.id" class="knowledge-card" :data-published-entity="item.id">
              <h4>{{ item.revision.payload.name }} <span class="knowledge-badge">{{ kindNames[item.kind] }}</span></h4>
              <p>{{ item.usable === false ? '当前不可用' : '当前可用' }} · {{ item.revision.payload.domain }}</p>
              <p v-if="item.reasons?.length">{{ item.reasons.join('；') }}</p>
              <p v-if="item.canonical_id && item.canonical_id !== item.id" class="knowledge-id">规范身份 {{ item.canonical_id }}</p>
              <details><summary>节点修订与原文</summary><p class="knowledge-id">{{ item.id }} / {{ item.revision.id }} / {{ item.revision.hash }}</p><KnowledgeSources :sources="item.revision.payload.sources" /></details>
            </article>
          </div>
        </section>
        <h3>已发布关系</h3>
        <p v-if="!knowledge.graph?.relations.length" class="muted">没有当前可用的已发布关系。候选需独立审核并确认发布。</p>
        <article v-for="item in [...(knowledge.graph?.relations || []), ...(knowledge.graph?.unavailable || [])]" :key="item.id" class="knowledge-card" :data-published-relation="item.id">
          <h3>{{ relationTitle(item) }}</h3><p>{{ relationNames[item.type] }} · {{ item.usable === false ? '当前不可用' : '当前可用' }}</p>
          <BoundEndpoints :relation="item" />
          <p v-if="item.reasons?.length">{{ item.reasons.join('；') }}</p><p class="knowledge-id">修订 {{ item.revision.id }}</p><KnowledgeSources :sources="item.revision.payload.sources" />
        </article>
      </section>
      <section v-if="tab === 'history'" aria-label="知识版本历史">
        <h2>版本历史</h2><p class="muted">版本内容保持不可变；浏览和回滚均重新核对当前来源可用性，不保证历史来源仍然新鲜。</p>
        <p v-if="!knowledge.releases?.items.length">尚无发布版本。</p>
        <article v-for="release in knowledge.releases?.items" :key="release.id" class="knowledge-card" :data-release-id="release.id">
          <h3 class="knowledge-id">{{ release.id }} {{ release.id === knowledge.releases?.active_release_id ? '· 当前活动版本' : '' }}</h3>
          <p>{{ release.created_at }} · 公共基础版本 {{ release.public_base_release_id || '无' }}</p><p class="knowledge-id">{{ release.hash }}</p>
          <div class="knowledge-actions"><button type="button" :disabled="locked" @click="run(async () => { await knowledge.loadRelease(release.id); tab = 'published' })">查看此版本</button><button type="button" :disabled="locked" @click="previewRelease(release.id)">预览回滚</button></div>
        </article>
      </section>
    </template>
  </main>
</template>

<style scoped>
.knowledge-page { min-width: 0; }
.knowledge-toolbar, .knowledge-actions, .knowledge-tabs { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin: 16px 0; }
.knowledge-toolbar h2 { margin-right: auto; }
.knowledge-toolbar label { min-width: min(100%, 260px); }
.knowledge-page label { display: flex; flex-direction: column; gap: 8px; margin: 12px 0; }
.knowledge-page input:not([type=checkbox]), .knowledge-page select, .knowledge-page textarea { width: 100%; min-width: 0; min-height: 44px; }
.knowledge-page textarea { resize: vertical; }
.knowledge-page button { min-height: 44px; }
.knowledge-tabs [aria-pressed=true] { color: var(--green); border-color: var(--green); font-weight: 700; }
.knowledge-candidate-grid, .knowledge-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
.knowledge-card, .knowledge-panel { padding: 20px; margin: 16px 0; background: var(--paper); border: 1px solid var(--line); border-radius: 12px; min-width: 0; }
.knowledge-card h4 { font-size: 1rem; margin: 0 0 12px; }
.knowledge-panel { border-color: var(--green); }
.knowledge-page pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 360px; overflow: auto; font-size: .85rem; line-height: 1.6; padding: 12px; background: var(--paper); border-radius: 6px; }
.knowledge-id, .knowledge-card p { overflow-wrap: anywhere; }
.knowledge-id { font-size: .85rem; }
.knowledge-badge { display: inline-block; font-size: .8rem; border: 1px solid var(--line); padding: 4px 8px; border-radius: 6px; }
.knowledge-alert { padding: 16px; margin: 16px 0; border: 1px solid var(--green); border-radius: 8px; background: var(--paper); }
.knowledge-page .knowledge-check { display: flex; flex-direction: row; align-items: start; gap: 12px; line-height: 1.6; }
.knowledge-check input { margin-top: 5px; flex-shrink: 0; width: 18px; height: 18px; }
.knowledge-page table { width: 100%; table-layout: fixed; border-collapse: collapse; }
.knowledge-page td, .knowledge-page th { text-align: left; vertical-align: top; padding: 8px; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
.knowledge-page :deep(.knowledge-sources dl) { display: grid; grid-template-columns: minmax(80px, 1fr) minmax(0, 3fr); gap: 8px; }
.knowledge-page :deep(.knowledge-sources dd) { margin: 0; min-width: 0; }
.knowledge-page :deep(.knowledge-sources dt) { overflow-wrap: anywhere; font-size: .8rem; }
.knowledge-page :deep(.knowledge-sources pre) { margin: 0; }
@media (max-width: 760px) {
  .knowledge-candidate-grid, .knowledge-form-grid { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .knowledge-card, .knowledge-panel { padding: 16px; }
  .knowledge-toolbar label { width: 100%; }
  .knowledge-page :deep(.knowledge-sources dl) { grid-template-columns: minmax(0, 1fr); }
}
</style>
