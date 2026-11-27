"""Parse captured, allowlisted text using isolated instances of the legacy parser.

No parser path can reach the filesystem: FrozenRoot only exposes the scan's bytes.
The original parser and frequency-rule files are trusted application code, unchanged.
"""

import re
import sys
import uuid
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from types import ModuleType

from backend.config import ROOT
from backend.sync.config import SyncError, sha
from backend.sync.identity import PARSER_VERSION, canonical


class FrozenFile:
    def __init__(self, root, name):
        self.root, self.name = root, str(name).replace("\\", "/")

    def __str__(self):
        return self.name

    def exists(self):
        return self.name in self.root.texts

    def read_text(self, **_):
        if not self.exists():
            raise FileNotFoundError("原文未登记或文件缺失：" + self.name)
        return self.root.texts[self.name]


class FrozenRoot:
    def __init__(self, manifest):
        self.texts = {f["path"]: f["text"] for f in manifest if f["exists"]}

    def __truediv__(self, name):
        return FrozenFile(self, name)


def isolated_parser(manifest):
    folder = ROOT.parent
    frequency = ModuleType("_sync_frequency_" + uuid.uuid4().hex)
    frequency.__file__ = str(folder / "frequency_rules.py")
    exec(
        compile(
            (folder / "frequency_rules.py").read_text(encoding="utf-8"),
            frequency.__file__,
            "exec",
        ),
        frequency.__dict__,
    )
    frozen = FrozenRoot(manifest)
    frequency.read = lambda path: (frozen / str(path)).read_text().splitlines()
    parser = ModuleType("_sync_parser_" + uuid.uuid4().hex)
    parser.__file__ = str(folder / "build_bank.py")
    code = (
        (folder / "build_bank.py")
        .read_text(encoding="utf-8")
        .replace(
            "from frequency_rules import ", f"from {frequency.__name__} import ", 1
        )
    )
    sys.modules[frequency.__name__] = frequency
    try:
        exec(compile(code, parser.__file__, "exec"), parser.__dict__)
    finally:
        sys.modules.pop(frequency.__name__, None)
    parser.BASE = frozen
    index = next((f["path"] for f in manifest if f["role"] == "resume_index"), "")
    resume = next((f["path"] for f in manifest if f["role"] == "resume"), "")
    parser.INDEX, parser.RESUME = frozen / index, frozen / resume
    aliases = defaultdict(list)
    for f in manifest:
        for name in f.get("aliases", []):
            aliases[name].append(f["path"])
    historical = dict(parser.SOURCE_ALIASES)

    def resolve(name):
        name = name.replace("\\", "/").strip()
        # Even unknown index references cannot read a real filesystem path.
        if ".." in Path(name).parts or ":" in name or Path(name).is_absolute():
            raise SyncError("简历索引包含越界路径：" + name)
        if (frozen / name).exists():
            return name
        options = aliases.get(name, [])
        if len(options) == 1:
            return options[0]
        if historical.get(name) in options:
            return historical[name]
        return name

    parser.normfile = resolve
    return parser


def questionish(title, module, level):
    text = title.strip()
    return bool(
        re.search(r"[?？]\s*$", text)
        or (
            module in ("java", "db", "cs", "arch")
            and level == 3
            and re.match(r"\d+(?:\.\d+){2}", text)
        )
        or (
            module in ("agent", "rag", "toolcall", "llm", "langchain")
            and level <= 2
            and re.match(r"\d+\.\s+", text)
        )
        or (module == "algo" and re.search(r"https?://leetcode\.cn/problems/", text))
        or (module == "tool" and level == 2)
    )


def extract_source(doc, pos, boundaries):
    source = doc.extract(pos, boundaries)
    if pos not in doc.headings and re.match(
        r"^\s*(?:[-*+]|\d+\.)\s+\[.+\]\(https?://", doc.lines[pos]
    ):
        # An explicitly authored answer below a list question belongs to that
        # question. Next registered questions and module headings remain bounds.
        limits = sorted(
            set(boundaries)
            | {p for p, (level, _) in doc.headings.items() if level <= 2}
        )
        doc.headings[pos] = (0, "")
        try:
            source = doc.extract(pos, limits)
        finally:
            del doc.headings[pos]
    return source


def frequency_reader(manifest):
    """Rate each source from its own captured evidence, never the old aggregate."""
    parser = isolated_parser(manifest)
    maps = {}

    def read(entry, raw):
        if not entry:
            return "unrated"
        module = entry["module"]
        first = raw.splitlines()[0] if raw else ""
        heading = re.match(r"^\s*(#{1,6})\s+(.+)", first)
        title = parser.plain(first)
        path = entry.get("frequency_file")
        if path:
            path = parser.normfile(path)
            backend = module in ("java", "db", "cs", "arch")
            map_key = (path, backend)
            if map_key not in maps:
                if not (parser.BASE / path).exists():
                    raise SyncError("频率依据文件缺失：" + path)
                maps[map_key] = (
                    parser.back_freqmap(path) if backend else parser.ai_freqmap(path)
                )
            number = re.match(r"\d+(?:\.\d+)*", title)
            if number:
                return (
                    parser.back_match_freq(maps[map_key], number[0])
                    if backend
                    else maps[map_key].get(int(number[0].split(".")[0]))
                ) or "unrated"
        if module == "algo":
            stars = re.search(r"\)\s*(⭐+)", first)
            if stars:
                return {1: "low", 2: "mid", 3: "high"}[min(3, len(stars[1]))]
        if heading:
            level = len(heading[1])
            if (module == "tool" and level == 2) or (
                module == "agentarch"
                and (level == 4 or (level == 3 and re.match(r"\d+\.", title)))
            ):
                return "high"
        return "unrated"

    return read


def parse(manifest, base, previous_manifest):
    for f in manifest:
        if (
            f.get("required")
            and f["role"] in ("frequency", "resume_index", "resume")
            and not f["exists"]
        ):
            raise SyncError("必要解析依据文件缺失：" + f["path"])
    parser = isolated_parser(manifest)
    source_frequency = frequency_reader(manifest)
    old_frequency = frequency_reader(previous_manifest)
    entries = {f["path"]: f for f in manifest}
    previous = {f["id"]: f for f in previous_manifest}
    priority = {"unrated": 0, "low": 1, "mid": 2, "high": 3}
    frequency_before = {}
    for q in base["questions"]:
        try:
            ratings = [
                old_frequency(previous.get(s["document_uid"]), s["raw"])
                for s in q["sources"]
                if s.get("verification") != "snapshot_only"
            ]
            frequency_before[q["id"]] = max(
                ratings, key=lambda f: priority[f], default="unrated"
            )
        except SyncError:
            # A legacy baseline may lack the old frequency document bytes.
            frequency_before[q["id"]] = q["f"]
    docs = {
        f["path"]: parser.Document(f["path"])
        for f in manifest
        if f["exists"] and f["role"] == "questions"
    }
    known = defaultdict(set)
    for q in base["questions"]:
        for text in [q["q"], *[a["text"] for a in q.get("aliases", [])]]:
            known[canonical(text)].add(q["id"])
    # The resume index is independently validated, never inferred from keywords.
    index = None
    if parser.INDEX.exists():
        categories, topics, rows, declared = parser.parse_index()
        if not topics or any("refs" not in t for t in topics.values()):
            raise SyncError("简历索引结构不完整")
        row_map = {
            (file, line): row for row in rows for file, line, _ in row["sources"]
        }
        links = {}
        for code, t in topics.items():
            titles = []
            for key in t.pop("refs"):
                if key not in row_map:
                    raise SyncError(f"{code}：索引关联未出现在原题表中")
                titles.append(row_map[key]["q"])
            if len(set(map(canonical, titles))) != t["declared"]:
                raise SyncError(f"{code}：索引声明数量与关联题目不一致")
            links[code] = titles
        actual = dict(
            topics=len(topics),
            questions=len({canonical(r["q"]) for r in rows}),
            sources=sum(len(r["sources"]) for r in rows),
        )
        if any(actual[k] != n for k, n in declared.items() if k in actual):
            raise SyncError("简历索引总计与原题表不一致")
        try:
            parser.project_links(topics)
            for topic in topics.values():
                for evidence in topic["projects"]:
                    evidence["file"] = parser.normfile(evidence["file"])
        except (KeyError, StopIteration) as error:
            raise SyncError(
                "简历项目证据或知识点结构与已审核映射不一致，请修正索引/依据后重新扫描"
            ) from error
        index = dict(topics=list(topics.values()), links=links, categories=categories)
        for row in rows:
            known[canonical(row["q"])]  # also select newly indexed questions
            for file, _, _ in row["sources"]:
                registered = file in entries or any(
                    file in f.get("aliases", []) for f in manifest
                )
                if not registered:
                    raise SyncError("索引引用了未登记文件：" + file)
    selected = {}
    for file, doc in docs.items():
        entry = entries[file]
        prior = previous.get(entry["id"], {})
        frequency_changed = bool(
            entry.get("frequency_file")
            and any(
                f["path"] == parser.normfile(entry["frequency_file"])
                and f.get("change") not in ("unchanged", None)
                for f in manifest
            )
        )
        if prior.get("sha256") == entry["sha256"] and not frequency_changed:
            # Preserve verified positions in untouched files. Incidental links in
            # answers must not be rediscovered as new question sources.
            for q in base["questions"]:
                for s in q["sources"]:
                    if (
                        s["document_uid"] == entry["id"]
                        and s.get("verification") != "snapshot_only"
                    ):
                        source = deepcopy(s)
                        source["file"] = file
                        source["module"] = entry["module"]
                        selected[file, s["line"] - 1] = dict(
                            title=q["q"],
                            canonical_text=canonical(q["q"]),
                            module=entry["module"],
                            frequency=source_frequency(entry, s["raw"]),
                            reason="unchanged_source",
                            known_question_uid=q["id"],
                            source_override=source,
                        )
            continue
        old_text = previous.get(entry["id"], {}).get("text", "")
        old_doc = None
        if old_text:
            # Previous frozen document supplies old headings; no disk access.
            past = dict(entry, text=old_text, exists=True)
            old_doc = isolated_parser([past]).Document(file)
        old_titles = (
            {canonical(t) for _, t in old_doc.headings.values()} if old_doc else set()
        )
        known_first_lines = {
            s["raw"].splitlines()[0]
            for q in base["questions"]
            for s in q["sources"]
            if s["document_uid"] == entry["id"] and s["raw"]
        }
        candidates = {}
        for pos, raw in enumerate(doc.lines):
            if pos in doc.in_code:
                continue
            fragments = [
                raw,
                *re.findall(r"\*\*(.*?)\*\*", raw),
                *re.findall(r"\[(.+?)\]\(https?://[^)]*\)", raw),
            ]
            matches = [t for t in fragments if canonical(t) in known]
            structural = pos in doc.headings or bool(
                re.match(r"^\s*(?:[-*+]\s+|\d+\.\s+|\|)", raw)
            )
            if matches and (structural or raw in known_first_lines):
                # A heading wins over incidental bold repetition in answer prose.
                candidates[pos] = (parser.plain(matches[-1]), "exact")
        # Incidental bold in an answer must not turn into an extra source when a
        # verified heading with the same canonical question exists in that file.
        heading_keys = {
            canonical(t) for pos, (t, _) in candidates.items() if pos in doc.headings
        }
        candidates = {
            p: v
            for p, v in candidates.items()
            if p in doc.headings
            or doc.lines[p] in known_first_lines
            or canonical(v[0]) not in heading_keys
        }
        anchors = [
            p for p, (_, title) in doc.headings.items() if canonical(title) in known
        ]

        def inside_question(position):
            prior = [p for p in anchors if p < position]
            if not prior:
                return False
            anchor = max(prior)
            level = doc.headings[anchor][0]
            return not any(
                anchor < p < position and hlevel <= level
                for p, (hlevel, _) in doc.headings.items()
            )

        candidates = {
            p: v
            for p, v in candidates.items()
            if p in doc.headings
            or doc.lines[p] in known_first_lines
            or not inside_question(p)
        }
        for pos, (level, title) in doc.headings.items():
            key = canonical(title)
            newly_written = key not in old_titles
            if questionish(title, entry["module"], level) and newly_written:
                candidates.setdefault(pos, (parser.plain(title), "new_heading"))
        # Root-level problem lists are questions. Links nested in an existing
        # answer are related references and must not acquire that answer.
        for pos, raw in enumerate(doc.lines):
            if pos in doc.in_code:
                continue
            m = re.match(
                r"^\s*(?:[-*+]|\d+\.)\s*\[(.+?)\]\((https?://[^)]*)\)\s*(⭐*)", raw
            )
            if (
                m
                and entry["module"] == "algo"
                and "leetcode.cn/problems/" in m[2]
                and re.match(r"\d+\.", m[1])
                and not inside_question(pos)
            ):
                candidates.setdefault(pos, (m[1], "algorithm_link"))
        for pos, (title, reason) in candidates.items():
            selected[file, pos] = dict(
                title=title,
                canonical_text=canonical(title),
                module=entry["module"],
                frequency=source_frequency(entry, doc.lines[pos]),
                reason=reason,
            )
    candidates = []
    for (file, pos), record in selected.items():
        doc, entry = docs[file], entries[file]
        boundaries = sorted(p for f, p in selected if f == file)
        source = deepcopy(record.pop("source_override", None)) or extract_source(
            doc, pos, boundaries
        )
        source.update(
            document_uid=entry["id"],
            module=entry["module"],
            verification="current_source",
            parser_version=PARSER_VERSION,
            source_content_hash=sha(source["raw"]),
            chunk_content_hash=sha(source["markdown"]),
            context_fingerprint=sha(source["markdown"][:1000]),
        )
        cid = (
            "candidate-"
            + sha(entry["id"] + ":" + str(pos) + ":" + record["canonical_text"])[:24]
        )
        candidates.append(dict(record, id=cid, source=source))
    return dict(
        candidates=candidates,
        index=index,
        parser_version=PARSER_VERSION,
        frequency_before=frequency_before,
    )
