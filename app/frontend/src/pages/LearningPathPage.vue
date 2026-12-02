<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, ApiError } from '../api/client'
import { useLearningPathStore } from '../stores/learning-path'
import KnowledgeSources from '../components/knowledge/KnowledgeSources.vue'
import PathProjectContext from '../components/knowledge/PathProjectContext.vue'
import type { KnowledgeRelation } from '../knowledge/types'
import type { KnowledgeScope } from '../knowledge/types'
import type { GoalDraft, PathGoal, PathStep, EvidenceState } from '../knowledge/path-types'

const emit = defineEmits<{ open: [question: { id: string; kind: 'question' | 'resume_question'; scope: KnowledgeScope }]; knowledge: [scope: KnowledgeScope] }>()
const paths = useLearningPathStore()
const busy = ref(false), error = ref(''), notice = ref(''), reviewer = ref(''), confirmed = ref(false)
const resumes = ref<{ id: string; display_name: string }[]>([])
const editing = ref<{ id?: string; role: string; status: 'active' | 'archived'; priorities: Record<string, '' | 'must' | 'nice'>
  nature: GoalDraft['provenance']['source_nature']; reference: string; url: string; acquired: string
  validity: GoalDraft['provenance']['validity']; validUntil: string; accepted: boolean } | null>(null)
const requirements = computed(() => (paths.graph?.entities || []).filter(n => n.kind === 'requirement' && n.usable !== false && n.review?.decision === 'accept'))
const locked = computed(() => busy.value || !!paths.pending)
const stateNames: Record<EvidenceState, string> = { unknown: '证据未知', weak: '薄弱信号', developing: '仍需巩固', conflict: '证据冲突', ready_by_rule: '规则已满足', ready_by_question_rule: '题目规则已满足' }
const actionNames = { diagnose: '建议诊断', practice: '建议练习', blocked: '前置尚未满足', study_gap: '缺少可用题目', read_only_gap: '私有只读缺口' }
const reasonNames: Record<string, string> = { NO_QUESTION: '没有可用的覆盖题目', COVERAGE_INCOMPLETE: '部分覆盖来源不可用', PARTIAL_EVIDENCE: '覆盖证据不足',
  MULTI_COVERAGE_UNATTRIBUTED: '一道题涉及多个知识点，正向反馈不能分别归因', QUESTION_EVIDENCE_CONFLICT: '题目证据存在冲突', RELATED_QUESTION_WEAK: '关联题有薄弱信号',
  READY_BY_RULE: '全部覆盖符合规则', DEVELOPING: '仍需巩固', ROLE_RELEVANT: '岗位要求直接涉及', PREREQUISITE_GAP: '岗位内容的先修缺口', PREREQUISITE_BLOCKED: '仍有未满足祖先', UNAVAILABLE_PREREQUISITE: '存在失效先修断言' }
const errorNames: Record<string, string> = { PATH_INPUT_CHANGED: '学习证据、目标或来源已变化。旧页面已清除，请刷新后重新生成。',
  GOAL_GRAPH_STALE: '知识版本已更新，请重新预览并确认目标版本。', PUBLIC_BASE_STALE: '私有范围的公共基础版本已变化，请先在知识关系中审核重基，再更新目标。',
  GOAL_SOURCE_EXPIRED: '目标来源已到期，请更新来源并确认新的目标版本。', GOAL_SOURCE_WITHDRAWN: '目标来源已撤回，暂不能生成路径。', GOAL_ARCHIVED: '目标已归档；需要时可编辑为启用并明确确认。',
  GOAL_SNAPSHOT_CONFIRMATION_REQUIRED: '来源有效性未知，请先明确选择按此快照制定学习目标。', GOAL_REQUIRED: '请先选择已确认的学习目标。',
  PAGE_DAY_CHANGED: '已跨过新加坡日期边界，旧页面已清除，请重新生成。', PAGE_EXPIRED: '本次分页已过期，请重新生成。', PAGE_CLOCK_CHANGED: '观察时钟发生回拨，请校准时间后重新生成。',
  CONTEXT_CHANGED: '本机签名或恢复上下文已变化，请重新开始。', CURSOR_INVALID: '分页凭据无效，旧页面已清除，请重新生成。',
  REQUEST_KEY_RETIRED: '此请求已终止，不能再次执行。请刷新目标列表确认删除结果，不会自动重建目标。',
  SIGNING_NOT_CONFIGURED: '学习路径的本机签名尚未配置，请查看操作说明。', PATH_DISABLED: '学习路径功能已关闭；历史学习与复习仍可使用。',
  GOAL_NOT_FOUND: '目标已删除或当前范围不可访问，旧页面已清除。', SCOPE_MISMATCH: '当前范围不可访问，请选择可用范围。',
  GOAL_REVISION_CHANGED: '目标版本已变化，请刷新并重新预览。', GOAL_PREVIEW_CHANGED: '预览依据已变化，请重新核对目标。', PREVIEW_EXPIRED: '目标预览已过期，请重新预览。' }
const nodeName = (id: string) => paths.current?.reason_dag.nodes.find(n => n.id === id)?.revision.payload.name || id
const relationState = (edge: KnowledgeRelation) => edge.revision.payload.action === 'withdraw' ? '已撤回（历史记录）'
  : edge.usable === false ? `当前不可用：${edge.reasons?.join('、') || '来源或端点不可用'}` : '按所选发布修订'
const dateText = (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Singapore', hour12: false })
function localInput(value = new Date().toISOString()) { const date = new Date(value); return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16) }
async function run(work: () => Promise<unknown>, message = '') {
  if (busy.value) return
  error.value = ''; notice.value = ''; busy.value = true
  try { await work(); notice.value = message }
  catch (failure) { error.value = failure instanceof ApiError ? errorNames[failure.code] || '当前请求未完成，请核对目标和来源后重试。' : failure instanceof Error ? failure.message : '操作未完成。' }
  finally { busy.value = false }
}
async function init() {
  await run(async () => {
    await paths.loadCapabilities()
    if (!paths.enabled) return
    resumes.value = await api('/resumes')
    if (paths.scope !== 'public' && !resumes.value.some(r => paths.scope === `resume:${r.id}`)) paths.scope = 'public'
    await paths.loadScope()
  })
}
async function chooseScope(event: Event) {
  const value = (event.target as HTMLSelectElement).value as KnowledgeScope
  editing.value = null; confirmed.value = false; reviewer.value = ''
  await run(() => paths.loadScope(value))
}
function edit(goal: PathGoal | null = null) {
  paths.preview = null; confirmed.value = false; reviewer.value = ''
  const draft = goal?.current_revision.payload, p = draft?.provenance
  editing.value = { ...(goal ? { id: goal.id } : {}), role: draft?.display_role || '', status: draft?.status || 'active',
    priorities: Object.fromEntries((draft?.requirements || []).map(r => [r.requirement_id, r.priority])),
    nature: p?.source_nature || 'self_authored', reference: p?.reference || '', url: p?.source_url || '',
    acquired: localInput(p?.acquired_at), validity: p?.validity || 'unknown', validUntil: p?.valid_until ? localInput(p.valid_until) : '',
    accepted: false }
}
async function previewGoal() {
  await run(async () => {
    const f = editing.value!, graph = paths.graph
    if (!graph?.active_release_id) throw new Error('请先在知识关系中发布岗位要求。')
    const selected = requirements.value.filter(n => f.priorities[n.id])
    if (!selected.length) throw new Error('请选择至少一条已发布要求；候选要求不能进入目标。')
    // This is the exact selected source-snapshot JSON, not a claimed employer
    // document hash or an online recruitment validity check.
    const sourceBytes = new TextEncoder().encode(JSON.stringify(selected.map(n => ({ requirement_id: n.id, sources: n.revision.payload.sources }))))
    const sourceHash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', sourceBytes))).map(n => n.toString(16).padStart(2, '0')).join('')
    const draft: GoalDraft = { schema_version: 2, display_role: f.role.trim(), status: f.status,
      graph_release_id: graph.active_release_id, public_base_release_id: graph.public_base_release_id,
      requirements: selected.map(n => ({ requirement_id: n.id, revision_id: n.revision.id, revision_hash: n.revision.hash,
        review_id: n.review!.id, source_hashes: n.revision.payload.sources.map(s => String(s.snapshot_hash)),
        priority: f.priorities[n.id] as 'must' | 'nice', weight: f.priorities[n.id] === 'must' ? 2 : 1 })),
      provenance: { source_nature: f.nature, reference: f.reference.trim(), source_scope: paths.scope,
        acquired_at: new Date(f.acquired).toISOString(), source_sha256: sourceHash, source_url: f.url.trim() || null,
        validity: f.validity, valid_until: f.validUntil ? new Date(f.validUntil).toISOString() : null,
        accepted_snapshot_for_learning: f.accepted } }
    await paths.previewGoal(draft, f.id)
    confirmed.value = false
  })
}
async function deleteGoal() { confirmed.value = false; reviewer.value = ''; editing.value = null; await run(() => paths.previewDelete()) }
async function confirmGoal() { await run(async () => { await paths.confirm(reviewer.value, confirmed.value); editing.value = null; confirmed.value = false; reviewer.value = '' }, '目标操作已完成，请重新生成路径。') }
async function open(step: PathStep) {
  await run(async () => {
    await paths.validateOpen(step)
    emit('open', { id: step.question!.id, kind: step.question!.kind, scope: step.question!.scope })
  })
}
function sharedEntrance(id: string) {
  const element = document.getElementById('path-step-' + id)
  element?.scrollIntoView?.({ block: 'center' })
  element?.focus({ preventScroll: true })
}
onMounted(init)
onBeforeUnmount(() => paths.discardPages())
</script>

<template>
  <section class="path-page" aria-label="岗位学习路径">
    <div class="path-intro">
      <div><h2>从岗位要求找到补强顺序</h2><p>查看薄弱信号、前置缺口与推荐依据。路径是额外建议，复习计划保持独立。</p></div>
      <button :disabled="locked" @click="emit('knowledge', paths.scope)">管理知识关系</button>
    </div>
    <p v-if="error" role="alert" class="path-alert">{{ error }}</p>
    <p v-if="notice || busy" role="status">{{ busy ? '正在核对来源与版本…' : notice }}</p>
    <div v-if="paths.pending" class="path-panel" role="status">
      <p>上次目标操作的结果尚未确认。重试会使用同一个服务端请求；不会自动换键创建目标。</p>
      <button :disabled="busy" @click="run(() => paths.sendPending())">重试原请求</button>
      <button :disabled="busy" @click="run(() => paths.cancelPending())">取消重试并刷新列表</button>
    </div>
    <p v-if="paths.capabilities && !paths.enabled" class="path-panel">学习路径暂不可用。请检查功能开关、数据库版本和本机签名配置；学习记录与原复习计划仍可使用。</p>
    <template v-else-if="paths.enabled">
      <div class="path-controls path-panel">
        <label for="path-scope">资料范围<select id="path-scope" :value="paths.scope" :disabled="locked" @change="chooseScope"><option value="public">公共知识与自定义要求</option><option v-for="resume in resumes" :key="resume.id" :value="`resume:${resume.id}`">简历：{{ resume.display_name }}</option></select></label>
        <label for="path-goal">学习目标<select id="path-goal" :value="paths.selectedGoalId" :disabled="locked" @change="paths.selectGoal(($event.target as HTMLSelectElement).value)"><option value="">请选择目标</option><option v-for="goal in paths.goals" :key="goal.id" :value="goal.id">{{ goal.current_revision.payload.display_role }} · 第 {{ goal.revision_counter }} 版{{ goal.current_revision.payload.status === 'archived' ? '（已归档）' : '' }}</option></select></label>
        <div class="path-actions"><button :disabled="locked" @click="edit()">新建目标</button><button :disabled="locked || !paths.selected" @click="edit(paths.selected)">编辑或更新版本</button><button :disabled="locked || !paths.selected" @click="deleteGoal">删除目标</button><button class="primary" :disabled="locked || !paths.selected" @click="run(() => paths.compute())">生成 / 刷新路径</button></div>
      </div>
      <p v-if="!paths.goals.length && !editing" class="muted">尚无本范围学习目标。新建目标前，需要在知识关系中逐条审核并发布要求；目录和未审核候选不会自动成为映射。</p>
      <form v-if="editing" class="path-panel path-form" data-testid="path-goal-editor" @submit.prevent="previewGoal">
        <h3>{{ editing.id ? '预览新的目标版本' : '新建岗位学习目标' }}</h3>
        <p>仅选择当前已发布修订。更新图版本和公共基础须由你明确预览、确认；来源网址不表示招聘仍有效。</p>
        <div class="path-fields"><label for="path-role">目标名称<input id="path-role" v-model="editing.role" required maxlength="200" :disabled="locked" /></label>
          <label for="path-goal-status">目标状态<select id="path-goal-status" v-model="editing.status" :disabled="locked"><option value="active">启用</option><option value="archived">归档</option></select></label></div>
        <fieldset :disabled="locked"><legend>已发布岗位要求与优先级</legend>
          <p v-if="!requirements.length">没有可选的已发布要求。请先前往知识关系创建、审核并发布。</p>
          <div v-for="item in requirements" :key="item.id" class="path-requirement">
            <label :for="`path-required-${item.id}`">{{ item.revision.payload.name }}<select :id="`path-required-${item.id}`" v-model="editing.priorities[item.id]"><option value="">不选择</option><option value="must">必需 · 权重 2</option><option value="nice">加分 · 权重 1</option></select></label>
            <details><summary>核对已审核原文与精确修订</summary><p>{{ item.revision.id }} · {{ item.revision.hash }}</p><KnowledgeSources :sources="item.revision.payload.sources" /></details>
          </div>
        </fieldset>
        <div class="path-fields">
          <label for="path-nature">要求来源<select id="path-nature" v-model="editing.nature" :disabled="locked"><option value="self_authored">自定义学习要求</option><option value="user_provided_jd">本人提供的 JD 快照</option><option value="public_snapshot">公开资料快照</option><option value="synthetic">明确的合成设计样本</option></select></label>
          <label for="path-reference">来源定位 / 版本<input id="path-reference" v-model="editing.reference" required maxlength="1000" :disabled="locked" /></label>
          <label for="path-source-url">来源网址（可选）<input id="path-source-url" v-model="editing.url" maxlength="2000" :disabled="locked" /></label>
          <label for="path-acquired">取得时间（设备本地时间）<input id="path-acquired" v-model="editing.acquired" type="datetime-local" required :disabled="locked" /></label>
          <label for="path-validity">来源有效性<select id="path-validity" v-model="editing.validity" :disabled="locked"><option value="unknown">未知，仅按快照制定目标</option><option value="active">已由本人核对有效</option><option value="expired">已过期</option><option value="withdrawn">已撤回</option></select></label>
          <label for="path-expiry">来源截止时间（可选，设备本地时间）<input id="path-expiry" v-model="editing.validUntil" type="datetime-local" :disabled="locked" /></label>
        </div>
        <label class="path-check"><input v-model="editing.accepted" type="checkbox" :disabled="locked" />我选择按这些已审核来源快照制定学习目标；不据此断言当前在招状态。</label>
        <div class="path-actions"><button class="primary" :disabled="locked || !editing.role.trim() || !editing.reference.trim() || !editing.accepted || !requirements.length">预览目标</button><button type="button" :disabled="locked" @click="editing = null; paths.preview = null">取消编辑</button></div>
      </form>
      <form v-if="paths.preview" class="path-panel path-confirm" data-testid="path-goal-preview" @submit.prevent="confirmGoal">
        <h3>{{ paths.preview.action === 'delete' ? '核对删除范围' : '核对目标预览' }}</h3>
        <p v-if="paths.preview.deletion_notice">{{ paths.preview.deletion_notice }}</p>
        <template v-if="paths.preview.draft"><p><strong>{{ paths.preview.draft.display_role }}</strong> · {{ paths.preview.draft.requirements.length }} 条要求</p><p>本次确认不审核或发布任何新知识关系；仅保存所选精确版本及优先级。</p><details><summary>所选版本与来源摘要</summary><pre>{{ JSON.stringify(paths.preview.draft, null, 2) }}</pre></details></template>
        <p>预览有效至 {{ dateText(paths.preview.expires_at) }}（新加坡时间）。</p>
        <label for="path-reviewer">核对人<input id="path-reviewer" v-model="reviewer" required maxlength="200" :disabled="locked" /></label>
        <label class="path-check"><input id="path-confirmed" v-model="confirmed" type="checkbox" :disabled="locked" />我已核对本次操作及范围，明确确认。</label>
        <div class="path-actions"><button class="primary" :disabled="locked || !confirmed || !reviewer.trim()">{{ paths.preview.action === 'delete' ? '确认删除目标' : '确认保存目标' }}</button><button type="button" :disabled="locked" @click="paths.preview = null; confirmed = false">取消预览</button></div>
      </form>
      <section v-if="paths.current" class="path-results" aria-label="补强路径结果" data-testid="path-results">
        <div class="path-panel">
          <h3>{{ paths.selected?.current_revision.payload.display_role }}</h3>
          <p>观察截至 {{ dateText(paths.current.T0) }}（新加坡时间）；已显示 {{ paths.steps.length }} / {{ paths.current.total_count }} 个待学步骤。生成完整不代表学习已完成。</p>
          <p v-if="paths.current.progress_mode === 'diagnostic_only'" class="path-limit">当前固定间隔模式不记录四级评分，本路径仅提供诊断与补强指引；打卡或自报掌握不会自动完成先修。历史合格评分仍可参与规则，超窗后可能回到未知。</p>
          <p v-else class="path-limit">只有符合窗口、内容版本及覆盖规则的真实反馈，才可能满足先修。FSRS 记忆状态用于调度，不是知识掌握概率。</p>
          <p v-if="paths.current.unmapped_requirements.length">部分岗位要求缺少可用映射：{{ paths.current.unmapped_requirements.map(r => nodeName(r.requirement_id)).join('、') }}。请补充来源并审核映射；不能将缺数据视为掌握。</p>
          <p v-if="!paths.current.total_count">当前没有待学步骤。请同时核对要求覆盖和缺口；空结果本身不能证明已掌握。</p>
        </div>
        <ol class="path-steps">
          <li v-for="step in paths.steps" :id="`path-step-${step.id}`" :key="step.id" class="path-panel" tabindex="-1" :data-step-id="step.id">
            <div class="path-step-heading"><h3>{{ step.pending_order_index + 1 }}. {{ step.name }}</h3><span class="path-state" :data-state="step.evidence.state">{{ stateNames[step.evidence.state] }}</span></div>
            <p>{{ actionNames[step.action] }} · {{ step.weight === 2 ? '必需内容或其先修' : '加分内容或其先修' }}</p>
            <p>{{ step.reason_codes.map(code => reasonNames[code] || code).join('；') }}</p>
            <p v-if="step.blocked_by.length"><strong>尚未满足的祖先：</strong>{{ step.blocked_by.map(nodeName).join('、') }}。已满足中间节点也不会消除这些约束。</p>
            <p v-if="step.blocked_by_unavailable.length"><strong>尚未解析的先修来源：</strong>{{ step.blocked_by_unavailable.map(gap => nodeName(gap.from_id)).join('、') }}。请补来源或明确审核撤回。</p>
            <p v-if="step.action === 'study_gap'">缺少可用覆盖题目，请补题并审核映射；不会生成虚构题目或完成证据。</p>
            <template v-if="step.question">
              <p><strong>练习入口：</strong>{{ step.question.title || step.question.id }}<span v-if="step.question.due_day"> · 到期 {{ step.question.due_day }}</span></p>
              <p v-if="step.question.kind === 'resume_question'" class="path-limit">此私有题暂无独立评分；阅读及公共原题反馈不计入本题掌握证据。</p>
              <p>可打开：{{ step.can_open ? '是' : '否' }} · 先修可执行：{{ step.executable_now ? '是' : '否' }} · 可新增四级评分：{{ step.can_produce_new_qualified_rating ? '是' : '否' }}</p>
              <p v-if="step.practice_step_id !== step.id">与「{{ nodeName(step.practice_step_id || '') }}」共用练习入口；不会重复计为先修完成。</p>
              <button v-if="step.practice_step_id === step.id" :disabled="locked || !step.can_open" @click="open(step)">{{ step.question.kind === 'resume_question' ? '阅读私有题目' : step.executable_now ? '打开题目练习' : '独立浏览（不解锁）' }}</button>
              <button v-else :disabled="busy" @click="sharedEntrance(step.practice_step_id || '')">定位共用练习入口</button>
              <details><summary>分层查看标记、评分与调度证据</summary><p>当前标记：{{ step.question.evidence.declaration === 'mastered' ? '自报掌握' : step.question.evidence.declaration === 'weak' ? '薄弱标记' : '无独立标记' }}；来源未知时不推断操作者或时间。</p><p>窗口内合格评分日：{{ step.question.evidence.rating_days }}；规则诊断分：{{ step.question.evidence.score === null ? '未知' : step.question.evidence.score.toFixed(2) }}（不是概率）。</p><p v-if="step.question.evidence.excluded?.length">部分历史评分被排除，可能因为超窗或内容版本无法证明一致；不据此说从未练习。</p><ul><li v-for="rating in step.question.evidence.ratings || []" :key="rating.event_id">{{ rating.local_day }} · {{ ['忘记', '困难', '一般', '简单'][rating.rating - 1] }}</li></ul><p>调度状态：{{ step.question.memory ? '存在记忆状态，仅用于复习安排。' : '没有本题 FSRS 记忆状态；按实际策略显示到期安排。' }}</p><pre v-if="step.question.memory">{{ JSON.stringify(step.question.memory, null, 2) }}</pre></details>
            </template>
          </li>
        </ol>
        <button v-if="paths.nextCursor" :disabled="locked" @click="run(() => paths.compute(paths.nextCursor))">加载下一页</button>
        <PathProjectContext :dag="paths.current.reason_dag" />
        <details class="path-panel"><summary>展开完整原因 DAG 与版本依据</summary><p>包含已满足节点及全部多前置原因；相关关系和项目背景只作附注，不用于解锁。</p><ul><li v-for="ready in paths.current.ready_annotations" :key="ready.id">{{ ready.name }}：本节点规则已满足<span v-if="ready.blocked_by.length">；仍被 {{ ready.blocked_by.map(nodeName).join('、') }} 阻断</span><span v-if="ready.blocked_by_unavailable.length">；仍有失效前置</span>。</li></ul><article v-for="edge in paths.current.reason_dag.relations" :key="edge.id" class="path-cause"><h4>{{ nodeName(edge.from_id) }} → {{ nodeName(edge.to_id) }} · {{ { covers: '覆盖', prerequisite: '先修', related_to: '相关附注' }[edge.type] }}</h4><p>{{ edge.revision.payload.reason }} · {{ relationState(edge) }}</p><p class="path-version">修订 {{ edge.revision.id }} · {{ edge.revision.hash }} · {{ edge.review?.actor_kind === 'test_simulation' ? '工程模拟审核' : '精确修订审核' }}</p><KnowledgeSources :sources="edge.revision.payload.sources" /></article><p class="path-version">输入 {{ paths.current.input_digest }}<br />结果 {{ paths.current.result_digest }}<br />观察 {{ paths.current.anchor_id }}</p></details>
      </section>
    </template>
  </section>
</template>

<style scoped>
.path-page { display: grid; gap: 1rem; }
.path-intro, .path-step-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 1rem; }
.path-intro p { margin-bottom: 0; color: var(--muted); }
.path-panel { background: var(--paper); border: 1px solid var(--line); border-radius: 10px; padding: 1.25rem; min-width: 0; }
.path-controls, .path-form, .path-confirm { display: grid; gap: 1rem; }
.path-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }
label { display: grid; gap: .4rem; }
.path-check { display: flex; align-items: center; gap: .65rem; min-height: 44px; }
.path-check input { flex-shrink: 0; }
.path-actions { display: flex; flex-wrap: wrap; gap: .65rem; }
.path-alert { border-left: 4px solid var(--danger); padding: .8rem 1rem; background: var(--paper); color: var(--danger); }
.path-limit { border-left: 3px solid var(--accent); padding: .65rem 1rem; background: var(--green-soft); }
.path-steps { list-style: none; padding: 0; margin: 1rem 0; display: grid; gap: 1rem; }
.path-state { white-space: nowrap; padding: .2rem .65rem; border: 1px solid var(--line); border-radius: 5px; background: var(--green-soft); }
.path-state[data-state='conflict'], .path-state[data-state='weak'] { color: var(--danger); background: var(--paper); }
.path-requirement, .path-cause { border-bottom: 1px solid var(--line); padding: .8rem 0; }
fieldset { border: 1px solid var(--line); border-radius: 6px; min-width: 0; }
details { margin-top: 1rem; }
summary { cursor: pointer; min-height: 44px; padding: .4rem 0; }
pre, .path-version { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .85rem; }
.path-version { color: var(--muted); }
@media (max-width: 700px) { .path-fields { grid-template-columns: 1fr; } .path-intro { flex-direction: column; } .path-step-heading { flex-wrap: wrap; } .path-panel { padding: 1rem; } }
</style>
