"""Immutable source snapshots and live eligibility; no network/model calls."""
from hashlib import sha256
from sqlalchemy import select
from backend.catalog.models import Question, QuestionSource, SourceDocument
from backend.resume.models import ResumeDocument, ResumeQuestion
from backend.sync.models import QuestionVersion
from .rules import NORMALIZATION_VERSION, digest, require


def normalized(value):
    return value.replace('\r\n', '\n').replace('\r', '\n')


def private_content(question):
    return dict(normalization_version=NORMALIZATION_VERSION,
                title=normalized(question.title), answer=normalized(question.answer))


def _catalog(session, identity, source_id=None):
    question = session.get(Question, identity)
    require(question is not None and question.active and question.state != 'retired', 'QUESTION_RETIRED')
    sources = list(session.scalars(select(QuestionSource).where(
        QuestionSource.question_id == identity, QuestionSource.version_id == question.version_id
    ).order_by(QuestionSource.position, QuestionSource.id)))
    legal = [s for s in sources if s.verification == 'current_source' and not s.unlocated]
    source = next((s for s in sources if s.id == source_id), None) if source_id is not None else next(iter(legal or sources), None)
    require(source is not None, 'SOURCE_MISSING')
    document = session.get(SourceDocument, source.document_id)
    require(document is not None and document.version_id == question.version_id, 'SOURCE_MISSING')
    fingerprint = digest(dict(title=question.title, markdown=source.markdown,
                             raw=source.raw_markdown, content_hash=source.content_hash,
                             document_uid=document.document_uid or document.id))
    return question, source, document, fingerprint


def _known_snapshot(session, source):
    # Historical private content may have been edited/deleted. Only an already
    # recorded exact snapshot can be reused; a new self-hash grants no authority.
    from .models import EntityRevision, RelationRevision
    for model in (EntityRevision, RelationRevision):
        for revision in session.scalars(select(model).where(model.scope == source['scope'])):
            if source in revision.payload.get('sources', []):
                return True
    return False


def _catalog_authentic(session, source):
    row = session.get(QuestionSource, source['source_id'])
    doc = session.get(SourceDocument, source['document_id'])
    question = session.get(Question, source['question_uid'])
    if row is None or doc is None or question is None:
        return False
    expected = dict(question_uid=row.question_id, document_id=row.document_id,
                    question_version=row.version_id, document_uid=doc.document_uid or doc.id,
                    path=doc.path, start_line=row.start_line, end_line=row.end_line,
                    document_hash=doc.content_hash, content_hash=row.content_hash,
                    text=row.raw_markdown, markdown=row.markdown, verification=row.verification)
    if doc.version_id != row.version_id or any(source[k] != v for k, v in expected.items()):
        return False
    version = session.get(QuestionVersion, (question.id, row.version_id))
    title = version.payload['q'] if version else question.title
    return source['title'] == title or _known_snapshot(session, source)


def capture(session, scope, source):
    require(type(source) is dict, 'INVALID_SOURCE')
    if 'snapshot_hash' in source:
        validate_source(source, scope)
        if source['kind'] == 'catalog_question':
            require(_catalog_authentic(session, source), 'SOURCE_AUTHORITY_MISMATCH')
        elif source['kind'] == 'resume_question_current':
            raw = {k: source[k] for k in ('kind', 'resume_id', 'resume_question_id', 'field', 'start_line', 'end_line')}
            if not _known_snapshot(session, source):
                require(capture(session, scope, raw) == source, 'SOURCE_AUTHORITY_MISMATCH')
        return dict(source)
    kind = source.get('kind')
    result = dict(kind=kind, scope=scope, normalization_version=NORMALIZATION_VERSION)
    if kind == 'manual':
        require(set(source) == {'kind', 'reference', 'text'} and all(isinstance(source.get(k), str) and source[k].strip() for k in ('reference', 'text')), 'SOURCE_REQUIRED')
        result.update(reference=source['reference'], text=source['text'])
    elif kind == 'catalog_question':
        require(set(source) <= {'kind', 'question_uid', 'source_id'}, 'INVALID_SOURCE')
        q, s, d, fingerprint = _catalog(session, source.get('question_uid'), source.get('source_id'))
        result.update(question_uid=q.id, source_id=s.id, document_id=d.id,
                      document_uid=d.document_uid or d.id, path=d.path,
                      start_line=s.start_line, end_line=s.end_line, text=s.raw_markdown,
                      title=q.title, markdown=s.markdown,
                      document_hash=d.content_hash, content_hash=s.content_hash,
                      question_version=q.version_id, verification=s.verification,
                      current_fingerprint=fingerprint)
    elif kind == 'resume_question_current':
        require(set(source) <= {'kind', 'resume_id', 'resume_question_id', 'field', 'start_line', 'end_line'}, 'INVALID_SOURCE')
        owner, identity = source.get('resume_id'), source.get('resume_question_id')
        require(scope == 'resume:' + str(owner), 'SCOPE_MISMATCH', 404)
        doc, q = session.get(ResumeDocument, owner), session.get(ResumeQuestion, identity)
        require(doc is not None and q is not None and q.resume_id == owner, 'SCOPE_MISMATCH', 404)
        content = private_content(q)
        field = source.get('field', 'answer')
        require(field in ('title', 'answer'), 'INVALID_EXCERPT')
        lines = content[field].split('\n')
        start, end = source.get('start_line', 1), source.get('end_line', len(lines))
        require(type(start) is int and type(end) is int and 1 <= start <= end <= len(lines), 'INVALID_EXCERPT')
        text = '\n'.join(lines[start-1:end])
        result.update(resume_id=owner, resume_question_id=identity, content_sha256=digest(content),
                      content=content, field=field, start_line=start, end_line=end, text=text,
                      excerpt_sha256=sha256(text.encode('utf-8')).hexdigest(),
                      resume_sha256=doc.sha256, analysis_version=doc.analysis_version,
                      source_question_id=q.source_question_id)
    else:
        require(False, 'UNKNOWN_SOURCE_KIND')
    result['snapshot_hash'] = digest(result)
    validate_source(result, scope)
    return result


def validate_source(source, scope):
    require(type(source) is dict and source.get('scope') in (scope, 'public')
            and (scope != 'public' or source.get('scope') == 'public'), 'SCOPE_MISMATCH')
    require(source.get('normalization_version') == NORMALIZATION_VERSION, 'UNKNOWN_NORMALIZATION')
    require(source.get('snapshot_hash') == digest({k: v for k, v in source.items() if k != 'snapshot_hash'}), 'SOURCE_HASH_MISMATCH')
    kind = source.get('kind')
    require(kind in ('manual', 'catalog_question', 'resume_question_current'), 'UNKNOWN_SOURCE_KIND')
    common = {'kind', 'scope', 'normalization_version', 'snapshot_hash'}
    fields = {
        'manual': {'reference', 'text'},
        'catalog_question': {'question_uid', 'source_id', 'document_id', 'document_uid', 'path',
                             'start_line', 'end_line', 'text', 'title', 'markdown', 'document_hash',
                             'content_hash', 'question_version', 'verification', 'current_fingerprint'},
        'resume_question_current': {'resume_id', 'resume_question_id', 'content_sha256', 'content',
                                    'field', 'start_line', 'end_line', 'text', 'excerpt_sha256',
                                    'resume_sha256', 'analysis_version', 'source_question_id'},
    }
    require(set(source) == common | fields[kind], 'INVALID_SOURCE_SCHEMA')
    if kind == 'manual':
        require(all(isinstance(source.get(k), str) and source[k].strip() for k in ('reference', 'text')), 'SOURCE_REQUIRED')
    if kind == 'catalog_question':
        require(all(isinstance(source[k], str) and source[k] for k in ('question_uid', 'document_id', 'document_uid', 'path', 'question_version'))
                and all(isinstance(source[k], str) for k in ('title', 'markdown', 'text', 'verification'))
                and type(source['source_id']) is int and source['source_id'] > 0
                and type(source['start_line']) is int and type(source['end_line']) is int
                and 1 <= source['start_line'] <= source['end_line'], 'INVALID_SOURCE_SCHEMA')
        require(all(isinstance(source[k], str) and len(source[k]) == 64
                    and all(c in '0123456789abcdefABCDEF' for c in source[k])
                    for k in ('document_hash', 'content_hash', 'current_fingerprint')), 'INVALID_SOURCE_SCHEMA')
        require(source['current_fingerprint'] == digest(dict(title=source['title'], markdown=source['markdown'],
                raw=source['text'], content_hash=source['content_hash'], document_uid=source['document_uid'])), 'SOURCE_HASH_MISMATCH')
    if kind == 'resume_question_current':
        require(all(isinstance(source[k], str) and source[k] for k in ('resume_id', 'resume_question_id'))
                and type(source['analysis_version']) is int and source['analysis_version'] >= 0
                and isinstance(source['resume_sha256'], str)
                and (source['source_question_id'] is None or isinstance(source['source_question_id'], str)), 'INVALID_SOURCE_SCHEMA')
        require(scope == source['scope'] == 'resume:' + source['resume_id'], 'SCOPE_MISMATCH')
        content = source.get('content')
        require(type(content) is dict and set(content) == {'normalization_version', 'title', 'answer'}
                and content.get('normalization_version') == NORMALIZATION_VERSION
                and all(isinstance(content[k], str) and normalized(content[k]) == content[k] for k in ('title', 'answer'))
                and digest(content) == source['content_sha256'], 'SOURCE_HASH_MISMATCH')
        field = source['field']
        require(field in ('title', 'answer'), 'INVALID_EXCERPT')
        lines = content[field].split('\n')
        start, end = source['start_line'], source['end_line']
        require(type(start) is int and type(end) is int and 1 <= start <= end <= len(lines), 'INVALID_EXCERPT')
        require(source['text'] == '\n'.join(lines[start-1:end])
                and source['excerpt_sha256'] == sha256(source['text'].encode('utf-8')).hexdigest(), 'SOURCE_HASH_MISMATCH')


def observe(session, source):
    """Return current observation, including failures; preview binds this too."""
    kind = source['kind']
    if kind == 'manual':
        return dict(state='current', snapshot_hash=source['snapshot_hash'])
    if kind == 'resume_question_current':
        doc = session.get(ResumeDocument, source['resume_id'])
        q = session.get(ResumeQuestion, source['resume_question_id'])
        if doc is None or q is None or q.resume_id != source['resume_id']:
            return dict(state='SOURCE_DELETED')
        current = digest(private_content(q))
        return dict(state='current' if current == source['content_sha256'] else 'SOURCE_STALE',
                    resume_id=q.resume_id, question_id=q.id, content_sha256=current,
                    normalization_version=NORMALIZATION_VERSION)
    q = session.get(Question, source['question_uid'])
    if q is None or not q.active or q.state == 'retired':
        return dict(state='QUESTION_RETIRED')
    if not _catalog_authentic(session, source):
        return dict(state='SOURCE_STALE')
    for s in session.scalars(select(QuestionSource).where(
            QuestionSource.question_id == q.id, QuestionSource.version_id == q.version_id)):
        if s.verification != 'current_source' or s.unlocated:
            continue
        try:
            _, _, _, fingerprint = _catalog(session, q.id, s.id)
        except ValueError:
            continue
        if fingerprint == source['current_fingerprint']:
            return dict(state='current', fingerprint=fingerprint)
    return dict(state='SOURCE_STALE')
