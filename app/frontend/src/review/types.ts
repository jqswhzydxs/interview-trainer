export type Rating = 1 | 2 | 3 | 4
export interface ReviewPolicy { profile_id: string; profile_hash: string; policy_revision: number }
export interface RatingEvent { event_id: string; rating: Rating; local_day: string }
export interface QuestionReviewState {
  question_uid: string
  local_day: string
  timezone: string
  policy: ReviewPolicy
  question_facts_hash: string
  active_rating: RatingEvent | null
  last_rating: RatingEvent | null
  counts: { success_days: number; effective_rating_days: number }
  schedule: { due_day: string | null; converted: boolean; reason_codes: string[]; overdue_days: number }
  undo_effects: { checkin: string[]; forget: string[] }
}
export interface RestoreContext {
  restore_id: string; archive_sha256: string; status: 'pending' | 'confirmed' | 'invalid'; source_policy: ReviewPolicy
}
export interface ReviewCapabilities {
  typed_rating: boolean; queue_schema: number; business_backup_versions: number[]
  profiles: Record<'fixed' | 'fsrs', { id: string; config: unknown; config_hash: string }>
  policy: ReviewPolicy; restore: RestoreContext | null
}
export interface QueueItem extends QuestionReviewState {
  id: string; title: string; orphan: boolean; openable: boolean; catalog_version: string | null
  profile_id: string; profile_hash: string; schedule_source: string
  due_day: string; reason_codes: string[]; overdue_days: number
}
export interface ReviewQueue {
  schema_version: number; generated_at: string; local_day: string; policy: ReviewPolicy
  catalog_hash: string; facts_hash: string; total: number; actionable_total: number
  items: QueueItem[]; orphan_history: QueueItem[]; queue_hash: string
}
export interface PolicyPreview {
  preview_token: string; preview_digest: string; loss_digest: string; losses: string[]
  changes: { question_uid: string; before: string | null; after: string | null; converted: boolean }[]
  unconverted: number; due_distribution: Record<string, number>
  generated_at: string; expires_at: string; local_day: string
  source_policy: ReviewPolicy; target_policy: ReviewPolicy
}
export interface RatingHistoryEntry extends RatingEvent {
  question_uid: string; title: string; orphan: boolean; occurred_at: string | null
  profile_id: string; effective: boolean; retracted_by: string | null
}
export const ratingLabels: Record<Rating, string> = { 1: '忘记', 2: '困难', 3: '一般', 4: '简单' }
const reasons: Record<string, string> = {
  LEGACY_TRANSITION: '沿用旧计划，等待首次明确评分', OVERDUE: '已逾期',
  DUE_TODAY: '今日到期', AFTER_AGAIN: '忘记后重新巩固',
}
export const reasonLabel = (reason: string) => reasons[reason] || reason
