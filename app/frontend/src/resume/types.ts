export interface ResumeSummary {
  id: string
  display_name: string
  filename: string
  source_kind?: 'resume' | 'questions'
  status:
    | 'uploaded'
    | 'analyzing'
    | 'retrieving'
    | 'assembling'
    | 'completed'
    | 'failed'
    | 'needs_ai_config'
  error: string | null
  progress: number
  analysis_version: number
  prompt_version: string
  provider: string
  model: string
  sha256: string
  created_at: string
  updated_at: string
  warnings: string[]
}
export interface ResumeDirectory {
  id: string
  parent_id: string | null
  resume_id: string
  name: string
  position: number
  origin: 'generated' | 'user'
}
export interface ResumeQuestion {
  id: string
  resume_id: string
  directory_id: string | null
  source_question_id: string | null
  origin: 'knowledge_base' | 'user' | 'uploaded'
  title: string
  answer: string
  source_title_snapshot: string
  source_answer_snapshot: string
  source_metadata_snapshot: {
    file?: string
    section_path?: string
    start_line?: number
    end_line?: number
    verification?: string
    bank_version?: string
    question_uid?: string
    unlocated?: boolean
    answer_missing?: boolean
    excerpt?: string
    import_id?: string
  }
  match_reason: string
  resume_evidence: {
    topic?: string
    evidence?: string
    start_line?: number
    end_line?: number
    relation?: 'direct' | 'extended'
  }
  match_method: string
  confidence: number
  user_modified: boolean
  user_organized: boolean
  position: number
  learning_state: { viewed: boolean; status: string }
}
export interface ResumeDetail extends ResumeSummary {
  content: string
  topics: { id: string; topic_name: string; relation: string; evidence: string }[]
  directories: ResumeDirectory[]
  questions: ResumeQuestion[]
}
export interface DirectoryOption extends ResumeDirectory {
  depth: number
  path: string
}
export interface QuestionImportSummary {
  id: string
  resume_id: string | null
  filename: string
  status: 'parsing' | 'ready' | 'failed' | 'needs_ai_config' | 'imported'
  progress: number
  error: string | null
}
export interface QuestionImport extends QuestionImportSummary {
  content: string
  items: {
    id: string
    title: string
    answer: string
    directory_path: string[]
    source_start_line: number
    source_end_line: number
    source_excerpt: string
    warnings: string[]
  }[]
}
export function directoryOptions(directories: ResumeDirectory[]): DirectoryOption[] {
  const result: DirectoryOption[] = []
  const stack = directories
    .filter((d) => !d.parent_id)
    .sort((a, b) => b.position - a.position || b.id.localeCompare(a.id))
    .map((d) => ({ d, depth: 0, prefix: '' }))
  const seen = new Set<string>()
  while (stack.length) {
    const { d, depth, prefix } = stack.pop()!
    if (seen.has(d.id)) continue
    seen.add(d.id)
    const path = prefix ? `${prefix} / ${d.name}` : d.name
    result.push({ ...d, depth, path })
    directories
      .filter((child) => child.parent_id === d.id)
      .sort((a, b) => b.position - a.position || b.id.localeCompare(a.id))
      .forEach((child) => stack.push({ d: child, depth: depth + 1, prefix: path }))
  }
  return result
}
