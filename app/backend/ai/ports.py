from dataclasses import dataclass
from typing import Protocol, Sequence


@dataclass(frozen=True)
class Message:
    role: str
    content: str


@dataclass(frozen=True)
class SourceRef:
    question_id: str
    document: str
    section_path: str
    start_line: int
    end_line: int
    content_hash: str
    bank_version: str


class TextGenerationPort(Protocol):
    async def generate(
        self, messages: Sequence[Message], *, prompt_version: str
    ) -> str: ...


class EmbeddingPort(Protocol):
    async def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...
