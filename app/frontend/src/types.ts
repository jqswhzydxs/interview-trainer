export type View = 'all' | 'resume' | 'review'
export type Page = View | 'history' | 'data' | 'knowledge' | 'path'
export interface Progress {
  viewed: boolean
  status: '' | 'weak' | 'mastered'
}
export interface Project {
  project: string
  evidence: string
  file: string
  line: number
}
export interface Topic {
  id: string
  name: string
  category: string
  relation: string
  evidence: string
  status: string
  gap: string
  prerequisites: string[]
  position: number
  ids: string[]
  projects: Project[]
}
export interface Question {
  id: string
  title: string
  module: string
  frequency: string
  position?: number
  question_uid?: string
  state?: string
  kind?: 'knowledge' | 'project_scenario' | 'algorithm'
  details?: Partial<import('./imports/types').DraftData>
}
export interface Source {
  id: number
  file: string
  start_line: number
  end_line: number
  section_path: string
  markdown: string
  raw_markdown: string
  missing: string
  verification: string
  content_hash: string
  version_id: string
  last_located_version?: string | null
  snapshot_version?: string | null
  parser_version?: string
}
export interface ReviewSummary {
  count: number
  nextDate: string | null
  lastDate: string | null
  firstDate: string | null
  stage: number
  due: boolean
  overdueDays: number
  checkedToday: boolean
  forgottenToday: boolean
  kinds: Record<string, string>
}
export interface ReviewEntry extends ReviewSummary {
  id: string
  title: string
  orphan: boolean
}
export interface ReviewSnapshot {
  today: string
  due: ReviewEntry[]
  planned: ReviewEntry[]
  history: Record<string, { id: string; title: string; orphan: boolean; kind: string }[]>
}
export interface QuestionDetail extends Question {
  sources: Source[]
  topics: Topic[]
  primary_source: number
  progress: Progress
  review: ReviewSummary
}
export interface CatalogNode {
  id: string
  parent_id: string | null
  name: string
  module: string
  position: number
  ids: string[]
}
export interface TreeNode {
  id: string
  name: string
  ids: string[]
  children: TreeNode[]
  kind: 'node' | 'topic' | 'category'
  status?: string
}
export interface CatalogQuestion {
  id: string
  title: string
  progress?: { viewed: boolean; status: string }
}
export interface Filters {
  kind?: string
  project_name?: string
  technical_module?: string
  view: View
  search: string
  module: string
  frequency: string
  weak: boolean
  node: string
  topic: string
  category: string
  scope: string
  relation: string
  due: boolean
}
export interface Preference {
  filters: Filters
  mode: 'sequential' | 'random'
  current: string | null
}
export interface Bootstrap {
  questions: Question[]
  topics: Topic[]
  nodes: CatalogNode[]
  progress: Record<string, Progress>
  modules: [string, string, string][]
  report: Record<string, any>
  todayViewed: number
  settings: Record<string, any>
  review: ReviewSnapshot
}
export interface ImportPreview {
  target_digest?: string
  imageRestore?: { resources: number; contextsRestored: number; contextsSkipped: number }
  digest: string
  matched: string[]
  unmatched: string[]
  newLearning: number
  newCheckins: number
  duplicates: number
  anomalies: Record<string, any>[]
  dailyViews: number
  message?: string
  repeated?: boolean
}
