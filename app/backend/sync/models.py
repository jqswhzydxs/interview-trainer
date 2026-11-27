from sqlalchemy import JSON, ForeignKey, Index, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base


class NoteDocument(Base):
    __tablename__ = "note_documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    config_key: Mapped[str]
    path: Mapped[str]
    aliases: Mapped[list] = mapped_column(JSON)
    role: Mapped[str]
    module: Mapped[str]
    size: Mapped[int]
    mtime_ns: Mapped[str]
    sha256: Mapped[str]
    content_version: Mapped[int]
    last_parsed_at: Mapped[str | None]
    state: Mapped[str]
    content_snapshot: Mapped[str] = mapped_column(Text)


class QuestionAlias(Base):
    __tablename__ = "question_aliases"
    __table_args__ = (
        UniqueConstraint("question_uid", "canonical_text", "legacy_question_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    question_uid: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    text: Mapped[str] = mapped_column(Text)
    canonical_text: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str]
    legacy_question_id: Mapped[str]
    first_version: Mapped[str]


class QuestionVersion(Base):
    __tablename__ = "question_versions"
    question_uid: Mapped[str] = mapped_column(
        ForeignKey("questions.id"), primary_key=True
    )
    catalog_version: Mapped[str] = mapped_column(
        ForeignKey("bank_versions.id"), primary_key=True
    )
    payload: Mapped[dict] = mapped_column(JSON)


class CatalogSnapshot(Base):
    __tablename__ = "catalog_snapshots"
    version_id: Mapped[str] = mapped_column(
        ForeignKey("bank_versions.id"), primary_key=True
    )
    payload: Mapped[dict] = mapped_column(JSON)
    manifest: Mapped[list] = mapped_column(JSON)
    parser_version: Mapped[str]


class SyncRun(Base):
    __tablename__ = "sync_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    operation: Mapped[str]
    status: Mapped[str]
    phase: Mapped[str]
    progress: Mapped[int]
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str]
    completed_at: Mapped[str | None]
    base_version: Mapped[str]
    target_version: Mapped[str | None]
    config_hash: Mapped[str]
    files: Mapped[list] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)
    staged: Mapped[dict] = mapped_column(JSON)
    backup_path: Mapped[str | None]
    error: Mapped[str | None] = mapped_column(Text)
    decision_revision: Mapped[int] = mapped_column(default=0)
    preview_revision: Mapped[int] = mapped_column(default=0)


class SyncPreview(Base):
    """Computed plan output, kept apart from the immutable scan staging.

    The payload is stored zlib-compressed: the same catalog JSON would otherwise
    be written three times (staged payload, report and change records).
    """

    __tablename__ = "sync_previews"
    run_id: Mapped[str] = mapped_column(
        ForeignKey("sync_runs.id"), primary_key=True
    )
    revision: Mapped[int]
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    report: Mapped[dict] = mapped_column(JSON)
    computed_at: Mapped[str]


class SyncChange(Base):
    __tablename__ = "sync_changes"
    __table_args__ = (Index("ix_sync_changes_run_key", "run_id", "key", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("sync_runs.id"), index=True)
    key: Mapped[str]
    kind: Mapped[str]
    risk: Mapped[str]
    question_uid: Mapped[str | None]
    title: Mapped[str] = mapped_column(Text)
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    diff: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON)


class SyncAnomaly(Base):
    __tablename__ = "sync_anomalies"
    __table_args__ = (UniqueConstraint("run_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("sync_runs.id"), index=True)
    key: Mapped[str]
    kind: Mapped[str]
    blocking: Mapped[bool]
    resolved: Mapped[bool]
    details: Mapped[dict] = mapped_column(JSON)


class SyncResolution(Base):
    __tablename__ = "sync_resolutions"
    run_id: Mapped[str] = mapped_column(ForeignKey("sync_runs.id"), primary_key=True)
    anomaly_key: Mapped[str] = mapped_column(String, primary_key=True)
    decision: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str]


class SyncMutex(Base):
    __tablename__ = "sync_mutex"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str | None]
    owner_pid: Mapped[int | None]
    operation: Mapped[str]


class CatalogEvent(Base):
    __tablename__ = "catalog_events"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str]
    catalog_version: Mapped[str] = mapped_column(ForeignKey("bank_versions.id"))
    created_at: Mapped[str]
    status: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)


class RagChunk(Base):
    __tablename__ = "rag_chunks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    source_document_id: Mapped[str]
    question_uid: Mapped[str]
    source_content_hash: Mapped[str]
    chunk_content_hash: Mapped[str]
    catalog_version: Mapped[str]
    last_indexed_version: Mapped[str | None]
    rag_index_status: Mapped[str]
