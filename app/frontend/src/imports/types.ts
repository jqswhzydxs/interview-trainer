export interface Code {
  language: string
  content: string
  source: string
}
export interface DraftData {
  generated_reviewed?: boolean
  local_id: string
  type: 'knowledge' | 'project_scenario' | 'algorithm'
  title: string
  scenario: string
  answer: string
  approach: string
  complexity: string
  problem_number: string
  problem_url: string
  solution_url: string
  video_url: string
  notes: string
  project_name: string
  module: string
  codes: Code[]
  directory_paths: string[][]
  source_start_line: number
  source_end_line: number
  source_excerpt: string
  confidence: number
  warnings: string[]
  field_sources: Record<string, string>
  issues?: string[]
}
export interface DraftItem {
  id: string
  data: DraftData
  status: string
  resolution: { action?: string; question_uid?: string }
  generated_confirmed: boolean
  warnings_confirmed: boolean
  candidates: { question_uid: string; title: string; score: number; exact_url: boolean }[]
  draft_duplicates: string[]
  blockers: string[]
}
export interface ImportRun {
  id: string
  document_id: string
  filename: string
  status: string
  revision: number
  content: string
  allow_generation: boolean
  progress: number
  sha256: string
  base_version: string
  target_version?: string
  error?: string
  items: DraftItem[]
  summary: {
    message?: string
    plan_error?: string
    total?: number
    accepted?: number
    excluded?: number
    blocking?: number
    can_publish?: boolean
    plan_checked?: boolean
    batch?: {
      requested: number
      accepted: number
      excluded: number
      blocked: Record<string, number>
    }
  }
  preview?: {
    new_questions: number
    modified_questions: number
    questions: number
    question_changes: { question_uid: string; title: string; action: string }[]
    directories_added: { name: string }[]
    directories_removed: { name: string }[]
    directories_renamed: { id: string; before: string; after: string }[]
  }
}
export const typeLabels = {
  knowledge: '八股题',
  project_scenario: '项目场景题',
  algorithm: '算法题',
}
export const originLabels: Record<string, string> = {
  source: '原文',
  ai_generated: 'AI 生成，待审核',
  user_edited: '用户修改',
  missing: '原文未提供',
}
export const statusLabels: Record<string, string> = {
  parsing: '解析中',
  parsed: '等待解析',
  reviewing: '审核中',
  ready: '可发布',
  publishing: '发布中',
  published: '已发布',
  failed: '失败，可重试',
  cancelled: '已取消',
}
