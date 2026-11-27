from typing import Literal
from pydantic import BaseModel, Field


class Filters(BaseModel):
    view: Literal["all", "resume", "review"] = "all"
    search: str = Field(default="", max_length=1000)
    module: str = "all"
    frequency: Literal["all", "high", "mid", "low", "unrated"] = "all"
    weak: bool = False
    node: str = ""
    topic: str = ""
    category: str = ""
    scope: str = "全部简历"
    relation: str = ""
    due: bool = False
    kind: str = ""
    project_name: str = ""
    technical_module: str = ""
