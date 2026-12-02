"""Strict business DTOs for version-pinned goals and read-only path requests."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .mastery import instant


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class RequirementRef(Strict):
    requirement_id: str = Field(min_length=1, max_length=200)
    revision_id: str = Field(min_length=1, max_length=200)
    revision_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    review_id: str = Field(min_length=1, max_length=200)
    source_hashes: list[str] = Field(min_length=1, max_length=20)
    priority: Literal['must', 'nice']
    weight: Literal[1, 2]

    @field_validator('weight', mode='before')
    @classmethod
    def integer_weight(cls, value):
        if type(value) is not int:
            raise ValueError('Weight must be an integer')
        return value

    @model_validator(mode='after')
    def consistent(self):
        if self.weight != (2 if self.priority == 'must' else 1):
            raise ValueError('Requirement priority and weight disagree')
        if len(set(self.source_hashes)) != len(self.source_hashes) or any(
                len(h) != 64 or any(c not in '0123456789abcdef' for c in h) for h in self.source_hashes):
            raise ValueError('Invalid source hashes')
        return self


class GoalProvenance(Strict):
    source_nature: Literal['user_provided_jd', 'public_snapshot', 'self_authored', 'synthetic']
    reference: str = Field(min_length=1, max_length=1000)
    source_scope: str = Field(min_length=1, max_length=200)
    acquired_at: str
    source_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    source_url: str | None = Field(default=None, max_length=2000)
    validity: Literal['active', 'expired', 'withdrawn', 'unknown']
    valid_until: str | None = None
    accepted_snapshot_for_learning: bool

    @field_validator('acquired_at', 'valid_until')
    @classmethod
    def timestamp(cls, value):
        if value is not None:
            instant(value)
        return value


class GoalDraft(Strict):
    schema_version: Literal[2] = 2
    display_role: str = Field(min_length=1, max_length=200)
    status: Literal['active', 'archived'] = 'active'
    graph_release_id: str = Field(min_length=1, max_length=200)
    public_base_release_id: str | None = Field(default=None, max_length=200)
    requirements: list[RequirementRef] = Field(min_length=1, max_length=100)
    provenance: GoalProvenance

    @field_validator('schema_version', mode='before')
    @classmethod
    def integer_schema(cls, value):
        if type(value) is not int:
            raise ValueError('Schema version must be an integer')
        return value

    @model_validator(mode='after')
    def unique_requirements(self):
        identities = [row.requirement_id for row in self.requirements]
        if len(set(identities)) != len(identities):
            raise ValueError('Duplicate requirement identity')
        if not self.display_role.strip():
            raise ValueError('Empty role')
        return self


class ComputeRequest(Strict):
    scope: str = Field(default='public', min_length=1, max_length=200)
    goal_id: str = Field(min_length=1, max_length=200)
    goal_revision_id: str = Field(min_length=1, max_length=200)
    rule_version: Literal['learning-path-v2-proposed'] = 'learning-path-v2-proposed'
    page_size: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=16384)


class GoalPreviewRequest(Strict):
    scope: str = Field(default='public', min_length=1, max_length=200)
    draft: GoalDraft
    expected_revision_id: str | None = Field(default=None, max_length=200)


class GoalConfirmRequest(Strict):
    scope: str = Field(default='public', min_length=1, max_length=200)
    request_key: str = Field(min_length=36, max_length=36)
    preview: str = Field(min_length=1, max_length=131072)
    confirmed: Literal[True]
    reviewer_label: str = Field(min_length=1, max_length=200)

    @field_validator('confirmed', mode='before')
    @classmethod
    def explicit_true(cls, value):
        if type(value) is not bool or value is not True:
            raise ValueError('Explicit confirmation required')
        return value


class GoalDeletePreviewRequest(Strict):
    scope: str = Field(default='public', min_length=1, max_length=200)
    expected_revision_id: str = Field(min_length=1, max_length=200)


class OpenPathQuestionRequest(ComputeRequest):
    cursor: None = None
    knowledge_id: str = Field(min_length=1, max_length=200)
    question_id: str = Field(min_length=1, max_length=200)
    question_kind: Literal['question', 'resume_question']
    question_scope: str = Field(min_length=1, max_length=200)
