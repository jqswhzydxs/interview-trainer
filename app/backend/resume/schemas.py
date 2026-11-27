from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_BYTES = 2 * 1024 * 1024
PROMPT_VERSION = "resume-analysis-v1"
RERANK_PROMPT_VERSION = "resume-rerank-v2"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*", mode="after")
    @classmethod
    def nonblank(cls, value, info):
        if (
            info.field_name in {"name", "title", "display_name", "evidence", "reason"}
            and isinstance(value, str)
            and not value.strip()
        ):
            raise ValueError("内容不能为空")
        return value


class Upload(StrictModel):
    filename: str = Field(min_length=1, max_length=255)
    content: str | None = Field(default=None, max_length=MAX_BYTES)
    content_base64: str | None = Field(default=None, max_length=2796204)

    @model_validator(mode="after")
    def one_content(self):
        if (self.content is None) == (self.content_base64 is None):
            raise ValueError("必须提供一份 Markdown 内容")
        return self


class Rename(StrictModel):
    display_name: str = Field(min_length=1, max_length=255)


class Project(StrictModel):
    name: str = Field(min_length=1, max_length=300)
    evidence: str = Field(min_length=1, max_length=5000)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class Topic(StrictModel):
    name: str = Field(min_length=1, max_length=300)
    type: Literal["technology", "knowledge"]
    project_name: str = Field(max_length=300)
    relation: Literal["direct", "extended"]
    evidence: str = Field(min_length=1, max_length=5000)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    search_terms: list[str] = Field(min_length=1, max_length=12)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)

    @field_validator("search_terms")
    @classmethod
    def terms(cls, value):
        if any(not term.strip() or len(term) > 200 for term in value):
            raise ValueError("检索词无效")
        return value


class Analysis(StrictModel):
    prompt_version: Literal["resume-analysis-v1"]
    projects: list[Project] = Field(max_length=100)
    topics: list[Topic] = Field(max_length=200)


class Selection(StrictModel):
    question_id: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


class Rerank(StrictModel):
    prompt_version: Literal["resume-rerank-v2"]
    selections: list[Selection] = Field(max_length=5)


class DirectoryCreate(StrictModel):
    parent_id: str | None = None
    name: str = Field(min_length=1, max_length=300)


class DirectoryEdit(StrictModel):
    resume_id: str
    name: str | None = Field(default=None, min_length=1, max_length=300)
    parent_id: str | None = None

    @model_validator(mode="after")
    def valid_name(self):
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("目录名称不能为空")
        return self


class QuestionCreate(StrictModel):
    directory_id: str | None = None
    title: str = Field(min_length=1, max_length=3000)
    answer: str = Field(default="", max_length=MAX_BYTES)


class QuestionEdit(StrictModel):
    resume_id: str
    directory_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=3000)
    answer: str | None = Field(default=None, max_length=MAX_BYTES)

    @model_validator(mode="after")
    def required_values(self):
        if any(
            key in self.model_fields_set and getattr(self, key) is None
            for key in ("title", "answer")
        ):
            raise ValueError("题目和答案不能为 null")
        return self


class Reorder(StrictModel):
    parent_id: str | None = None
    ids: list[str] = Field(max_length=5000)


class Owner(StrictModel):
    resume_id: str


QUESTION_IMPORT_VERSION = "resume-question-import-v1"


class QuestionUpload(Upload):
    resume_id: str | None = None


class ExtractedQuestion(StrictModel):
    title: str = Field(min_length=1, max_length=3000)
    answer: str = Field(default="", max_length=MAX_BYTES)
    source_start_line: int = Field(ge=1)
    source_end_line: int = Field(ge=1)
    directory_path: list[str] = Field(default_factory=list, max_length=6)

    @field_validator("directory_path")
    @classmethod
    def valid_path(cls, value):
        if any(not name.strip() or len(name) > 300 for name in value):
            raise ValueError("题目目录名称无效")
        return value


class QuestionExtraction(StrictModel):
    prompt_version: Literal["resume-question-import-v1"]
    items: list[ExtractedQuestion] = Field(max_length=500)


class ImportSelection(QuestionCreate):
    id: str


class ImportConfirm(StrictModel):
    items: list[ImportSelection] = Field(min_length=1, max_length=2000)
