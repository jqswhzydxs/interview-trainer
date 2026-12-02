"""Knowledge metadata is isolated from the frozen migrations' legacy models."""
from sqlalchemy import JSON, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from backend.resume.models import ResumeDocument


class KnowledgeBase(DeclarativeBase):
    pass


# Resolve the owner FK only; migrations use explicit DDL, never this create_all.
ResumeDocument.__table__.to_metadata(KnowledgeBase.metadata)


class Scope(KnowledgeBase):
    __tablename__ = 'knowledge_scopes'
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    owner_resume_id: Mapped[str | None] = mapped_column(ForeignKey('resume_documents.id', ondelete='CASCADE'))
    active_release_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_releases.id', deferrable=True, initially='DEFERRED'))
    head_revision: Mapped[int] = mapped_column(Integer, default=0)


class Entity(KnowledgeBase):
    __tablename__ = 'knowledge_entities'
    __table_args__ = (UniqueConstraint('scope', 'kind', 'external_id'),)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    kind: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)


class EntityRevision(KnowledgeBase):
    __tablename__ = 'knowledge_entity_revisions'
    __table_args__ = (UniqueConstraint('entity_id', 'ordinal'),)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    entity_id: Mapped[str] = mapped_column(ForeignKey('knowledge_entities.id', ondelete='CASCADE'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_entity_revisions.id', ondelete='CASCADE'))
    ordinal: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)


class Relation(KnowledgeBase):
    __tablename__ = 'knowledge_relations'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    type: Mapped[str] = mapped_column(Text)
    from_id: Mapped[str] = mapped_column(ForeignKey('knowledge_entities.id', ondelete='CASCADE'))
    to_id: Mapped[str] = mapped_column(ForeignKey('knowledge_entities.id', ondelete='CASCADE'))


class RelationRevision(KnowledgeBase):
    __tablename__ = 'knowledge_relation_revisions'
    __table_args__ = (UniqueConstraint('relation_id', 'ordinal'),)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    relation_id: Mapped[str] = mapped_column(ForeignKey('knowledge_relations.id', ondelete='CASCADE'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_relation_revisions.id', ondelete='CASCADE'))
    ordinal: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)


class Review(KnowledgeBase):
    __tablename__ = 'knowledge_reviews'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    entity_revision_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_entity_revisions.id', ondelete='CASCADE'))
    relation_revision_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_relation_revisions.id', ondelete='CASCADE'))
    decision: Mapped[str] = mapped_column(Text)
    reviewer_label: Mapped[str] = mapped_column(Text)
    actor_kind: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    expected_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    hash: Mapped[str] = mapped_column(Text)


class Release(KnowledgeBase):
    __tablename__ = 'knowledge_releases'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_releases.id', ondelete='CASCADE'))
    public_base_release_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_releases.id'))
    rule_version: Mapped[str] = mapped_column(Text)
    normalization_version: Mapped[str] = mapped_column(Text)
    hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)


class Member(KnowledgeBase):
    __tablename__ = 'knowledge_release_members'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'))
    release_id: Mapped[str] = mapped_column(ForeignKey('knowledge_releases.id', ondelete='CASCADE'))
    entity_revision_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_entity_revisions.id', ondelete='CASCADE'))
    relation_revision_id: Mapped[str | None] = mapped_column(ForeignKey('knowledge_relation_revisions.id', ondelete='CASCADE'))
    review_id: Mapped[str] = mapped_column(ForeignKey('knowledge_reviews.id', ondelete='CASCADE'))


class Receipt(KnowledgeBase):
    __tablename__ = 'knowledge_operation_receipts'
    scope: Mapped[str] = mapped_column(ForeignKey('knowledge_scopes.key', ondelete='CASCADE'), primary_key=True)
    request_key: Mapped[str] = mapped_column(Text, primary_key=True)
    action: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSON)
