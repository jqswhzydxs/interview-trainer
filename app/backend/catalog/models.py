from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base


class BankVersion(Base):
    __tablename__ = "bank_versions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[str]
    report: Mapped[dict] = mapped_column(JSON)


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    module: Mapped[str]
    frequency: Mapped[str]
    position: Mapped[int]
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    primary_source: Mapped[int]
    version_id: Mapped[str] = mapped_column(ForeignKey("bank_versions.id"))
    question_uid: Mapped[str | None] = mapped_column(String, unique=True, index=True)
    legacy_question_id: Mapped[str | None]
    canonical_text: Mapped[str] = mapped_column(Text, default="")
    content_fingerprint: Mapped[str] = mapped_column(default="")
    state: Mapped[str] = mapped_column(default="active")
    kind: Mapped[str] = mapped_column(default="knowledge")
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class SourceDocument(Base):
    __tablename__ = "source_documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    path: Mapped[str]
    content_hash: Mapped[str]
    version_id: Mapped[str] = mapped_column(ForeignKey("bank_versions.id"))
    document_uid: Mapped[str | None] = mapped_column(String)


class QuestionSource(Base):
    __tablename__ = "question_sources"
    __table_args__ = (UniqueConstraint("question_id", "document_id", "start_line"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    document_id: Mapped[str] = mapped_column(ForeignKey("source_documents.id"))
    start_line: Mapped[int]
    end_line: Mapped[int]
    section_path: Mapped[str] = mapped_column(Text)
    markdown: Mapped[str] = mapped_column(Text)
    raw_markdown: Mapped[str] = mapped_column(Text)
    missing: Mapped[str] = mapped_column(Text)
    kind: Mapped[str]
    content_hash: Mapped[str]
    verification: Mapped[str]
    position: Mapped[int]
    version_id: Mapped[str] = mapped_column(ForeignKey("bank_versions.id"))
    brief: Mapped[str] = mapped_column(Text, default="")
    parser_version: Mapped[str] = mapped_column(default="legacy-v1")
    context_fingerprint: Mapped[str] = mapped_column(default="")
    chunk_content_hash: Mapped[str] = mapped_column(default="")
    last_located_version: Mapped[str | None]
    last_indexed_version: Mapped[str | None]
    rag_index_status: Mapped[str] = mapped_column(default="pending")
    link_only: Mapped[bool] = mapped_column(Boolean, default=False)
    answer_missing: Mapped[bool] = mapped_column(Boolean, default=False)
    unlocated: Mapped[bool] = mapped_column(Boolean, default=False)


class CatalogNode(Base):
    __tablename__ = "catalog_nodes"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("catalog_nodes.id"))
    name: Mapped[str]
    module: Mapped[str]
    position: Mapped[int]


class QuestionCatalogNode(Base):
    __tablename__ = "question_catalog_nodes"
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id"), primary_key=True
    )
    node_id: Mapped[str] = mapped_column(
        ForeignKey("catalog_nodes.id"), primary_key=True
    )
    position: Mapped[int]


class ResumeTopic(Base):
    __tablename__ = "resume_topics"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    category: Mapped[str]
    relation: Mapped[str]
    evidence: Mapped[str] = mapped_column(Text)
    status: Mapped[str]
    gap: Mapped[str] = mapped_column(Text)
    prerequisites: Mapped[list] = mapped_column(JSON)
    position: Mapped[int]


class QuestionResumeTopic(Base):
    __tablename__ = "question_resume_topics"
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id"), primary_key=True
    )
    topic_id: Mapped[str] = mapped_column(
        ForeignKey("resume_topics.id"), primary_key=True
    )
    position: Mapped[int]


class ProjectRelation(Base):
    __tablename__ = "project_relations"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("resume_topics.id"))
    project: Mapped[str]
    evidence: Mapped[str] = mapped_column(Text)
    file: Mapped[str]
    line: Mapped[int]
