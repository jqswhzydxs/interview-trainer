from sqlalchemy import String, JSON, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from backend.db import Base


class ImportRun(Base):
    __tablename__ = "import_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str]
    content_hash: Mapped[str]
    created_at: Mapped[str]
    report: Mapped[dict] = mapped_column(JSON)


class ImportAnomaly(Base):
    __tablename__ = "import_anomalies"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("import_runs.id"))
    details: Mapped[dict] = mapped_column(JSON)
