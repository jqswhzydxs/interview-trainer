"""Verify an association against its persisted owner, including JSON restores."""

from sqlalchemy.orm import Session

from backend.ai.models import ImportRun
from backend.catalog.models import Question, QuestionSource, SourceDocument
from backend.resume.models import ResumeDocument, ResumeQuestion, ResumeQuestionImport

KINDS = {"source", "document", "import", "resume-import", "resume", "resume-question"}


def source_content(session: Session, row):
    question = session.get(Question, row.question_id)
    details = (
        question.details if question and question.version_id == row.version_id else {}
    )
    if question and question.details and question.version_id != row.version_id:
        from backend.sync.models import QuestionVersion

        version = session.get(QuestionVersion, (row.question_id, row.version_id))
        details = version.payload.get("details", {}) if version else {}
    extra = "\n\n".join(
        str(details.get(k, ""))
        for k in ("answer", "approach", "notes", "complexity", "scenario")
    )
    return row.markdown + "\n\n" + row.raw_markdown + "\n\n" + extra


def resume_question_content(row):
    return (
        row.answer
        + "\n\n"
        + row.source_answer_snapshot
        + "\n\n"
        + row.source_metadata_snapshot.get("excerpt", "")
    )


def matches_owner(session, context):
    from backend.images.service import sha

    kind, _, identity = context.id.partition(":")
    if kind not in KINDS:
        return False
    models = {
        "source": QuestionSource,
        "document": SourceDocument,
        "import": ImportRun,
        "resume-import": ResumeQuestionImport,
        "resume": ResumeDocument,
        "resume-question": ResumeQuestion,
    }
    if kind == "source" and not identity.isdigit():
        return False
    row = session.get(models[kind], int(identity) if kind == "source" else identity)
    if row is None:
        return False
    if kind == "source":
        return (
            context.document_id == row.document_id
            and context.question_id == row.question_id
            and context.content_hash == sha(source_content(session, row))
        )
    if kind == "document":
        return context.document_id == row.id and context.origin_path in ("", row.path)
    if kind == "resume-question":
        return (
            context.resume_id == row.resume_id
            and context.question_id == row.id
            and context.content_hash == sha(resume_question_content(row))
        )
    return context.content_hash == sha(row.content)
