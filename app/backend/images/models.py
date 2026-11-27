from sqlalchemy import JSON, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.db import Base


class ImageResource(Base):
    __tablename__ = "image_resources"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    owner_key: Mapped[str] = mapped_column(default="local")
    storage_key: Mapped[str]
    sha256: Mapped[str] = mapped_column(unique=True)
    mime: Mapped[str]
    size: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    created_at: Mapped[str]
    # Transactional outbox: a crash before disk persistence leaves recoverable bytes.
    pending_bytes: Mapped[bytes | None] = mapped_column(LargeBinary)


class ImageContext(Base):
    __tablename__ = "image_contexts"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    owner_key: Mapped[str] = mapped_column(default="local", index=True)
    owner_type: Mapped[str]
    owner_id: Mapped[str]
    document_id: Mapped[str | None] = mapped_column(index=True)
    question_id: Mapped[str | None] = mapped_column(index=True)
    resume_id: Mapped[str | None] = mapped_column(index=True)
    origin_path: Mapped[str] = mapped_column(Text)
    definitions: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str]
    created_at: Mapped[str]


class ImageReference(Base):
    __tablename__ = "image_references"
    __table_args__ = (UniqueConstraint("context_id", "reference"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    context_id: Mapped[str] = mapped_column(
        ForeignKey("image_contexts.id", ondelete="CASCADE"), index=True
    )
    reference: Mapped[str] = mapped_column(Text)
    resource_id: Mapped[str | None] = mapped_column(
        ForeignKey("image_resources.id"), index=True
    )
    status: Mapped[str]
    reason: Mapped[str] = mapped_column(Text)


class ImagePackage(Base):
    __tablename__ = "image_packages"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    owner_key: Mapped[str] = mapped_column(default="local")
    filename: Mapped[str]
    sha256: Mapped[str]
    original_bytes: Mapped[bytes] = mapped_column(LargeBinary)
    markdowns: Mapped[list] = mapped_column(JSON)
    imports: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str]
