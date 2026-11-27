from sqlalchemy import select

from backend.catalog.models import (
    BankVersion,
    CatalogNode,
    ProjectRelation,
    Question,
    QuestionCatalogNode,
    QuestionResumeTopic,
    QuestionSource,
    ResumeTopic,
    SourceDocument,
)
from backend.catalog.schemas import Filters
from backend.learning.models import AnswerView, AppSetting, LearningProgress
from backend.review.calendar import today
from backend.review.service import snapshot, summary


def columns(row):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


def bootstrap(session):
    questions = list(
        session.scalars(
            select(Question)
            .where(Question.active)
            .order_by(Question.position, Question.id)
        )
    )
    topics = []
    links = list(
        session.scalars(
            select(QuestionResumeTopic).order_by(
                QuestionResumeTopic.position, QuestionResumeTopic.question_id
            )
        )
    )
    projects = list(
        session.scalars(select(ProjectRelation).order_by(ProjectRelation.id))
    )
    for topic in session.scalars(select(ResumeTopic).order_by(ResumeTopic.position)):
        topics.append(
            dict(
                columns(topic),
                ids=[l.question_id for l in links if l.topic_id == topic.id],
                projects=[columns(p) for p in projects if p.topic_id == topic.id],
            )
        )
    node_links = list(
        session.scalars(
            select(QuestionCatalogNode).order_by(
                QuestionCatalogNode.position, QuestionCatalogNode.question_id
            )
        )
    )
    nodes = [
        dict(columns(n), ids=[l.question_id for l in node_links if l.node_id == n.id])
        for n in session.scalars(select(CatalogNode).order_by(CatalogNode.position))
    ]
    progress = {
        p.question_id: dict(viewed=p.viewed, status=p.status)
        for p in session.scalars(select(LearningProgress))
    }
    setting = session.get(AppSetting, "bank")
    version = session.get(BankVersion, setting.value["version"]) if setting else None
    return dict(
        questions=[columns(q) for q in questions],
        topics=topics,
        nodes=nodes,
        progress=progress,
        modules=setting.value["modules"] if setting else [],
        report=version.report if version else {},
        todayViewed=len(
            session.scalars(select(AnswerView).where(AnswerView.day == today())).all()
        ),
        settings={
            s.key: s.value
            for s in session.scalars(select(AppSetting))
            if s.key != "bank"
        },
        review=snapshot(session),
    )


def filtered(session, filters: Filters):
    # One shared query service is used by REST navigation and future tools.
    q = select(Question).where(Question.active)
    if filters.kind:
        q = q.where(Question.kind == filters.kind)
    if filters.project_name:
        q = q.where(Question.details["project_name"].as_string() == filters.project_name)
    if filters.technical_module:
        q = q.where(Question.details["module"].as_string() == filters.technical_module)
    topic_query = select(ResumeTopic.id)
    if filters.scope not in ("全部简历", "全部范围", ""):
        topic_query = topic_query.where(
            ResumeTopic.id.in_(
                select(ProjectRelation.topic_id).where(
                    ProjectRelation.project == filters.scope
                )
            )
        )
    if filters.relation:
        topic_query = topic_query.where(ResumeTopic.relation == filters.relation)
    if filters.category:
        topic_query = topic_query.where(ResumeTopic.category == filters.category)
    if filters.topic:
        topic_query = topic_query.where(ResumeTopic.id == filters.topic)
    if (
        filters.view == "resume"
        or filters.topic
        or filters.category
        or filters.relation
        or filters.scope not in ("全部简历", "全部范围", "")
    ):
        q = q.where(
            Question.id.in_(
                select(QuestionResumeTopic.question_id).where(
                    QuestionResumeTopic.topic_id.in_(topic_query)
                )
            )
        )
    if filters.node:
        q = q.where(
            Question.id.in_(
                select(QuestionCatalogNode.question_id).where(
                    QuestionCatalogNode.node_id == filters.node
                )
            )
        )
    if filters.module != "all":
        q = q.where(Question.module == filters.module)
    if filters.frequency != "all":
        q = q.where(Question.frequency == filters.frequency)
    if filters.weak:
        q = q.where(
            Question.id.in_(
                select(LearningProgress.question_id).where(
                    LearningProgress.status == "weak"
                )
            )
        )
    if filters.search.strip():
        term = filters.search.strip()
        topic_ids = select(ResumeTopic.id).where(
            ResumeTopic.name.icontains(term, autoescape=True)
            | ResumeTopic.category.icontains(term, autoescape=True)
        )
        q = q.where(
            Question.title.icontains(term, autoescape=True)
            | Question.id.in_(
                select(QuestionResumeTopic.question_id).where(
                    QuestionResumeTopic.topic_id.in_(topic_ids)
                )
            )
        )
    if filters.due:
        q = q.where(Question.id.in_([e["id"] for e in snapshot(session)["due"]]))
    if filters.view == "resume":
        # Explicit topic ordinal, then source question ordinal, then stable ID.
        from sqlalchemy import func

        order = (
            select(
                func.min(ResumeTopic.position * 100000 + QuestionResumeTopic.position)
            )
            .select_from(ResumeTopic)
            .join(QuestionResumeTopic, QuestionResumeTopic.topic_id == ResumeTopic.id)
            .where(QuestionResumeTopic.question_id == Question.id)
            .correlate(Question)
            .scalar_subquery()
        )
        q = q.order_by(order, Question.position, Question.id)
    else:
        q = q.order_by(Question.position, Question.id)
    return [
        dict(id=r.id, title=r.title, module=r.module, frequency=r.frequency)
        for r in session.scalars(q)
    ]


def detail(session, identity):
    question = session.get(Question, identity)
    if not question or not question.active:
        raise ValueError("当前题库没有这道题；历史记录仍保留")
    sources = []
    for source, document in session.execute(
        select(QuestionSource, SourceDocument)
        .join(SourceDocument)
        .where(
            QuestionSource.question_id == identity,
            QuestionSource.version_id == question.version_id,
        )
        .order_by(QuestionSource.position)
    ):
        snapshot_version = source.last_located_version
        if source.verification == "snapshot_only" and not snapshot_version:
            snapshot_version = session.scalar(
                select(QuestionSource.version_id)
                .join(BankVersion, BankVersion.id == QuestionSource.version_id)
                .where(
                    QuestionSource.question_id == identity,
                    QuestionSource.content_hash == source.content_hash,
                )
                .order_by(BankVersion.created_at)
                .limit(1)
            )
        sources.append(
            dict(
                columns(source),
                file=document.path,
                source_document_id=document.document_uid,
                question_uid=identity,
                catalog_version=source.version_id,
                snapshot_version=snapshot_version,
            )
        )
    topic_ids = list(
        session.scalars(
            select(QuestionResumeTopic.topic_id).where(
                QuestionResumeTopic.question_id == identity
            )
        )
    )
    topics = [
        dict(
            columns(t),
            projects=[
                columns(p)
                for p in session.scalars(
                    select(ProjectRelation)
                    .where(ProjectRelation.topic_id == t.id)
                    .order_by(ProjectRelation.id)
                )
            ],
        )
        for t in session.scalars(
            select(ResumeTopic)
            .where(ResumeTopic.id.in_(topic_ids))
            .order_by(ResumeTopic.position)
        )
    ]
    progress = session.get(LearningProgress, identity)
    return dict(
        columns(question),
        sources=sources,
        topics=topics,
        progress=dict(viewed=progress.viewed, status=progress.status)
        if progress
        else dict(viewed=False, status=""),
        review=summary(session, identity),
    )
