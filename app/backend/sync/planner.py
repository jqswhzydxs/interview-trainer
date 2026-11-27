"""Deterministic identity proposals. Similarity only creates a manual decision."""

import json
from collections import Counter, defaultdict
from copy import deepcopy
from difflib import SequenceMatcher, unified_diff

from backend.sync.config import SyncError, sha
from backend.sync.identity import canonical, document_uid, enrich_question, legacy_id
from backend.sync.payload import rebuild, statistics, validate


def capture_manifest(captured, previous, registry=None):
    by_key = {f["key"]: f for f in previous}
    by_path = {f["path"]: f for f in previous}
    historical_by_key = {f["key"]: f for f in registry or []}
    historical_by_path = {f["path"]: f for f in registry or []}
    live_paths = {f["path"] for f in captured if f["exists"]}
    result = []
    used = set()
    for f in captured:
        old = by_key.get(f["key"]) or by_path.get(f["path"])
        if not old:
            options = [
                p
                for p in previous
                if p["id"] not in used
                and p["path"] not in live_paths
                and (
                    (f["sha256"] and p["sha256"] == f["sha256"])
                    or (
                        p["path"] in f.get("aliases", [])
                        and sum(
                            p["path"] in item.get("aliases", []) for item in captured
                        )
                        == 1
                    )
                )
            ]
            if len(options) == 1:
                old = options[0]
        identity = (
            old or historical_by_key.get(f["key"]) or historical_by_path.get(f["path"])
        )
        uid = identity["id"] if identity else document_uid(f["path"])
        if uid in used:
            raise SyncError("稳定文档 ID 冲突；拆分文件请使用独立 key")
        used.add(uid)
        aliases = list(
            dict.fromkeys(
                [
                    *f.get("aliases", []),
                    *(identity.get("aliases", []) if identity else []),
                    *(
                        [identity["path"]]
                        if identity and identity["path"] != f["path"]
                        else []
                    ),
                ]
            )
        )
        changed = (
            not old
            or old["sha256"] != f["sha256"]
            or old["path"] != f["path"]
            or old.get("exists", True) != f["exists"]
        )
        kind = (
            "added"
            if not old
            else "removed"
            if not f["exists"]
            else "renamed"
            if old["path"] != f["path"]
            else "modified"
            if changed
            else "unchanged"
        )
        result.append(
            dict(
                f,
                id=uid,
                aliases=aliases,
                content_version=(identity.get("content_version", 1) if identity else 0)
                + int(not identity or identity["sha256"] != f["sha256"]),
                change=kind,
                previous_path=old["path"] if old else None,
                previous_sha256=old["sha256"] if old else None,
            )
        )
    for old in previous:
        if old["id"] not in used:
            if old.get("ai_managed"):
                result.append(dict(old, change="unchanged", configured=False))
                continue
            result.append(
                dict(
                    old,
                    exists=False,
                    text="",
                    sha256="",
                    size=0,
                    change="removed" if old.get("exists") else "unchanged",
                    configured=False,
                )
            )
    return result


def excerpt(q):
    return dict(
        question_uid=q["id"],
        title=q["q"],
        state=q.get("state"),
        sources=[
            dict(
                file=s["file"],
                line=s["line"],
                section=s["section"],
                answer=s["markdown"][:1200],
                raw=s["raw"][:1800],
                document_uid=s["document_uid"],
                verification=s.get("verification"),
            )
            for s in q["sources"]
        ],
    )


def proposal(c, score=1.0, method="exact"):
    return dict(
        candidate_id=c["id"],
        title=c["title"],
        score=round(score, 4),
        method=method,
        source=c["source"],
    )


def plan(base, parsed, manifest, decisions=None):
    decisions = decisions or {}
    payload = deepcopy(base)
    questions = {q["id"]: enrich_question(q) for q in payload["questions"]}
    candidates = {c["id"]: c for c in parsed["candidates"]}
    managed = {(s["document_uid"], s["line"]) for q in questions.values()
               if q.get("details", {}).get("managed_by") == "ai-import" for s in q["sources"]}
    candidates = {cid: c for cid, c in candidates.items()
                  if (c["source"]["document_uid"], c["source"]["line"]) not in managed}
    lookup = defaultdict(set)
    legacy_lookup = defaultdict(set)
    for q in questions.values():
        for title in [q["q"], *[a["text"] for a in q.get("aliases", [])]]:
            lookup[canonical(title)].add(q["id"])
            legacy_lookup[legacy_id(title)].add(q["id"])
    bindings = {}
    anomalies = []
    manual_titles = {}

    def anomaly(key, kind, details, blocking=True):
        decision = decisions.get(key, {})
        resolved = decision.get("action") in (
            "same",
            "new",
            "deleted",
            "accept",
            "keep_snapshot",
        )
        item = dict(
            key=key,
            kind=kind,
            blocking=blocking,
            resolved=resolved,
            details=dict(details, decision=decision),
        )
        anomalies.append(item)
        return decision if resolved else {}

    for cid, c in candidates.items():
        if (
            c.get("reason") == "unchanged_source"
            and c.get("known_question_uid") in questions
        ):
            bindings[cid] = c["known_question_uid"]
            continue
        options = legacy_lookup.get(legacy_id(c["title"])) or lookup.get(
            c["canonical_text"], set()
        )
        if len(options) == 1:
            bindings[cid] = next(iter(options))
        elif len(options) > 1:
            key = "identity:" + cid
            d = anomaly(
                key,
                "identity_conflict",
                dict(
                    candidate=proposal(c),
                    old_questions=[excerpt(questions[u]) for u in sorted(options)],
                ),
            )
            if d.get("action") == "same":
                uid = d.get("question_uid")
                if uid not in options:
                    raise SyncError("人工选择的旧题不在候选列表中")
                bindings[cid] = uid
            elif d.get("action") == "new":
                bindings[cid] = None
    # New repeated positions require acknowledgement even if their title is exact.
    groups = defaultdict(list)
    for cid, uid in bindings.items():
        if uid:
            groups[uid, candidates[cid]["source"]["document_uid"]].append(cid)
    for (uid, doc), cids in groups.items():
        old = [s for s in questions[uid]["sources"] if s["document_uid"] == doc]
        if len(cids) > max(1, len(old)):
            key = "locations:" + uid + ":" + doc
            d = anomaly(
                key,
                "multiple_locations",
                dict(
                    old_question=excerpt(questions[uid]),
                    candidates=[proposal(candidates[c]) for c in cids],
                ),
            )
            for cid in cids:
                bindings.pop(cid, None)
            if d.get("action") == "same":
                chosen = d.get("candidate_ids", [])
                if not chosen or not set(chosen).issubset(cids):
                    raise SyncError("请选择一个或多个有效原文位置")
                bindings.update({cid: uid for cid in chosen})
                bindings.update({cid: None for cid in cids if cid not in chosen})
            elif d.get("action") == "new":
                bindings.update({cid: None for cid in cids})
            elif d.get("action") == "deleted":
                questions[uid]["active"] = False
                bindings.update({cid: None for cid in cids})
    # A changed title is a proposal even when its answer/context fingerprint agrees.
    # It never silently inherits an old UID.
    pending = {
        c["id"]: c
        for c in candidates.values()
        if c["id"] not in bindings
        and not any(
            a["details"].get("candidate", {}).get("candidate_id") == c["id"]
            for a in anomalies
        )
    }
    for cid, c in pending.items():
        if any(
            a["kind"] == "multiple_locations"
            and cid in [p["candidate_id"] for p in a["details"]["candidates"]]
            for a in anomalies
        ):
            continue
        options = []
        for uid, q in questions.items():
            if q["c"] != c["module"]:
                continue
            existing = [
                candidates[k]["source"] for k, u in bindings.items() if u == uid
            ]
            missing_docs = {
                s["document_uid"]
                for s in q["sources"]
                if not any(e["document_uid"] == s["document_uid"] for e in existing)
            }
            if existing and c["source"]["document_uid"] not in missing_docs:
                continue
            ratio = SequenceMatcher(
                None, canonical(q["q"]), c["canonical_text"], autojunk=False
            ).ratio()
            same_doc = [
                s
                for s in q["sources"]
                if s["document_uid"] == c["source"]["document_uid"]
            ]
            body_match = bool(c["source"]["markdown"]) and any(
                s["markdown"] == c["source"]["markdown"] for s in same_doc
            )
            same_section = any(
                s["section"].rsplit(" / ", 1)[0]
                == c["source"]["section"].rsplit(" / ", 1)[0]
                for s in same_doc
            )
            if body_match or (ratio >= 0.68 and (same_doc or ratio >= 0.88)):
                score = max(ratio, 0.98 if body_match else 0)
                options.append(
                    (
                        uid,
                        score,
                        "context_fingerprint"
                        if body_match
                        else "section_similarity"
                        if same_section
                        else "similarity",
                    )
                )
        if options:
            options.sort(key=lambda item: (-item[1], item[0]))
            key = "matching:" + cid
            d = anomaly(
                key,
                "title_matching",
                dict(
                    candidate=proposal(c),
                    old_questions=[
                        dict(
                            excerpt(questions[uid]),
                            score=round(score, 4),
                            method=method,
                        )
                        for uid, score, method in options
                    ],
                ),
            )
            if d.get("action") == "same":
                uid = d.get("question_uid")
                if uid not in {o[0] for o in options}:
                    raise SyncError("人工选择的旧题不在候选列表中")
                bindings[cid] = uid
                manual_titles[uid] = c["title"]
            elif d.get("action") in ("new", "deleted"):
                bindings[cid] = None
                if d["action"] == "deleted":
                    uid = d.get("question_uid")
                    if uid not in {o[0] for o in options}:
                        raise SyncError("请选择被删除的旧题")
                    questions[uid]["active"] = False
        else:
            bindings[cid] = None
    # Construct permanent IDs for explicit new questions. Collisions create a new
    # UID; no historical identity is reassigned or removed.
    new_groups = {}
    for cid, uid in list(bindings.items()):
        c = candidates[cid]
        if uid is None:
            key = c["canonical_text"]
            if key not in new_groups:
                uid = legacy_id(c["title"])
                if uid in questions:
                    uid = "q-" + sha(cid)[:24]
                new_groups[key] = uid
                questions[uid] = enrich_question(
                    dict(
                        id=uid,
                        q=c["title"],
                        c=c["module"],
                        f=c["frequency"],
                        sources=[],
                        topics=[],
                        primary=0,
                        active=True,
                        aliases=[],
                    )
                )
            uid = new_groups[key]
            bindings[cid] = uid
    matched = defaultdict(list)
    for cid, uid in bindings.items():
        matched[uid].append(candidates[cid])
    for uid, q in questions.items():
        if q.get("details", {}).get("managed_by") == "ai-import":
            for source in q["sources"]:
                doc = next((f for f in manifest if f["id"] == source["document_uid"]), None)
                raw = "\n".join(doc["text"].splitlines()[source["line"]-1:source["end"]]) if doc else ""
                if raw != source["raw"]:
                    source["verification"] = "snapshot_only"
                    anomaly("missing:" + uid + ":" + source["document_uid"] + ":" + str(source["line"]),
                            "source_missing", dict(old_question=excerpt(q), source=source,
                            message="AI 审核来源已变化，请保留快照或重新 AI 导入"), blocking=False)
            continue
        old_sources = deepcopy(q["sources"])
        current = matched.get(uid, [])
        if uid not in manual_titles and old_sources:
            primary = old_sources[min(q.get("primary", 0), len(old_sources) - 1)]
            changed_title = [
                c
                for c in current
                if c["source"]["document_uid"] == primary["document_uid"]
                and c["source"]["raw"].splitlines()[0] != primary["raw"].splitlines()[0]
                and c["title"] != q["q"]
            ]
            if len(changed_title) == 1 and canonical(changed_title[0]["title"]) in {
                canonical(q["q"]),
                *[canonical(a["text"]) for a in q.get("aliases", [])],
            }:
                manual_titles[uid] = changed_title[0]["title"]
        if current and not any(
            d.get("action") == "deleted" and d.get("question_uid") == uid
            for d in decisions.values()
        ):
            q["active"] = True
        if uid in manual_titles and q["q"] != manual_titles[uid]:
            if not any(a["text"] == q["q"] for a in q["aliases"]):
                q["aliases"].append(
                    dict(text=q["q"], legacy_question_id=legacy_id(q["q"]))
                )
            q["q"] = manual_titles[uid]
        sources = [deepcopy(c["source"]) for c in current]
        remaining = list(sources)
        exact_pairs = {}
        for i, old in enumerate(old_sources):
            exact = next((s for s in remaining if s["raw"] == old["raw"]), None)
            if exact is not None:
                exact_pairs[i] = exact
                remaining.remove(exact)
        for i, old in enumerate(old_sources):
            corresponding = exact_pairs.get(i)
            if corresponding is None:
                corresponding = next(
                    (s for s in remaining if s["document_uid"] == old["document_uid"]),
                    None,
                )
            if corresponding is None and remaining:
                corresponding = next(
                    (s for s in remaining if s["raw"] == old["raw"]), remaining[0]
                )
            if corresponding:
                if corresponding in remaining:
                    remaining.remove(corresponding)
                if (
                    old.get("last_indexed_version")
                    and old["chunk_content_hash"] == corresponding["chunk_content_hash"]
                ):
                    corresponding["last_indexed_version"] = old["last_indexed_version"]
                continue
            preserved = dict(old, verification="snapshot_only")
            sources.append(preserved)
            newly_missing = old.get("verification") != "snapshot_only"
            key = "missing:" + uid + ":" + old["document_uid"] + ":" + str(old["line"])
            d = anomaly(
                key,
                "source_missing",
                dict(
                    old_question=excerpt(q),
                    source=old,
                    message="当前原文无法定位，保留旧快照",
                ),
                blocking=newly_missing and q.get("active", True),
            )
            if d.get("action") == "deleted":
                q["active"] = False
        q["sources"] = sources
        if current:
            priority = {"unrated": 0, "low": 1, "mid": 2, "high": 3}
            f = max((c["frequency"] for c in current), key=lambda f: priority[f])
            # Unchanged sources carry their own current rating. An old aggregate
            # must not conceal a downgrade in another source. Preserve historical
            # selection rules when the underlying frequency evidence is unchanged.
            before_f = parsed.get("frequency_before", {}).get(uid, q["f"])
            if not old_sources or f != before_f:
                q["f"] = f
        enrich_question(q)
    payload["questions"] = list(questions.values())
    if parsed.get("index"):
        index = parsed["index"]
        current_lookup = defaultdict(set)
        for q in questions.values():
            for title in [q["q"], *[a["text"] for a in q["aliases"]]]:
                current_lookup[canonical(title)].add(q["id"])
        topics = deepcopy(index["topics"])
        for t in topics:
            t["ids"] = []
            for title in index["links"][t["id"]]:
                opts = current_lookup.get(canonical(title), set())
                if len(opts) != 1:
                    decision = anomaly(
                        "resume:" + t["id"] + ":" + sha(title)[:16],
                        "resume_conflict",
                        dict(
                            topic=t["id"],
                            title=title,
                            old_questions=[excerpt(questions[u]) for u in sorted(opts)],
                            message="索引原题无法唯一映射到候选题库",
                        ),
                    )
                    if decision.get("action") == "same":
                        if decision.get("question_uid") not in opts:
                            raise SyncError("简历关联只能选择列出的候选题目")
                        t["ids"].append(decision["question_uid"])
                else:
                    t["ids"].append(next(iter(opts)))
        payload["topics"] = topics
        for q in questions.values():
            q["topics"] = [t["id"] for t in topics if q["id"] in t["ids"]]
    payload = rebuild(payload)
    validate(payload, manifest)
    changes = []
    # Stable per-(kind, question) ordinals keep change/anomaly keys valid across
    # recomputations, so decisions survive and rows can be upserted by key.
    ordinals = defaultdict(int)

    def change(kind, q, before, after, risk="safe", details=None):
        title = q["q"] if q else ""
        uid = q["id"] if q else None
        diff = "\n".join(
            unified_diff(
                before.get("markdown", "").splitlines(),
                after.get("markdown", "").splitlines(),
                fromfile="修改前",
                tofile="修改后",
                lineterm="",
            )
        )
        ordinal = ordinals[(kind, uid)]
        ordinals[(kind, uid)] += 1
        key = kind + ":" + str(uid) + ":" + str(ordinal)
        changes.append(
            dict(
                key=key,
                kind=kind,
                risk=risk,
                question_uid=uid,
                title=title,
                before=before,
                after=after,
                diff=diff,
                details=details or {},
            )
        )
        if risk == "confirm":
            decision = anomaly(
                "change:" + key,
                kind,
                dict(
                    question_uid=uid, title=title, before=before, after=after, diff=diff
                ),
            )
            if decision.get("action") == "deleted" and q:
                q["active"] = False

    old_questions = {q["id"]: q for q in base["questions"]}
    for q in payload["questions"]:
        old = old_questions.get(q["id"])
        if not old:
            change("question_added", q, {}, excerpt(q))
        else:
            if q["q"] != old["q"]:
                change("title_changed", q, dict(title=old["q"]), dict(title=q["q"]))
            if q["f"] != old["f"]:
                change(
                    "frequency_changed",
                    q,
                    dict(frequency=old["f"]),
                    dict(frequency=q["f"]),
                )
            if set(q["topics"]) != set(old["topics"]):
                change(
                    "resume_changed",
                    q,
                    dict(topics=old["topics"]),
                    dict(topics=q["topics"]),
                )
            if q["active"] != old.get("active", True):
                change(
                    "question_retired" if not q["active"] else "question_restored",
                    q,
                    dict(active=old.get("active", True)),
                    dict(active=q["active"]),
                )
        remaining = deepcopy(old["sources"]) if old else []
        for s in q["sources"]:
            before = next((p for p in remaining if p["raw"] == s["raw"]), None)
            if before is None:
                before = next(
                    (p for p in remaining if p["document_uid"] == s["document_uid"]),
                    None,
                )
            if before:
                remaining.remove(before)
            if s["verification"] == "snapshot_only":
                if before and before.get("verification") != "snapshot_only":
                    change("source_missing", q, before, s, "warning")
                continue
            if not before:
                change("source_added", q, {}, s)
                if s["markdown"]:
                    change("answer_added", q, {}, s)
            else:
                if before.get("verification") == "snapshot_only":
                    change("source_restored", q, before, s)
                if before["file"] != s["file"]:
                    change("file_moved", q, before, s)
                if before["section"] != s["section"]:
                    change("section_moved", q, before, s)
                if before["line"] != s["line"] or before["end"] != s["end"]:
                    change("line_moved", q, before, s)
                if before["markdown"] != s["markdown"]:
                    kind = (
                        "answer_added"
                        if not before["markdown"]
                        else "answer_removed"
                        if not s["markdown"]
                        else "answer_changed"
                    )
                    change(
                        kind,
                        q,
                        before,
                        s,
                        "confirm" if kind == "answer_removed" else "safe",
                    )
            if not s["markdown"] and (not before or before["markdown"]):
                change(
                    "link_only" if s["kind"] == "link" else "answer_missing",
                    q,
                    before or {},
                    s,
                    "warning",
                )
    old_topics = {t["id"]: t for t in base["topics"]}
    for t in payload["topics"]:
        old = old_topics.get(t["id"], {})
        for field, kind in [
            ("projects", "project_changed"),
            ("prerequisites", "resume_definition_changed"),
            ("evidence", "resume_definition_changed"),
            ("name", "resume_definition_changed"),
            ("category", "resume_definition_changed"),
            ("relation", "resume_definition_changed"),
            ("gap", "resume_definition_changed"),
            ("status", "coverage_changed"),
            ("partial", "coverage_changed"),
        ]:
            if t.get(field) != old.get(field):
                change(
                    kind,
                    None,
                    {field: old.get(field)},
                    {field: t.get(field)},
                    details=dict(topic=t["id"]),
                )
    for code, old in old_topics.items():
        if code not in {t["id"] for t in payload["topics"]}:
            change(
                "resume_definition_changed",
                None,
                dict(topic=old),
                dict(topic=None),
                details=dict(topic=code),
            )
    # Split/merge lineage is observable from permanent questions moving between
    # documents. Acknowledge it separately from individual safe source moves.
    transfers = defaultdict(set)
    retained = set()
    files_by_id = {f["id"]: f for f in manifest}
    for q in payload["questions"]:
        old = old_questions.get(q["id"])
        if not old:
            continue
        a = {s["document_uid"] for s in old["sources"]}
        b = {
            s["document_uid"]
            for s in q["sources"]
            if s["verification"] == "current_source"
        }
        retained.update(a & b)
        for origin in a - b:
            transfers[origin].update(b - a)
    for origin, targets in transfers.items():
        if origin in retained:
            targets.add(origin)
        structural = files_by_id.get(origin, {}).get("change") == "removed" or any(
            files_by_id.get(t, {}).get("change") == "added"
            for t in targets
            if t != origin
        )
        if len(targets) > 1 and structural:
            anomaly(
                "split:" + origin,
                "file_split",
                dict(source_document_id=origin, target_document_ids=sorted(targets)),
            )
    reverse = defaultdict(set)
    for origin, targets in transfers.items():
        for target in targets:
            reverse[target].add(origin)
    for target, origins in reverse.items():
        if target in retained:
            origins.add(target)
        structural = files_by_id.get(target, {}).get("change") == "added" or any(
            files_by_id.get(o, {}).get("change") == "removed"
            for o in origins
            if o != target
        )
        if len(origins) > 1 and structural:
            anomaly(
                "merge:" + target,
                "file_merged",
                dict(source_document_ids=sorted(origins), target_document_id=target),
            )
    report = statistics(payload)
    before = statistics(rebuild(base))
    counts = Counter(c["kind"] for c in changes)
    unresolved = [a for a in anomalies if a["blocking"] and not a["resolved"]]
    if len(questions) > max(100, len(old_questions) * 3) or not questions:
        anomaly(
            "statistics",
            "statistics_invalid",
            dict(message="题目数量明显异常，禁止发布"),
        )
        unresolved = [a for a in anomalies if a["blocking"] and not a["resolved"]]
    summary = dict(
        scannedFiles=sum(f.get("configured", True) for f in manifest),
        changedFiles=sum(f["change"] != "unchanged" for f in manifest),
        newQuestions=counts["question_added"],
        modifiedQuestions=len(
            {c["question_uid"] for c in changes if c["question_uid"] in old_questions}
        ),
        answersAdded=counts["answer_added"],
        answersChanged=counts["answer_changed"],
        answersRemoved=counts["answer_removed"],
        sourcesMoved=len(
            {
                (
                    c["question_uid"],
                    c["after"].get("document_uid"),
                    c["after"].get("line"),
                )
                for c in changes
                if c["kind"] in ("line_moved", "section_moved", "file_moved")
            }
        ),
        unlocated=report["unlocatedCount"],
        ambiguities=sum(
            a["kind"] in ("title_matching", "multiple_locations", "identity_conflict")
            and not a["resolved"]
            for a in anomalies
        ),
        resumeChanges=counts["resume_changed"]
        + counts["project_changed"]
        + counts["resume_definition_changed"],
        before=dict(
            zeroTopics=len(before["zeroTopics"]),
            partialTopics=len(before["partialTopics"]),
            missingAnswers=before["missingAnswers"],
            unlocated=before["unlocatedCount"],
            linkOnly=before["linkOnly"],
            questions=before["allQuestions"],
        ),
        after=dict(
            zeroTopics=len(report["zeroTopics"]),
            partialTopics=len(report["partialTopics"]),
            missingAnswers=report["missingAnswers"],
            unlocated=report["unlocatedCount"],
            linkOnly=report["linkOnly"],
            questions=report["allQuestions"],
        ),
        safeUpdates=sum(c["risk"] == "safe" for c in changes),
        confirmations=len(unresolved),
        warnings=sum(not a["blocking"] for a in anomalies),
        canPublish=not unresolved,
    )
    unresolved_ids = set()
    for item in unresolved:
        details = item["details"]
        if details.get("old_question"):
            unresolved_ids.add(details["old_question"]["question_uid"])
        unresolved_ids.update(
            q["question_uid"] for q in details.get("old_questions", [])
        )
    for q in payload["questions"]:
        if q["id"] in unresolved_ids:
            q["state"] = "pending_resolution"
    fingerprint = dict(
        payload=payload,
        manifest=[
            {
                k: f.get(k)
                for k in (
                    "id",
                    "path",
                    "sha256",
                    "exists",
                    "aliases",
                    "content_version",
                )
            }
            for f in manifest
        ],
    )
    version = sha(json.dumps(fingerprint, ensure_ascii=False, sort_keys=True))[:24]
    report["version"] = version
    return dict(
        payload=payload,
        report=report,
        summary=summary,
        changes=changes,
        anomalies=anomalies,
        version=version,
    )
