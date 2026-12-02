"""B2/B3 runtime contracts. AI expectations are assertions, never human labels."""
from copy import deepcopy
from datetime import date, timedelta
import random
import pytest
from backend.knowledge.mastery import question_evidence, knowledge_evidence
from backend.knowledge.path import plan
from backend.knowledge.path_errors import PathError
from path_fixtures import CASES, pure_fixture, node, edge


@pytest.mark.parametrize('case_id', [f'E{i:02}' for i in range(1, 14)]
    + [f'G{i:02}' for i in range(1, 15) if i != 12] + ['P01', 'N04'])
def test_frozen_evidence_and_graph_contracts(case_id):
    expected = CASES[case_id]['expected']
    if expected['status'] in ('GRAPH_INVALID', 'LEARNING_FACTS_INVALID'):
        with pytest.raises(PathError, match=expected['status']):
            plan(**pure_fixture(case_id))
        return
    inputs = pure_fixture(case_id)
    before = deepcopy(inputs)
    actual = plan(**inputs)
    assert inputs == before
    assert actual['path_ids'] == expected['path_ids']
    assert actual['status'] == expected['status']
    baseline = plan(**inputs, expand_prerequisites=False)
    assert baseline['path_ids'] == expected['baseline_path_ids']
    if expected.get('steps'):
        rows = {r['id']: r for r in actual['steps']}
        for step in expected['steps']:
            assert rows[step['id']]['blocked_by'] == step['blocked_by']
            assert rows[step['id']]['action'] == step['action']
            assert rows[step['id']]['question']['id'] == step.get('question', step.get('planned_question'))
    if case_id == 'E07':
        q = inputs['questions'][0]['evidence']
        assert (q['numerator'], q['denominator'], q['score']) == (490, 7, 70)
    if case_id == 'E08':
        assert inputs['questions'][0]['evidence']['state'] == 'developing'
        assert inputs['questions'][0]['evidence']['numerator'] == 420
    if case_id == 'E10':
        q = {q['id']: q for q in inputs['questions']}
        assert q['qA']['evidence']['rating_days'] == 2
        assert q['qB']['evidence']['declaration_origin'] == 'legacy_forget_owned'
    if case_id == 'G07':
        # qB's unknown state ranks before ready qA for B. The contract is at
        # most one primary entrance per chosen question, not forced selection.
        primary_q_a = [r for r in actual['steps'] if r['question']
                       and r['question']['id'] == 'qA' and r['practice_step_id'] == r['id']]
        assert len(primary_q_a) == 1
    if case_id == 'G08':
        assert 'AliasA' in actual['steps'][0]['original_ids']
        assert {'AliasA', 'A'} <= {n['id'] for n in actual['reason_dag']['nodes']}


@pytest.mark.parametrize('case_id', [f'G{i}' for i in range(201, 206)])
def test_ready_bridges_preserve_order_blocking_and_original_edges(case_id):
    inputs = pure_fixture(case_id)
    before = deepcopy(inputs)
    expected = CASES[case_id]['expected']
    actual = plan(**inputs)
    assert inputs == before
    assert actual['full_order'] == expected['full_order']
    assert actual['path_ids'] == expected['path_ids']
    for row, want in zip(actual['steps'], expected['steps'], strict=True):
        for field in ('id', 'action', 'blocked_by', 'executable_now', 'can_open', 'can_produce_new_qualified_rating'):
            assert row[field] == want[field]
        assert [g['revision_id'] for g in row['blocked_by_unavailable']] == want['blocked_by_unavailable']
    for want in expected.get('ready_annotations', []):
        row = next(r for r in actual['ready_annotations'] if r['id'] == want['id'])
        if 'blocked_by' in want:
            assert row['blocked_by'] == want['blocked_by']
        if 'blocked_by_unavailable' in want:
            assert [g['revision_id'] for g in row['blocked_by_unavailable']] == want['blocked_by_unavailable']
        assert row['executable_now'] is False
    fact_edges = {e['id'] for e in inputs['graph']['relations'] + inputs['graph']['unavailable']}
    assert {e['id'] for e in actual['reason_dag']['relations']} <= fact_edges
    rng = random.Random(47)
    rng.shuffle(inputs['graph']['entities']); rng.shuffle(inputs['graph']['relations'])
    assert plan(**inputs) == actual


@pytest.mark.parametrize('ratings,expected', [([3], 'unknown'), ([3, 3], 'unknown'),
    ([3, 3, 3], 'ready_by_question_rule'), ([3, 3, 2], 'developing'),
    ([3, 2, 3], 'developing'), ([3, 2, 2], 'weak'), ([2, 4, 4], 'weak'),
    ([1], 'weak'), ([4, 4, 4], 'ready_by_question_rule')])
def test_exact_recent_weight_thresholds(ratings, expected):
    events = []
    for i, rating in enumerate(ratings):
        day = (date(2026, 12, 1) - timedelta(days=i)).isoformat()
        events.append(dict(event_id=f'r{i}', question_id='q', event_type='rating', rating=rating,
            local_day=day, occurred_at=day+'T01:00:00Z', time_precision='instant',
            bank_version_id='v1', question_version_id=None))
    result = question_evidence(dict(id='q', kind='question', version='v1'),
        dict(events=events, at='2026-12-01T04:00:00Z', local_day='2026-12-01'))
    assert result['state'] == expected


def test_unavailable_coverage_cannot_make_remaining_good_question_ready():
    q = dict(evidence=dict(state='ready_by_question_rule', score=100, rating_days=3), mapping_count=1)
    assert knowledge_evidence([q], unavailable_covers=[dict(id='lost')])['state'] == 'unknown'
    assert knowledge_evidence([q])['state'] == 'ready_by_rule'
    assert knowledge_evidence([])['diagnostic_score'] is None


def test_private_question_does_not_inherit_public_events_or_mastered():
    snapshot = dict(events=[], mastery=[dict(uid='private', status='mastered')],
                    at='2026-12-01T04:00:00Z', local_day='2026-12-01')
    result = question_evidence(dict(id='private', kind='resume_question', source_question_id='public'), snapshot)
    assert result['state'] == 'unknown' and result['ratings'] == [] and result['declaration'] is None


def test_dedup_due_order_and_fixed_private_capabilities():
    inputs = pure_fixture('G07')
    result = plan(**inputs)
    assert result['steps'][0]['can_produce_new_qualified_rating'] is False
    inputs['questions'] = [q for q in inputs['questions'] if q['id'] != 'qB']
    selected = plan(**inputs)
    rows = {r['id']: r for r in selected['steps']}
    assert rows['A']['practice_step_id'] == rows['B']['practice_step_id'] == 'A'
    # A valid private graph has only same-owner private requirements and covers.
    scope = 'resume:synthetic-owner'
    graph = dict(entities=[node('P', scope=scope), node('pq', 'resume_question', scope=scope),
                           node('R', 'requirement', scope=scope)],
        relations=[edge('rq', 'R', 'P', 'covers', scope=scope), edge('cq', 'pq', 'P', 'covers', scope=scope)])
    private = plan(graph, [dict(requirement_id='R', weight=2)], [dict(entity_id='pq', id='pq', scope=scope,
        kind='resume_question', evidence=dict(state='unknown', score=None, rating_days=0))], local_day='2026-12-01')
    row = private['steps'][0]
    assert (row['action'], row['can_open'], row['executable_now'], row['can_produce_new_qualified_rating']) == (
        'read_only_gap', True, False, False)


def test_retained_withdrawal_is_validated_but_does_not_add_prerequisite():
    inputs = pure_fixture('G201')
    inputs['graph']['retained_withdrawn'] = [edge('withdrawn', 'C', 'A', action='withdraw')]
    assert plan(**inputs)['path_ids'] == ['A', 'C']
    inputs['graph']['retained_withdrawn'][0]['to_id'] = 'absent'
    with pytest.raises(PathError, match='GRAPH_INVALID'):
        plan(**inputs)


def test_deep_valid_graph_is_not_mistaken_for_cycle():
    from backend.knowledge.rules import validate_graph, KnowledgeError
    nodes = {str(i): node(str(i)) for i in range(1200)}
    edges = [edge('p'+str(i), str(i), str(i+1)) for i in range(1199)]
    validate_graph(nodes, edges)
    with pytest.raises(KnowledgeError, match='PREREQUISITE_CYCLE'):
        validate_graph(nodes, edges+[edge('cycle', '1199', '0')])


def test_display_names_do_not_set_stable_priority():
    inputs = pure_fixture('G01')
    before = plan(**inputs)
    for i, item in enumerate(inputs['graph']['entities']):
        item['revision']['payload']['name'] = '反向名称'+str(100-i)
    assert plan(**inputs)['path_ids'] == before['path_ids']
