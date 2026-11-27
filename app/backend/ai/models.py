from sqlalchemy import JSON, ForeignKey, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base


class ImportDocument(Base):
    __tablename__ = "ai_import_documents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    registered_key: Mapped[str | None]
    created_at: Mapped[str]


class ImportRun(Base):
    __tablename__ = "ai_import_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("ai_import_documents.id"), index=True
    )
    status: Mapped[str]
    revision: Mapped[int] = mapped_column(default=0)
    base_version: Mapped[str]
    target_version: Mapped[str | None]
    sha256: Mapped[str]
    filename: Mapped[str]
    registered_key: Mapped[str | None]
    content: Mapped[str] = mapped_column(Text)
    original_bytes: Mapped[bytes] = mapped_column(LargeBinary)
    allow_generation: Mapped[bool]
    provider: Mapped[str]
    model: Mapped[str]
    prompt_version: Mapped[str]
    created_at: Mapped[str]
    parsed_at: Mapped[str | None]
    error: Mapped[str | None]
    progress: Mapped[int] = mapped_column(default=0)
    owner_pid: Mapped[int | None]
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class ImportItem(Base):
    __tablename__ = "ai_import_items"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("ai_import_runs.id"), index=True)
    position: Mapped[int]
    data: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(default="pending")
    resolution: Mapped[dict] = mapped_column(JSON, default=dict)
    generated_confirmed: Mapped[bool] = mapped_column(default=False)
    warnings_confirmed: Mapped[bool] = mapped_column(default=False)


class ImportDecision(Base):
    __tablename__ = "ai_import_decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("ai_import_runs.id"), index=True)
    item_id: Mapped[str]
    created_at: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)
