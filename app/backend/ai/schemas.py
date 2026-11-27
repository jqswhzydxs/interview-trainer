"""Versioned, bounded contracts. Model output never contains database identities."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PROMPT_VERSION = "document-import-v1"
Origin = Literal["source", "ai_generated", "user_edited", "missing"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Code(StrictModel):
    language: str = Field(default="text", max_length=50)
    content: str = Field(default="", max_length=100000)
    source: Origin = "source"


class Item(StrictModel):
    local_id: str = Field(min_length=1, max_length=120)
    type: Literal["knowledge", "project_scenario", "algorithm"]
    title: str = Field(min_length=1, max_length=3000)
    scenario: str = Field(default="", max_length=30000)
    answer: str = Field(default="", max_length=100000)
    approach: str = Field(default="", max_length=100000)
    complexity: str = Field(default="", max_length=10000)
    problem_number: str = Field(default="", max_length=100)
    problem_url: str = Field(default="", max_length=4000)
    solution_url: str = Field(default="", max_length=4000)
    video_url: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=30000)
    codes: list[Code] = Field(default_factory=list, max_length=30)
    directory_paths: list[list[str]] = Field(default_factory=list, max_length=30)
    project_name: str = Field(default="", max_length=300)
    module: str = Field(default="", max_length=300)
    source_start_line: int
    source_end_line: int
    source_excerpt: str = Field(default="", max_length=200000)
    confidence: float = Field(default=0.0, ge=0, le=1)
    needs_review: bool = True
    warnings: list[str] = Field(default_factory=list, max_length=100)
    field_sources: dict[str, Origin] = Field(default_factory=dict)


class Result(StrictModel):
    prompt_version: Literal["document-import-v1"]
    document_type: Literal["mixed", "knowledge", "project_scenario", "algorithm"] = (
        "mixed"
    )
    items: list[Item] = Field(max_length=2000)


class CreateImport(StrictModel):
    registered_key: str | None = None
    document_id: str | None = None
    filename: str | None = None
    content: str | None = Field(default=None, max_length=2000000)
    content_base64: str | None = Field(default=None, max_length=2800000)
    allow_generation: bool = False


class ItemResolution(StrictModel):
    """Identity decision submitted together with an item edit."""

    action: Literal["same", "new", "ignore", "keep_old"]
    question_uid: str | None = None


class EditItem(StrictModel):
    revision: int
    fields: dict = Field(default_factory=dict)
    status: Literal["pending", "accepted", "excluded"] | None = None
    confirm_generated: bool = False
    acknowledge_warnings: bool = False
    # Accepting a draft usually also means deciding its duplicate identity.
    # Sending both in one request turns a three-step flow into one click.
    resolution: ItemResolution | None = None


class Resolution(StrictModel):
    item_id: str
    action: Literal["same", "new", "ignore", "keep_old"]
    question_uid: str | None = None
    revision: int


class Batch(StrictModel):
    item_ids: list[str] = Field(max_length=2000)
    min_confidence: float = Field(default=0.9, ge=0, le=1)
    # "accepted" keeps the confidence/blocker rules; "excluded" excludes the
    # selected drafts outright, which is what the review queue's batch bar uses.
    status: Literal["accepted", "excluded"] = "accepted"


class Publish(StrictModel):
    revision: int
    confirmed: bool
