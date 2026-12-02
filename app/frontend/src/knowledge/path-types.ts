import type { KnowledgeEntity, KnowledgeRelation, KnowledgeScope } from './types'

export interface PathCapabilities {
  enabled: boolean; schema_ready: boolean; signing_configured: boolean; capability: string
  evidence_rule: string; path_rule: string; pagination_rule: string; persistent_path_cache: false
}
export interface RequirementRef {
  requirement_id: string; revision_id: string; revision_hash: string; review_id: string
  source_hashes: string[]; priority: 'must' | 'nice'; weight: 1 | 2
}
export interface GoalDraft {
  schema_version: 2; display_role: string; status: 'active' | 'archived'
  graph_release_id: string; public_base_release_id: string | null; requirements: RequirementRef[]
  provenance: { source_nature: 'user_provided_jd' | 'public_snapshot' | 'self_authored' | 'synthetic'
    reference: string; source_scope: KnowledgeScope; acquired_at: string; source_sha256: string
    source_url: string | null; validity: 'active' | 'expired' | 'withdrawn' | 'unknown'
    valid_until: string | null; accepted_snapshot_for_learning: boolean }
}
export interface PathGoal {
  id: string; scope: KnowledgeScope; owner_resume_id: string | null; revision_counter: number
  current_revision: { id: string; ordinal: number; hash: string; payload: GoalDraft
    parent_id: string | null; confirmed: boolean; actor_kind: string; reviewer_label: string; created_at: string }
}
export interface GoalPreview {
  scope: KnowledgeScope; action: 'create' | 'revise' | 'delete'; goal_id: string; request_key: string
  preview: string; draft: GoalDraft | null; expected_revision_id: string | null; expires_at: string
  context_digest: string; deletion_notice: string | null
}
export type EvidenceState = 'unknown' | 'weak' | 'developing' | 'conflict' | 'ready_by_rule' | 'ready_by_question_rule'
export interface QuestionEvidence {
  state: EvidenceState; reason_codes: string[]; score: number | null; numerator?: number | null
  denominator?: number | null; rating_days: number; declaration?: string | null; declaration_origin?: string
  ratings?: { event_id: string; rating: number; local_day: string; bank_version_id: string }[]
  excluded?: { event_id: string; reason: string }[]
}
export interface PathQuestion {
  id: string; entity_id: string; kind: 'question' | 'resume_question'; scope: KnowledgeScope
  title?: string; due_day?: string | null; evidence: QuestionEvidence
  memory?: Record<string, unknown> | null; schedule?: { due_day: string | null; converted: boolean } | null
}
export interface PathStep {
  id: string; name: string; full_order_index: number; pending_order_index: number
  evidence: { state: EvidenceState; reason_codes: string[]; diagnostic_score?: number | null
    coverage?: { sufficient: number; total: number } }
  revision: { id: string; hash: string }; original_ids: string[]; reason_codes: string[]
  blocked_by: string[]; blocked_by_unavailable: { id: string; revision_id: string; from_id: string; to_id: string; reason_codes: string[] }[]
  direct_prerequisites: string[]; requirements: RequirementRef[]; weight: number
  can_open: boolean; executable_now: boolean; can_produce_new_qualified_rating: boolean
  question?: PathQuestion | null; practice_step_id?: string
  action: 'diagnose' | 'practice' | 'blocked' | 'study_gap' | 'read_only_gap'
}
export interface PathResult {
  anchor_id: string; path_run_id: string; input_digest: string; validity_fingerprint: string; result_digest: string
  T0: string; D0: string; S0: number; checked_at: string; expires_at: string; timezone: string
  offset: number; total_count: number; next_cursor: string | null; path_ids: string[]; full_path_ids: string[]
  full_order: string[]; steps: PathStep[]; ready_annotations: PathStep[]
  status: 'complete' | 'partial' | 'blocked'; progress_mode: 'rating_supported' | 'diagnostic_only'
  unmapped_requirements: { requirement_id: string; reason_codes: string[] }[]
  reason_dag: { nodes: KnowledgeEntity[]; relations: KnowledgeRelation[] }
  versions: unknown; actual_config: { id: string; config_hash: string }
}
