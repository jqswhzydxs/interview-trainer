"""Deterministic 2B graph planning; original graph and learning facts are read-only."""
from collections import defaultdict
from copy import deepcopy
import heapq
from .rules import canonical, validate_graph, KnowledgeError
from .mastery import knowledge_evidence
from .path_errors import PathError, require_path

PATH_RULE = 'learning-path-v2-proposed'
SEVERITY = dict(conflict=0, weak=1, unknown=2, developing=3, ready_by_rule=4, ready_by_question_rule=4)


def plan(graph, requirements, questions, *, local_day, policy_supports_rating=False, evidence_override=None,
         expand_prerequisites=True):
    """graph contains only version-pinned published DTOs, never latest candidates."""
    nodes = {n['id']: n for n in graph['entities']}
    edges = [*graph['relations'], *graph.get('unavailable', []), *graph.get('retained_withdrawn', [])]
    require_path(len(nodes) == len(graph['entities']), 'GRAPH_INVALID')
    require_path(len(nodes) <= 5000 and len(edges) <= 20000 and len(requirements) <= 100, 'PATH_SCOPE_TOO_LARGE')
    try:
        validate_graph(nodes, edges)
        resolved = {identity: canonical(identity, nodes) for identity in nodes}
    except (KnowledgeError, KeyError, RecursionError) as exc:
        raise PathError('GRAPH_INVALID') from exc
    usable = [e for e in graph['relations'] if e.get('usable', True)
              and e['revision']['payload']['action'] == 'assert']
    unavailable = [e for e in graph.get('unavailable', []) if e['revision']['payload']['action'] == 'assert']
    parents, children, covers, mapping, gaps = defaultdict(set), defaultdict(set), defaultdict(list), defaultdict(set), defaultdict(list)
    for edge in usable:
        a, b = resolved[edge['from_id']], resolved[edge['to_id']]
        if edge['type'] == 'prerequisite':
            parents[b].add(a); children[a].add(b)
        elif edge['type'] == 'covers':
            covers[b].append(edge)
            if nodes[edge['from_id']]['kind'] in ('question', 'resume_question'):
                mapping[edge['from_id']].add(b)
    for edge in unavailable:
        if edge['type'] == 'prerequisite':
            gaps[resolved[edge['to_id']]].append(edge)
    q_by_node = {q['entity_id']: q for q in questions}
    knowledge = {}
    candidates = {}
    for identity, node in nodes.items():
        if node['kind'] != 'knowledge' or resolved[identity] != identity:
            continue
        entries = []
        for edge in covers[identity]:
            q = q_by_node.get(edge['from_id'])
            if q and q.get('usable', True):
                entries.append({**q, 'mapping_count': len(mapping[edge['from_id']]), 'cover_relation': edge})
        candidates[identity] = entries
        lost = [e for e in unavailable if e['type'] == 'covers' and resolved[e['to_id']] == identity
                and nodes[e['from_id']]['kind'] in ('question', 'resume_question')]
        knowledge[identity] = (deepcopy(evidence_override[identity]) if evidence_override is not None and identity in evidence_override
                               else knowledge_evidence(entries, unavailable_covers=lost))
    closure, weights, related_requirements, unmapped = set(), {}, defaultdict(list), []
    seeds = set()
    for requirement in requirements:
        rid = requirement['requirement_id']
        require_path(requirement['weight'] in (1, 2), 'INVALID_REQUIREMENT_WEIGHT')
        targets = sorted({resolved[e['to_id']] for e in usable if e['type'] == 'covers' and e['from_id'] == rid})
        if not targets:
            unmapped.append(dict(requirement_id=rid, reason_codes=['UNMAPPED_REQUIREMENT'],
                                 unavailable_relation_ids=sorted(e['id'] for e in unavailable if e['from_id'] == rid)))
        seeds.update(targets)
        seen, stack = set(), list(targets)
        while stack:
            identity = stack.pop()
            if identity in seen:
                continue
            seen.add(identity); closure.add(identity)
            weights[identity] = max(weights.get(identity, 0), requirement['weight'])
            related_requirements[identity].append(deepcopy(requirement))
            if expand_prerequisites:
                stack.extend(sorted(parents[identity], reverse=True))
    # Order the full closure, including ready bridges. No synthetic fact edge.
    indegrees = {v: len(parents[v] & closure) if expand_prerequisites else 0 for v in closure}
    key = lambda v: (-weights[v], SEVERITY[knowledge[v]['state']], v)
    heap = [key(v) for v in closure if not indegrees[v]]
    heapq.heapify(heap)
    full_order = []
    while heap:
        _, _, identity = heapq.heappop(heap)
        full_order.append(identity)
        if expand_prerequisites:
            for child in sorted(children[identity] & closure):
                indegrees[child] -= 1
                if indegrees[child] == 0:
                    heapq.heappush(heap, key(child))
    require_path(len(full_order) == len(closure), 'GRAPH_INVALID')
    positions = {v: p for p, v in enumerate(full_order)}
    ancestors, inherited_gaps = {}, {}
    for identity in full_order:
        direct = (parents[identity] & closure) if expand_prerequisites else set()
        ancestors[identity] = set(direct)
        inherited_gaps[identity] = {e['id']: e for e in gaps[identity]}
        for parent in direct:
            ancestors[identity].update(ancestors[parent])
            inherited_gaps[identity].update(inherited_gaps[parent])
    pending = [v for v in full_order if knowledge[v]['state'] != 'ready_by_rule']
    chosen, steps, annotations = {}, [], []
    for identity in full_order:
        blockers = sorted((v for v in ancestors[identity] if knowledge[v]['state'] != 'ready_by_rule'), key=positions.__getitem__)
        missing = [inherited_gaps[identity][k] for k in sorted(inherited_gaps[identity])]
        state = knowledge[identity]['state']
        row = dict(id=identity, original_ids=sorted(v for v in nodes if resolved[v] == identity),
                   name=nodes[identity]['revision']['payload']['name'], revision=deepcopy(nodes[identity]['revision']),
                   full_order_index=positions[identity], evidence=knowledge[identity],
                   direct_prerequisites=sorted(parents[identity], key=lambda v: (positions.get(v, -1), v)),
                   blocked_by=blockers, blocked_by_unavailable=[dict(id=e['id'], revision_id=e['revision']['id'],
                       from_id=e['from_id'], to_id=e['to_id'], reason_codes=e.get('reasons', ['UNAVAILABLE_PREREQUISITE'])) for e in missing],
                   requirements=sorted(related_requirements[identity], key=lambda r: r['requirement_id']),
                   weight=weights[identity], executable_now=False, can_open=False, can_produce_new_qualified_rating=False)
        row['reason_codes'] = sorted(set(knowledge[identity]['reason_codes']
            + (['ROLE_RELEVANT'] if identity in seeds else ['PREREQUISITE_GAP'])
            + (['PREREQUISITE_BLOCKED'] if blockers else [])
            + (['UNAVAILABLE_PREREQUISITE'] if missing else [])))
        if state == 'ready_by_rule':
            annotations.append(row)
            continue
        def question_key(q):
            due = q.get('due_day')
            return (0 if due and due <= local_day else 1 if not due else 2,
                    SEVERITY[q['evidence']['state']], due or '9999-12-31',
                    0 if q['kind'] == 'question' else 1, q['id'])
        options = sorted(candidates[identity], key=question_key)
        question = deepcopy(options[0]) if options else None
        row['question'] = question
        if question:
            dedup = (question['scope'], question['kind'], question['id'])
            row['practice_step_id'] = chosen.setdefault(dedup, identity)
            row['can_open'] = True
            row['can_produce_new_qualified_rating'] = question['kind'] == 'question' and policy_supports_rating
        blocked = bool(blockers or missing)
        if blocked:
            row['action'] = 'blocked'
        elif not question:
            row['action'] = 'study_gap'
        elif question['kind'] == 'resume_question':
            row['action'] = 'read_only_gap'
        else:
            row['action'] = 'diagnose' if state in ('unknown', 'conflict') else 'practice'
            row['executable_now'] = True
        row['pending_order_index'] = len(steps)
        steps.append(row)
    relevant_edges = [e for e in edges if (e['type'] == 'prerequisite' and resolved[e['to_id']] in closure)
                      or (e['type'] == 'covers' and resolved[e['to_id']] in closure
                          and (e['from_id'] in q_by_node or nodes[e['from_id']]['kind'] == 'project'
                               or any(r['requirement_id'] == e['from_id'] for r in requirements)))
                      or (e['type'] == 'related_to' and (resolved[e['from_id']] in closure or resolved[e['to_id']] in closure))]
    # Projects are authorized published background only. Their original edges
    # (including unavailable/withdrawn history) never feed the planning inputs.
    reason_nodes = closure | {e['from_id'] for e in relevant_edges} | {e['to_id'] for e in relevant_edges}
    # Keep every merge hop used to explain canonical identity as well.
    for original in list(reason_nodes):
        current = original
        while current in nodes and nodes[current]['revision']['payload']['merge_to'] is not None:
            current = nodes[current]['revision']['payload']['merge_to']
            reason_nodes.add(current)
    return dict(rule_version=PATH_RULE if expand_prerequisites else 'direct-requirement-v1-proposed',
                status='partial' if unmapped else 'blocked' if any(s['action'] in ('study_gap', 'read_only_gap') or s['blocked_by_unavailable'] for s in steps) else 'complete',
                full_order=full_order, path_ids=pending, steps=steps, ready_annotations=annotations,
                unmapped_requirements=unmapped, outside_goal_ids=sorted(set(knowledge) - closure),
                reason_dag=dict(nodes=[deepcopy(nodes[v]) for v in sorted(reason_nodes)],
                                relations=sorted(deepcopy(relevant_edges), key=lambda e: e['id'])),
                generation_complete_is_not_learning_complete=True)
