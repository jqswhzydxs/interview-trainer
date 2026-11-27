"""Browser acceptance uses a fully RESTORED copy of the user's database/images."""

import json
import os
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.ai.schemas import Item
from backend.catalog.models import Question, QuestionSource
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.images.models import ImageReference, ImageResource
from backend.learning.models import AppSetting
from backend.main import create_app
from backend.resume.models import ResumeQuestion

TITLE = "图片验证题：原文图片如何管理？"
TEXT = (
    "# 图文笔记\n\n## "
    + TITLE
    + '\n原文配图如下。\n\n![图一](<../图片 空格/同名.png>)\n\n![图二][示意]\n\n<img src="../图片 空格/同名.png" alt="图三">\n\n[示意]: <../图片 空格/同名.png>\n\n![缺失](../not-found.png)\n\n![远程](https://blocked.example/track.png)\n'
)


class Provider:
    name, model, configured = "offline", "image-acceptance", True

    def test_connection(self):
        return True

    def analyze_chunks(self, chunks, allow_generation=False):
        return self.analyze_document(None, allow_generation)

    def analyze_document(self, document, allow_generation=False):
        return [
            Item(
                local_id="image-question",
                type="knowledge",
                title=TITLE,
                answer="\n".join(TEXT.splitlines()[3:10]),
                module="图片验证",
                directory_paths=[["八股题", "图片验证"]],
                source_start_line=3,
                source_end_line=10,
                source_excerpt="\n".join(TEXT.splitlines()[2:10]),
                confidence=0.99,
            ).model_dump()
        ]


if __name__ == "__main__":
    import uvicorn

    database = Path(sys.argv[1]).resolve()
    if (
        not database.is_relative_to((ROOT / "tests/artifacts").resolve())
        or not database.is_file()
    ):
        raise SystemExit("Use a restored test database under tests/artifacts")
    os.environ["IMAGE_ROOT"] = str(database.parent / "images")
    engine = make_engine("sqlite:///" + database.as_posix())
    app = create_app(engine, ai_provider=Provider())
    with Session(engine) as session:
        source = session.scalar(
            select(QuestionSource)
            .join(Question, Question.id == QuestionSource.question_id)
            .join(
                ImageReference,
                ImageReference.context_id
                == "source:" + QuestionSource.id.cast(__import__("sqlalchemy").String),
            )
            .where(
                QuestionSource.version_id == Question.version_id,
                ImageReference.status == "ready",
            )
            .order_by(QuestionSource.id)
        )
        question = session.get(Question, source.question_id)
        reference = session.scalar(
            select(ImageReference).where(
                ImageReference.context_id == "source:" + str(source.id),
                ImageReference.status == "ready",
            )
        )
        resource = session.get(ImageResource, reference.resource_id)
        image = app.state.images.resource(resource.id)[0]
        resume = session.scalar(
            select(ResumeQuestion)
            .join(
                ImageReference,
                ImageReference.context_id == "resume-question:" + ResumeQuestion.id,
            )
            .where(ImageReference.status == "ready")
        )
        fixture = {
            'question_id':question.id,'title':question.title,
            'resume_id':resume.resume_id if resume else None,
            'resume_title':resume.title if resume else None,
            'zip_title':TITLE,'zip_document':'章节 空格/图片题.md',
        }
    with writing(engine) as session:
        for key, value in {
            "ui:all": {
                "current": fixture["question_id"],
                "mode": "sequential",
                "filters": {"search": fixture["title"]},
            },
            "ui:app": {"page": "all"},
        }.items():
            row = session.get(AppSetting, key)
            if row:
                row.value = value
            else:
                session.add(AppSetting(key=key, value=value))
    with zipfile.ZipFile(database.parent / "fixture.zip", "w") as z:
        z.writestr(fixture["zip_document"], TEXT)
        z.writestr("图片 空格/同名.png", image)
        z.writestr("其他文档.md", "# 另一份文档，请明确选择")
    (database.parent / "fixture.json").write_text(
        json.dumps(fixture, ensure_ascii=False), encoding="utf-8"
    )
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[2]), access_log=False)
