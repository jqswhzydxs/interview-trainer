// Explicit test-only source DTOs; never imported by product code.
import type { EntityKind, KnowledgeEntity, KnowledgeRelation } from './types'
export function projectFixture(scope = 'public', state = 'current', merged = false) {
  const node = (id: string, kind: EntityKind): KnowledgeEntity => ({ id, kind, scope, external_id: null,
    revision: { id: `${id}@1`, ordinal: 1, hash: 'a'.repeat(64), payload: { name: `合成${id}`, domain: 'synthetic',
      aliases: [], active: true, merge_to: null, sources: [{ kind: 'manual', reference: 'project-source-v1', text: '合成项目原文：处理事务与重试。' }] } },
    review: { id: `review-${id}`, decision: 'accept', reviewer_label: '工程模拟', actor_kind: 'test_simulation' }, usable: true })
  const nodes = [node('项目P', 'project'), node('知识K', 'knowledge')]
  if (merged) { const alias = node('旧知识', 'knowledge'); alias.revision.payload.merge_to = '知识K'; nodes.push(alias) }
  const edge: KnowledgeRelation = { id: 'P-K', scope, type: 'covers', from_id: '项目P', to_id: merged ? '旧知识' : '知识K',
    canonical_to: '知识K', usable: state !== 'unavailable', reasons: state === 'unavailable' ? ['SOURCE_STALE'] : [],
    revision: { id: 'P-K@1', ordinal: 1, hash: 'b'.repeat(64), payload: { action: state === 'withdrawn' ? 'withdraw' : 'assert',
      reason: '项目通过事务处理重试（合成关系说明）', endpoint_revisions: { from: '项目P@1', to: merged ? '旧知识@1' : '知识K@1' },
      sources: [{ kind: 'manual', reference: 'edge-source-v1', text: '合成关系来源原句' }] } },
    review: { id: 'review-P-K', decision: 'accept', reviewer_label: '工程模拟', actor_kind: 'test_simulation' } }
  return { nodes, relations: [edge] }
}
