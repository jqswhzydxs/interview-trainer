"""Pure rules shared by publication, read projection and backup validation."""
import hashlib
import json
import unicodedata

RULE_VERSION = 'knowledge-relations-v1'
NORMALIZATION_VERSION = 'resume-question-content-v1'
NAMES_VERSION = 'knowledge-names-v1'


class KnowledgeError(ValueError):
    def __init__(self, code, status=422):
        self.code, self.status = code, status
        super().__init__(code)


def require(condition, code, status=422):
    if not condition:
        raise KnowledgeError(code, status)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def term(value):
    require(isinstance(value, str) and bool(value.strip()), 'INVALID_NAME')
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def canonical(entity_id, nodes):
    seen = set()
    while True:
        require(entity_id in nodes, 'MISSING_ENDPOINT')
        require(entity_id not in seen, 'MERGE_CYCLE')
        seen.add(entity_id)
        target = nodes[entity_id]['revision']['payload']['merge_to']
        if target is None:
            return entity_id
        origin, other = nodes[entity_id], nodes.get(target)
        require(other is not None and origin['kind'] == other['kind'] == 'knowledge'
                and origin['scope'] == other['scope']
                and origin['revision']['payload']['domain'] == other['revision']['payload']['domain'], 'INVALID_MERGE')
        entity_id = target


def endpoint_rules(scope, relation_type, a, b):
    require(a['id'] != b['id'], 'SELF_LOOP')
    require(relation_type in ('covers', 'prerequisite', 'related_to'), 'INVALID_RELATION_TYPE')
    if relation_type == 'covers':
        require(a['kind'] in ('question', 'resume_question', 'project', 'requirement') and b['kind'] == 'knowledge', 'INVALID_ENDPOINT_TYPE')
        require(a['scope'] == scope and (b['scope'] == scope or (scope != 'public' and b['scope'] == 'public')), 'SCOPE_MISMATCH', 404)
        require((scope == 'public' and a['kind'] != 'resume_question') or (scope != 'public' and a['kind'] != 'question'), 'INVALID_ENDPOINT_TYPE')
    else:
        require(a['kind'] == b['kind'] == 'knowledge' and a['scope'] == b['scope'] == scope, 'SCOPE_MISMATCH', 404)


def validate_graph(nodes, relations):
    """Validate all asserted facts, including inactive/stale edges; no hidden DAG."""
    names, edges, adjacency = {}, set(), {}
    for identity, node in nodes.items():
        resolved = canonical(identity, nodes)
        payload = node['revision']['payload']
        if node['kind'] != 'knowledge':
            continue
        for name in [payload['name'], *payload['aliases']]:
            key = (node['scope'], term(payload['domain']), term(name))
            require(key not in names or names[key] == resolved, 'ALIAS_CONFLICT')
            names[key] = resolved
    for relation in relations:
        a, b = nodes.get(relation['from_id']), nodes.get(relation['to_id'])
        require(a is not None and b is not None, 'MISSING_ENDPOINT')
        endpoint_rules(relation['scope'], relation['type'], a, b)
        if relation['revision']['payload']['action'] == 'withdraw':
            continue
        left, right = canonical(a['id'], nodes), canonical(b['id'], nodes)
        require(left != right, 'SELF_LOOP')
        if relation['type'] == 'related_to':
            left, right = sorted((left, right))
        key = (relation['scope'], relation['type'], left, right)
        require(key not in edges, 'DUPLICATE_RELATION')
        edges.add(key)
        if relation['type'] == 'prerequisite':
            adjacency.setdefault(left, []).append(right)
    visiting, done = set(), set()
    for identity in sorted(adjacency):
        if identity in done:
            continue
        # Explicit DFS stack preserves cycle semantics without Python's call
        # stack limiting otherwise valid graphs within the 2B node limit.
        visiting.add(identity)
        stack = [(identity, iter(sorted(adjacency.get(identity, []))))]
        while stack:
            parent, children = stack[-1]
            child = next(children, None)
            if child is None:
                visiting.remove(parent); done.add(parent); stack.pop()
                continue
            require(child not in visiting, 'PREREQUISITE_CYCLE')
            if child not in done:
                visiting.add(child)
                stack.append((child, iter(sorted(adjacency.get(child, [])))))
