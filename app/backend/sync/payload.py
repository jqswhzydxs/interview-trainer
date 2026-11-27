"""Pure catalog construction and invariants, shared by staging and publishing."""

from copy import deepcopy

from backend.sync.config import SyncError, sha
from backend.sync.identity import canonical, enrich_question, source_state
from importer.build import normalized_heading


def rebuild(payload):
    payload = deepcopy(payload)
    previous_nodes = payload.pop("_previous_nodes", payload.get("nodes", []))
    previous_edges = payload.pop("_previous_edges", payload.get("edges", []))
    nodes, edges = {}, {}
    modules = {m[0]: m[1] for m in payload["modules"]}
    questions = payload["questions"]
    for order, q in enumerate(questions):
        enrich_question(q)
        q["position"] = order
        q["state"] = source_state(q["sources"]) if q["active"] else "retired"
        answers = [i for i, s in enumerate(q["sources"]) if s["markdown"]]
        current_answers = [
            i
            for i in answers
            if q["sources"][i].get("verification") == "current_source"
        ]
        if current_answers:
            answers = current_answers
        q["primary"] = next(
            (i for i in answers if q["sources"][i].get("brief")),
            answers[0] if answers else 0,
        )
        if not q["active"]:
            continue
        if q.get("details", {}).get("directory_paths"):
            for directory in q["details"]["directory_paths"]:
                parent = None
                path = []
                for name in directory:
                    path.append(name.casefold())
                    uid = "ai-node:" + sha("/".join(path))[:24]
                    if uid not in nodes:
                        nodes[uid] = dict(id=uid, parent_id=parent, name=name, module=q["c"], position=len(nodes))
                    edges[q["id"], uid] = order
                    parent = uid
            continue
        for source in q["sources"]:
            module = source.get("module", q["c"])
            root = "module:" + module
            if root not in nodes:
                nodes[root] = dict(
                    id=root,
                    parent_id=None,
                    name=modules.get(module, module),
                    module=module,
                    position=len(nodes),
                )
            edges[q["id"], root] = order
            headings = source["section"].split(" / ")
            if headings and canonical(headings[-1]) == canonical(q["q"]):
                headings.pop()
            path, parent = [], root
            for heading in headings:
                name = normalized_heading(heading)
                if not name or name == modules.get(module):
                    continue
                path.append(name.casefold())
                uid = "node:" + sha(module + "/" + "/".join(path))[:20]
                if uid not in nodes:
                    nodes[uid] = dict(
                        id=uid,
                        parent_id=parent,
                        name=name,
                        module=module,
                        position=len(nodes),
                    )
                edges[q["id"], uid] = order
                parent = uid
    active = {q["id"] for q in questions if q["active"]}
    for topic in payload["topics"]:
        topic["gap"] = topic.get("gap") or ""
        topic["ids"] = list(dict.fromkeys(uid for uid in topic["ids"] if uid in active))
        topic["status"] = (
            "暂无专属原题"
            if not topic["ids"]
            else "部分覆盖"
            if topic.get("partial")
            else "已收录"
        )
    payload["nodes"] = list(nodes.values())
    payload["edges"] = [
        dict(question_id=q, node_id=n, position=p) for (q, n), p in edges.items()
    ]
    # Preserve a unique AI directory rename when its parent and question membership agree.
    old_nodes = {n["id"]: n for n in previous_nodes}
    old_edges = previous_edges
    if old_nodes:
        memberships = lambda es, uid: {e["question_id"] for e in es if e["node_id"] == uid}
        mapping = {}
        for node in payload["nodes"]:
            if node["id"] in old_nodes or not node["id"].startswith("ai-node:"):
                continue
            parent = mapping.get(node["parent_id"], node["parent_id"])
            options = [old for old in old_nodes.values() if old["id"].startswith("ai-node:")
                       and old["parent_id"] == parent and old["id"] not in nodes
                       and (old["name"].casefold() == node["name"].casefold()
                            or memberships(old_edges, old["id"]) == memberships(payload["edges"], node["id"]))]
            named = [old for old in options if old["name"].casefold() == node["name"].casefold()]
            options = named or options
            if len(options) == 1 and options[0]["id"] not in mapping.values():
                mapping[node["id"]] = options[0]["id"]
        for node in payload["nodes"]:
            node["id"] = mapping.get(node["id"], node["id"])
            node["parent_id"] = mapping.get(node["parent_id"], node["parent_id"])
        for edge in payload["edges"]:
            edge["node_id"] = mapping.get(edge["node_id"], edge["node_id"])
    return payload


def statistics(payload):
    questions = [q for q in payload["questions"] if q.get("active", True)]
    topics = payload["topics"]
    unlocated = [
        dict(
            question_id=q["id"],
            question=q["q"],
            file=s["file"],
            old_line=s["line"],
            last_located_version=s.get("last_located_version"),
            status="snapshot_preserved",
            message="当前原文无法定位；保留旧题库快照，未绑定相邻内容",
        )
        for q in questions
        for s in q["sources"]
        if s.get("verification") == "snapshot_only"
    ]
    return dict(
        allQuestions=len(questions),
        catalogNodes=len(payload["nodes"]),
        actual=dict(
            categories=len({t["category"] for t in topics}),
            topics=len(topics),
            questions=len({uid for t in topics for uid in t["ids"]}),
            sources=sum(len(q["sources"]) for q in questions if q["topics"]),
        ),
        zeroTopics=[t["id"] for t in topics if not t["ids"]],
        partialTopics=[t["id"] for t in topics if t.get("partial")],
        missingAnswers=sum(
            not any(s["markdown"] for s in q["sources"]) for q in questions
        ),
        linkOnly=sum(q["state"] == "link_only" for q in questions),
        unlocatedCount=len({a["question_id"] for a in unlocated}),
        withoutResume=sum(not q["topics"] for q in questions),
        multiSource=sum(len(q["sources"]) > 1 for q in questions),
        multiTopic=sum(len(q["topics"]) > 1 for q in questions),
        unlocated=unlocated,
        anomalies=unlocated,
    )


def validate(payload, manifest):
    ids = [q["id"] for q in payload["questions"]]
    if len(ids) != len(set(ids)):
        raise SyncError("稳定题目 ID 冲突")
    documents = {f["id"]: f for f in manifest}
    topic_ids = {t["id"] for t in payload["topics"]}
    bindings = {}
    for q in payload["questions"]:
        if q["question_uid"] != q["id"] or not q["q"].strip() or not q["sources"]:
            raise SyncError("题库数据结构校验失败：身份、题干或来源为空")
        if not set(q["topics"]).issubset(topic_ids):
            raise SyncError("题目关联不存在的简历知识点")
        for s in q["sources"]:
            if s.get("verification") == "snapshot_only":
                continue
            doc = documents.get(s["document_uid"])
            if not doc or not doc["exists"]:
                raise SyncError("来源未登记或文件不存在")
            lines = doc["text"].splitlines()
            if not 1 <= s["line"] <= s["end"] <= len(lines):
                raise SyncError("答案来源边界无效")
            if s["raw"] != "\n".join(lines[s["line"] - 1 : s["end"]]):
                raise SyncError("答案来源与捕获原文不一致")
            key = (s["document_uid"], s["line"])
            if key in bindings and bindings[key] != q["id"]:
                raise SyncError("同一来源绑定到多个题目；请处理身份冲突")
            bindings[key] = q["id"]
    positions = {}
    for doc, pos in bindings:
        positions.setdefault(doc, []).append(pos)
    for q in payload["questions"]:
        for s in q["sources"]:
            if s.get("verification") == "snapshot_only":
                continue
            next_positions = [p for p in positions[s["document_uid"]] if p > s["line"]]
            if next_positions and s["end"] >= min(next_positions):
                raise SyncError("答案越过下一题边界")
