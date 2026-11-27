from sqlalchemy import (
    JSON,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base


class ResumeDocument(Base):
    __tablename__ = "resume_documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    display_name: Mapped[str]
    filename: Mapped[str]
    source_kind: Mapped[str] = mapped_column(default="resume", server_default="resume")
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str]
    status: Mapped[str]
    error: Mapped[str | None] = mapped_column(Text)
    progress: Mapped[int]
    created_at: Mapped[str]
    updated_at: Mapped[str]
    analysis_version: Mapped[int] = mapped_column(default=0)
    prompt_version: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    run_token: Mapped[str] = mapped_column(default="")
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    excluded_source_ids: Mapped[list] = mapped_column(JSON, default=list)


class ResumeTopic(Base):
    # The legacy catalog.resume_topics remains untouched.
    __tablename__ = "resume_analysis_topics"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str] = mapped_column(
        ForeignKey("resume_documents.id", ondelete="CASCADE"), index=True
    )
    topic_name: Mapped[str]
    topic_type: Mapped[str]
    project_name: Mapped[str]
    relation: Mapped[str]
    evidence: Mapped[str] = mapped_column(Text)
    start_line: Mapped[int]
    end_line: Mapped[int]
    search_terms: Mapped[list] = mapped_column(JSON)
    confidence: Mapped[float]
    position: Mapped[int]


class ResumeDirectory(Base):
    __tablename__ = "resume_directories"
    __table_args__ = (
        UniqueConstraint("id", "resume_id"),
        UniqueConstraint("resume_id", "generation_key"),
        ForeignKeyConstraint(
            ["parent_id", "resume_id"],
            ["resume_directories.id", "resume_directories.resume_id"],
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str] = mapped_column(
        ForeignKey("resume_documents.id", ondelete="CASCADE"), index=True
    )
    parent_id: Mapped[str | None]
    name: Mapped[str]
    position: Mapped[int]
    origin: Mapped[str]
    generation_key: Mapped[str | None]
    created_at: Mapped[str]
    updated_at: Mapped[str]


class ResumeQuestion(Base):
    __tablename__ = "resume_questions"
    __table_args__ = (
        UniqueConstraint("resume_id", "source_question_id"),
        ForeignKeyConstraint(
            ["directory_id", "resume_id"],
            ["resume_directories.id", "resume_directories.resume_id"],
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str] = mapped_column(
        ForeignKey("resume_documents.id", ondelete="CASCADE"), index=True
    )
    directory_id: Mapped[str | None]
    # Deliberately no FK to questions: immutable snapshots survive bank changes.
    source_question_id: Mapped[str | None]
    origin: Mapped[str]
    source_title_snapshot: Mapped[str] = mapped_column(Text)
    source_answer_snapshot: Mapped[str] = mapped_column(Text)
    source_metadata_snapshot: Mapped[dict] = mapped_column(JSON)
    title: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    match_reason: Mapped[str] = mapped_column(Text)
    resume_evidence: Mapped[dict] = mapped_column(JSON)
    confidence: Mapped[float]
    match_method: Mapped[str]
    position: Mapped[int]
    user_modified: Mapped[bool] = mapped_column(default=False)
    user_organized: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class ResumeQuestionImport(Base):
    __tablename__ = "resume_question_imports"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    resume_id: Mapped[str | None] = mapped_column(
        ForeignKey("resume_documents.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str]
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str]
    status: Mapped[str]
    progress: Mapped[int]
    error: Mapped[str | None] = mapped_column(Text)
    items: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str]
    updated_at: Mapped[str]
