export interface KnowledgeCapabilities {
  enabled: boolean
  schema_ready: boolean
  test_mode: boolean
  normalization_version: string
  rule_version: string
}
export type KnowledgeScope = 'public' | `resume:${string}`
export type EntityKind = 'knowledge' | 'question' | 'resume_question' | 'project' | 'requirement'
export type RelationType = 'covers' | 'prerequisite' | 'related_to'
export type ReviewDecision = 'accept' | 'reject' | 'request_changes'
export type KnowledgeSource = { kind: string; [key: string]: unknown }
export interface KnowledgeReview {
  id: string
  decision: ReviewDecision
  reviewer_label: string
  actor_kind: string
}
export interface EntityPayload {
  name: string
  domain: string
  aliases: string[]
  active: boolean
  merge_to: string | null
  sources: KnowledgeSource[]
  prepared_by_kind?: string
}
export interface RelationPayload {
  action: 'assert' | 'withdraw'
  sources: KnowledgeSource[]
  reason: string
  endpoint_revisions: { from: string; to: string }
  prepared_by_kind?: string
}
export interface KnowledgeEntity {
  id: string
  scope: string
  kind: EntityKind
  external_id: string | null
  revision: { id: string; ordinal: number; hash: string; payload: EntityPayload }
  review: KnowledgeReview | null
  usable?: boolean
  reasons?: string[]
  canonical_id?: string
  release_ids?: string[]
}
export interface KnowledgeRelation {
  id: string
  scope: string
  type: RelationType
  from_id: string
  to_id: string
  revision: { id: string; ordinal: number; hash: string; payload: RelationPayload }
  review: KnowledgeReview | null
  usable?: boolean
  reasons?: string[]
  canonical_from?: string
  canonical_to?: string
  bound_endpoints?: { from: KnowledgeEntity; to: KnowledgeEntity }
  public_base_release_id?: string | null
}
export interface KnowledgeCandidates {
  scope: string
  head_revision: number
  active_release_id: string | null
  entities: KnowledgeEntity[]
  relations: KnowledgeRelation[]
  public_entities: KnowledgeEntity[]
}
export interface KnowledgeGraph {
  scope: string
  head_revision: number
  active_release_id: string | null
  public_base_release_id: string | null
  entities: KnowledgeEntity[]
  relations: KnowledgeRelation[]
  unavailable: KnowledgeRelation[]
  historical: boolean
}
export interface KnowledgeRelease {
  id: string
  scope: string
  parent_id: string | null
  public_base_release_id: string | null
  hash: string
  created_at: string
}
export interface ReleaseList {
  items: KnowledgeRelease[]
  active_release_id: string | null
  head_revision: number
}
export interface KnowledgePreview {
  scope: string
  mode: 'publish' | 'rollback'
  head_revision: number
  active_release_id: string | null
  public_base_release_id: string | null
  entity_revision_ids: string[]
  relation_revision_ids: string[]
  rollback_release_id: string | null
  input_hash: string
  preview_digest: string
  changes: { entries?: KnowledgeChange[]; [key: string]: unknown }
  impacts: unknown
  graph: unknown
}
export interface KnowledgeChange {
  kind: 'entity' | 'relation'
  id: string
  action: string
  operation: 'publish' | 'rollback'
  old_revision_id: string | null
  new_revision_id: string | null
  before: KnowledgeEntity | KnowledgeRelation | null
  after: KnowledgeEntity | KnowledgeRelation | null
}
export interface SourceOption { id: string; title: string; kind: 'question' | 'resume_question' }
