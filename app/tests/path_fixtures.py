"""Frozen design → pure-rule DTOs. All identities/reviews remain simulations.

This adapter never writes production facts or manufactures human labels. Full
database publication and source authorization are tested separately.
"""
from copy import deepcopy
import json
from pathlib import Path
from backend.knowledge.mastery import question_evidence, effective_events
from backend.knowledge.rules import digest

DESIGN = json.loads((Path(__file__).resolve().parents[1] / 'docs/2b-path-scenarios-v2.json').read_text(encoding='utf-8'))
CASES = {c['id']: c for c in DESIGN['scenarios']}


def node(identity, kind='knowledge', *, scope='public', merge_to=None, active=True, name=None):
    return dict(id=identity, kind=kind, scope=scope, external_id=identity if kind in ('question', 'resume_question') else None,
        usable=active, revision=dict(id=identity+'@r1', hash=digest(identity), payload=dict(
            name=name or identity, domain='explicit-synthetic-domain', aliases=[], merge_to=merge_to,
            active=active, sources=[])), review=dict(id='test-review:'+identity, actor_kind='test_simulation'))


def edge(identity, left, right, kind='prerequisite', *, scope='public', usable=True, reasons=None, action='assert'):
    return dict(id=identity, from_id=left, to_id=right, type=kind, scope=scope, usable=usable,
        reasons=reasons or ([] if usable else ['SOURCE_STALE']), revision=dict(id=identity+'@r1',
        hash=digest(identity), payload=dict(action=action, endpoint_revisions=dict(
            **{'from': left+'@r1', 'to': right+'@r1'}), sources=[])), review=dict(actor_kind='test_simulation'))


def pure_fixture(case_id):
    case = deepcopy(CASES[case_id])
    raw = case['input']
    if raw.get('graph_fixture_ref'):
        fixture = DESIGN['candidate_graph_fixtures'][case_id]
        nodes = [node(n['id'], scope=fixture['scope']) for n in fixture['nodes']]
        edges = [edge(e['id'], e['from_id'], e['to_id'], scope=fixture['scope'],
                      usable=e['source_state'] == 'current', reasons=[e['source_state']])
                 for e in fixture['prerequisite_assertions']]
        refs, questions, overrides = [], [], {}
        for n in fixture['nodes']:
            q = n['question']
            nodes.append(node(q, n['question_kind'], scope=fixture['scope']))
            edges.append(edge('cover:'+q, q, n['id'], 'covers', scope=fixture['scope']))
            question_state = {'ready_by_rule': 'ready_by_question_rule'}.get(n['evidence_state'], n['evidence_state'])
            evidence = dict(state=question_state, reason_codes=['UPSTREAM_SYNTHETIC_INPUT'],
                            score=None, rating_days=0)
            questions.append(dict(id=q, entity_id=q, kind=n['question_kind'], scope=fixture['scope'],
                                  usable=True, due_day=None, evidence=evidence))
            overrides[n['id']] = dict(state=n['evidence_state'], reason_codes=['UPSTREAM_SYNTHETIC_INPUT'])
        for t in fixture['targets']:
            rid = t['requirement_id']
            nodes.append(node(rid, 'requirement', scope=fixture['scope']))
            edges.append(edge('role:'+rid, rid, t['knowledge_id'], 'covers', scope=fixture['scope']))
            refs.append(dict(requirement_id=rid, weight=t['weight']))
        return dict(graph=dict(entities=nodes, relations=[e for e in edges if e['usable']],
                               unavailable=[e for e in edges if not e['usable']]),
                    requirements=refs, questions=questions, local_day='2026-12-01',
                    policy_supports_rating=True, evidence_override=overrides)
    nodes = []
    for n in raw['graph']['nodes']:
        value = node(n['id'], n['kind'], scope=n['scope'], merge_to=n['merge_to'], active=n['active'])
        value['usable'] = n['active'] and n['source_state'] == 'current'
        value['revision']['id'] = n['revision_id']
        nodes.append(value)
    by_id = {n['id']: n for n in nodes}
    edges = []
    for e in raw['graph']['relations']:
        reasons = []
        if e['source_state'] != 'current':
            reasons.append(e['source_state'])
        if not by_id[e['from_id']]['usable'] or not by_id[e['to_id']]['usable']:
            reasons.append('KNOWLEDGE_INACTIVE')
        edges.append(edge(e['id'], e['from_id'], e['to_id'], e['type'], scope=e['scope'],
                          usable=not reasons, reasons=reasons, action=e['action']))
    learning, observation = raw['learning'], raw['observation']
    events = [{**e, 'profile_id': e.get('profile_reference')} for e in learning['events']]
    snapshot = dict(at=observation['at_utc'], local_day=observation['local_day'],
        sequence_cutoff=observation['event_sequence_cutoff'], events=events,
        mastery=[dict(uid=m['question_id'], status=m['status']) for m in learning['marks']],
        mastery_metadata=dict(owners=learning['marks'], guards=learning['mastery_guards']))
    effective = effective_events(events, snapshot['at'], snapshot['local_day'], snapshot['sequence_cutoff'])
    questions = []
    for q in raw['questions']:
        row = dict(id=q['id'], entity_id=q['id'], kind=q['kind'], scope=q['scope'],
            usable=q['active'] and q['source_state'] == 'current', source_state=q['source_state'],
            version=q['content_version'], due_day=q['due_day'])
        row['evidence'] = question_evidence(row, snapshot, effective=effective)
        questions.append(row)
    return dict(graph=dict(entities=nodes, relations=[e for e in edges if e['usable']],
                           unavailable=[e for e in edges if not e['usable']]),
        requirements=[dict(requirement_id=r['id'], weight=r['weight']) for r in raw['goal']['requirements']],
        questions=questions, local_day=snapshot['local_day'],
        policy_supports_rating=raw['versions']['policy_id'] != 'legacy-fixed-v1')
