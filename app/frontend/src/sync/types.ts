export interface SyncSummary {
  scannedFiles: number
  changedFiles: number
  newQuestions: number
  modifiedQuestions: number
  answersAdded: number
  answersChanged: number
  answersRemoved: number
  sourcesMoved: number
  unlocated: number
  ambiguities: number
  resumeChanges: number
  safeUpdates: number
  confirmations: number
  warnings: number
  canPublish: boolean
  before: Record<string, number>
  after: Record<string, number>
}
export interface SyncRun {
  id: string
  operation: string
  status: string
  phase: string
  progress: number
  message: string
  created_at: string
  completed_at: string | null
  base_version: string
  target_version: string | null
  files: Array<{
    id: string
    path: string
    previous_path?: string
    change: string
    exists: boolean
  }>
  summary: Partial<SyncSummary>
  error: string | null
  backup_path: string | null
  decision_revision?: number
  preview_revision?: number
}
export interface SyncResolutionAck extends SyncRun {
  queued: boolean
  accepted: number
  retry?: boolean
}
export interface SyncChange {
  id: number
  key: string
  kind: string
  risk: string
  question_uid: string | null
  title: string
  before: Record<string, any>
  after: Record<string, any>
  diff: string
  details: Record<string, any>
}
export interface SyncAnomaly {
  id: number
  key: string
  kind: string
  blocking: boolean
  resolved: boolean
  details: Record<string, any>
}
/** One compact list row: the list response never carries full `details`. */
export interface AnomalyItem extends Omit<SyncAnomaly, 'details'> {
  reason_code?: string
  title?: string
  question_uid?: string | null
  candidates?: Array<Record<string, any>>
  action?: string | null
  details?: Record<string, any>
}
export interface AnomalyDetail extends AnomalyItem {
  details: Record<string, any>
  decision: SyncDecision | null
}
export interface AnomalyGroup {
  reason_code: string
  total: number
  blocking: number
  resolved: number
}
export interface SyncDecision {
  anomaly_key: string
  action: string
  question_uid?: string
  candidate_ids?: string[]
}
/** Server-side selector: `all_matching` keeps only the exceptions in the browser. */
export interface AnomalySelection {
  mode: 'explicit' | 'all_matching'
  reason_code?: string | null
  status?: string
  excluded_keys?: string[]
  keys?: string[]
}
export interface SyncAnomalyPage {
  items: AnomalyItem[]
  total: number
  unresolved: number
  resolved: number
  warnings: number
  filtered?: number
  by_kind: Record<string, number>
  /** Legacy offset/limit shape, still accepted by older callers. */
  offset?: number
  limit?: number
  status?: string
  page: number
  page_size: number
  total_pages: number
  reason_code?: string | null
  overall_total?: number
}
export interface AnomalyStats {
  total: number
  unresolved: number
  resolved: number
  warnings: number
  filtered: number
  by_kind: Record<string, number>
}
export interface SyncImpact {
  count: number
  ignored: number
  sources: number
  questions_without_source: number
  questions_with_other_sources: number
  samples: Array<{
    anomaly_key: string
    title?: string
    file?: string
    question_uid?: string
  }>
  only_preview: boolean
}
export interface CatalogVersion {
  version: string
  status: string
  run_id: string | null
  last_sync_at: string | null
  busy: boolean
  rag_index_status: string
  decision_revision?: number
  preview_revision?: number
}
export interface SyncHistory {
  runs: SyncRun[]
  versions: Array<{
    id: string
    created_at: string
    report: Record<string, any>
    rollback_available: boolean
  }>
  current_version: string
  total: number
  offset: number
  limit: number
}
export const statusLabels: Record<string, string> = {
  latest: '已是最新',
  changed: '检测到笔记变更',
  scanning: '正在扫描',
  parsing: '正在解析',
  ready: '等待确认',
  blocked: '有异常需要处理',
  failed: '同步失败',
  no_changes: '已是最新',
  published: '已是最新',
  publishing: '正在发布',
  rolling_back: '正在回滚',
  resolving: '正在保存决定',
}
export const kindLabels: Record<string, string> = {
  ai_import: 'AI 审核题目',
  question_added: '新增题目',
  title_changed: '题目文字修改',
  question_retired: '原题已删除（保留历史）',
  question_restored: '恢复题目',
  answer_added: '新增答案',
  answer_changed: '答案修改',
  answer_removed: '答案被删除',
  line_moved: '行号移动',
  section_moved: '章节移动',
  file_moved: '来源文件移动',
  source_added: '新增来源',
  source_missing: '当前原文无法定位',
  source_restored: '来源恢复',
  title_matching: '题目身份待确认',
  identity_conflict: '题目身份冲突',
  multiple_locations: '多个候选位置',
  resume_changed: '简历知识点关联变化',
  project_changed: '项目关联变化',
  resume_definition_changed: '简历知识点定义变化',
  coverage_changed: '知识点覆盖变化',
  frequency_changed: '频率变化',
  link_only: '只有链接题名',
  answer_missing: '缺少独立答案',
  file_split: '原文件可能被拆分',
  file_merged: '原文件可能被合并',
  resume_conflict: '简历关联冲突',
  parser_error: '同步错误',
  statistics_invalid: '统计异常',
}
export const dateLabel = (value?: string | null) =>
  value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '尚未同步'

/** Actions the backend accepts for each anomaly kind. Kept in one place so the
 * batch toolbar, the per-card panel and the tests agree on what is valid. */
export const allowedActions: Record<string, string[]> = {
  title_matching: ['same', 'new', 'deleted', 'defer'],
  identity_conflict: ['same', 'new', 'defer'],
  multiple_locations: ['same', 'new', 'deleted', 'defer'],
  source_missing: ['keep_snapshot', 'deleted', 'defer'],
  answer_removed: ['accept', 'defer'],
  file_split: ['accept', 'defer'],
  file_merged: ['accept', 'defer'],
  resume_conflict: ['same', 'defer'],
}
export const actionLabels: Record<string, string> = {
  same: '同一道题',
  new: '新题',
  deleted: '原题已删除',
  defer: '暂不处理',
  accept: '确认此变化',
  keep_snapshot: '保留旧快照',
}
export const allows = (kind: string, action: string) =>
  (allowedActions[kind] || []).includes(action)

/** Actions that need an explicit old question identity; batch selection can
 * only stage them when the anomaly has exactly one plausible candidate. */
export const needsQuestionUid = (action: string) =>
  ['same', 'new', 'deleted'].includes(action)

/** Group headings are keyed by reason_code from the backend, never by the
 * Chinese label, so wording changes cannot split or merge groups. */
export const reasonLabels: Record<string, string> = {
  source_missing: '当前原文无法定位',
  answer_removed: '原题答案被删除',
  title_matching: '新题与旧题可能重复',
  identity_conflict: '题目标识冲突',
  multiple_locations: '检测到多个可能匹配项',
  resume_conflict: '复习进度需要确认',
  file_split: '来源文档已被拆分',
  file_merged: '来源文档已被合并',
  statistics_invalid: '题库统计异常',
  unlocated: '无法定位的旧题',
  parser_error: '同步任务出错',
}
export const reasonDescriptions: Record<string, string> = {
  source_missing:
    '在最新 Markdown 文档中未找到这些原题的当前原文，请选择保留旧快照、标记原题已删除或暂不处理。',
  answer_removed: '这些原题的独立答案在 Markdown 中被删除，确认后可发布，或暂不处理。',
  title_matching: '新解析出的题目与已有题目可能重复，需要为每项指定旧题身份或标记为新题。',
  identity_conflict: '题目永久 UID 与来源身份出现冲突，需要指定保留哪一个身份。',
  multiple_locations: '同一道题在多个位置被找到，需要选择要保留的候选位置。',
  resume_conflict: '复习进度关联的旧题需要确认身份后才能继续。',
  file_split: '原来源文档疑似被拆成多个文件，确认后按新文件重建来源。',
  file_merged: '多个来源文档疑似被合并，确认后合并来源记录。',
  statistics_invalid: '题库统计信息不一致，请先检查扫描结果。',
}
export const reasonLabel = (code: string) =>
  reasonLabels[code] || kindLabels[code] || code
/** Allowed batch actions come from the same table as the per-item panel. */
export const reasonActions = (code: string) => allowedActions[code] || []

