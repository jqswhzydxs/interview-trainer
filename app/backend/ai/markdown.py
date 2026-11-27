"""Local structure owns lines, table cells, links and code. No filesystem access."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.ai.schemas import Item
from backend.sync.config import sha

LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)(?:\s+[^)]*)?\)")
URL = re.compile(r"https?://[^\s<>\]\)\"']+")
TEXT_FIELDS = (
    "title",
    "scenario",
    "answer",
    "approach",
    "complexity",
    "project_name",
    "module",
    "notes",
    "problem_number",
)
URL_FIELDS = ("problem_url", "solution_url", "video_url")
GENERATABLE = {"answer", "approach", "complexity", "scenario", "notes"}
ROOTS = {"knowledge": "八股题", "project_scenario": "项目场景题", "algorithm": "算法题"}


def safe_url(value):
    try:
        p = urlsplit(value)
        p.port  # Reject malformed ports as well as unsafe schemes/credentials.
        return bool(
            p.scheme in ("http", "https")
            and p.hostname
            and not p.username
            and not p.password
            and not any(ord(c) < 33 for c in value)
            and "\\" not in value
        )
    except ValueError:
        return False


def normalized_url(value):
    if not value or not safe_url(value):
        return ""
    p = urlsplit(value)
    # Preserve semantic query parameters on arbitrary problem sites.
    query = [
        (k, v)
        for k, v in parse_qsl(p.query)
        if not k.lower().startswith("utm_")
        and k.lower() not in {"ref", "source", "from", "spm", "fbclid", "gclid"}
    ]
    return urlunsplit(
        (
            p.scheme.lower(),
            p.netloc.lower(),
            p.path.rstrip("/"),
            urlencode(sorted(query)),
            "",
        )
    )


def cells(line):
    values, value, ticks, escaped = [], "", False, False
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") else body
    for char in body:
        if char == "|" and not escaped and not ticks:
            values.append(value.strip())
            value = ""
        else:
            value += char
            if char == "`" and not escaped:
                ticks = not ticks
        escaped = char == "\\" and not escaped
    values.append(value.strip())
    return values


class MarkdownDocument:
    def __init__(self, text):
        self.text, self.lines = text, text.splitlines()
        self.hash = sha(text)
        self.headings, self.blocks, self.lists, self.tables, self.seeds = (
            [],
            [],
            [],
            [],
            [],
        )
        self.sections = {}
        stack, fence, group, video = [], None, "", ""
        for n, line in enumerate(self.lines, 1):
            match = re.match(r"^\s*(`{3,}|~{3,})(.*)$", line)
            if fence:
                if (
                    match
                    and match[1][0] == fence[0]
                    and len(match[1]) >= fence[1]
                    and not match[2].strip()
                ):
                    self.blocks.append(
                        dict(
                            start=fence[2],
                            end=n,
                            language=fence[3],
                            content="\n".join(self.lines[fence[2] : n - 1]),
                        )
                    )
                    fence = None
                self.sections[n] = [h[1] for h in stack]
                continue
            if match:
                fence = (match[1][0], len(match[1]), n, match[2].strip() or "text")
                continue
            heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if heading:
                level, title = len(heading[1]), heading[2]
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, title))
                self.headings.append(dict(line=n, level=level, title=title))
                group, video = "", ""
            self.sections[n] = [h[1] for h in stack]
            if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", line):
                self.lists.append(n)
            if "|" not in line or not line.lstrip().startswith("|"):
                continue
            row = cells(line)
            if len(row) < 2 or all(re.fullmatch(r":?-{3,}:?", c) for c in row):
                continue
            self.tables.append(dict(line=n, cells=row))
            if row[0]:
                links = LINK.findall(row[0])
                group = links[0][0] if links else row[0].strip("* ")
                video = links[0][1] if links else ""
            # A table row is a problem only when its second column names a concrete problem.
            problem = next(
                (
                    (title, url)
                    for title, url in LINK.findall(row[1])
                    if re.search(r"^\s*\d+\s*[.、．]", title)
                    and re.fullmatch(r"/problems/[^/]+/?", urlsplit(url).path)
                ),
                None,
            )
            if not problem or not group:
                continue
            title, url = problem
            solution = LINK.findall(row[2]) if len(row) > 2 else []
            self.seeds.append(
                Item(
                    local_id="table-" + str(n),
                    type="algorithm",
                    title=title,
                    problem_number=re.match(r"\s*(\d+)", title)[1],
                    problem_url=url,
                    solution_url=solution[0][1] if solution else "",
                    video_url=video,
                    notes=row[3] if len(row) > 3 else "",
                    module=group,
                    directory_paths=[[ROOTS["algorithm"], group]],
                    source_start_line=n,
                    source_end_line=n,
                    source_excerpt=line,
                    confidence=1.0,
                    field_sources={"title": "source", "problem_url": "source"},
                ).model_dump()
            )

    def chunks(self, limit):
        import json

        if not self.lines:
            return []
        # Prefer whole sections and individual table rows. Never bisect a code block.
        inside_code = {
            n for b in self.blocks for n in range(b["start"] + 1, b["end"] + 1)
        }
        boundaries = sorted(
            {
                1,
                len(self.lines) + 1,
                *[h["line"] for h in self.headings],
                *[r["line"] for r in self.tables],
            }
            - inside_code
        )
        size = lambda start, end: len(
            json.dumps(self._chunk(start, end), ensure_ascii=False)
        )
        segments = []

        def split(start, end):
            if size(start, end) <= limit:
                segments.append((start, end))
                return
            options = [n for n in range(start + 1, end + 1) if n not in inside_code]
            if not options:
                raise ValueError(
                    "单行或完整代码块超过模型输入上限，请提高 LLM_MAX_INPUT_CHARS"
                )
            paragraphs = [
                n for n in options if not self.lines[n - 2].strip() or n in self.lists
            ]
            middle = min(
                paragraphs or options, key=lambda n: abs(n - (start + end) / 2)
            )
            split(start, middle - 1)
            split(middle, end)

        for start, stop in zip(boundaries, boundaries[1:]):
            split(start, stop - 1)
        result, start, end = [], segments[0][0], segments[0][1]
        for following_start, following_end in segments[1:]:
            if size(start, following_end) > limit:
                result.append(self._chunk(start, end))
                start = following_start
            end = following_end
        result.append(self._chunk(start, end))
        if len(result) > 500:
            raise ValueError("文档分块过多，请拆分文档或提高输入上限")
        return result

    def _chunk(self, start, end):
        return dict(
            start=start,
            end=end,
            sha256=self.hash,
            content="\n".join(
                f"{n}: {self.lines[n - 1]}" for n in range(start, end + 1)
            ),
            section=self.sections.get(start, []),
            headings=[h for h in self.headings if start <= h["line"] <= end],
            lists=[n for n in self.lists if start <= n <= end],
            code_blocks=[b for b in self.blocks if start <= b["start"] <= end],
            tables=[r for r in self.tables if start <= r["line"] <= end],
            seeds=[s for s in self.seeds if start <= s["source_start_line"] <= end],
        )


def verify(item, document, allow_generation=False, user_fields=()):
    """Derive provenance from evidence, never from the model's assertion."""
    data = Item.model_validate(
        {k: v for k, v in item.items() if k in Item.model_fields}
    ).model_dump()
    issues = []
    start, end = data["source_start_line"], data["source_end_line"]
    valid = 1 <= start <= end <= len(document.lines)
    raw = "\n".join(document.lines[start - 1 : end]) if valid else ""
    if not valid:
        issues.append("来源行号越界，必须修正")
    excerpt_matches = not data["source_excerpt"] or data["source_excerpt"] in raw
    if not raw or not excerpt_matches:
        issues.append("原文片段无法在来源范围定位，必须修正")
    if valid and excerpt_matches:
        data["source_excerpt"] = raw
    warnings = list(data["warnings"])
    sources = {}
    prior_sources = item.get("field_sources", {})
    for field in TEXT_FIELDS:
        value = data[field]
        if not value:
            sources[field] = "missing"
        elif field in user_fields or prior_sources.get(field) == "user_edited":
            sources[field] = "user_edited"
        elif value in raw:
            sources[field] = "source"
        elif field in GENERATABLE and allow_generation:
            sources[field] = "ai_generated"
            warnings.append(field + "：AI 生成，待审核")
        elif field in ("title", "module", "project_name"):
            sources[field] = "ai_generated"
            if field == "title":
                warnings.append("题干无法逐字验证，请人工核对")
        else:
            data[field] = ""
            sources[field] = "missing"
            warnings.append(field + "：无法验证原文，已清空")
    # A table's inherited video link is locally verified at its group row.
    seed = next((s for s in document.seeds if s["local_id"] == data["local_id"]), None)
    for field in URL_FIELDS:
        value = data[field]
        if value and not safe_url(value):
            issues.append(field + "：仅允许合法 http/https URL")
        verified = value in URL.findall(raw) or (seed and value == seed[field])
        if (
            value
            and not verified
            and field not in user_fields
            and prior_sources.get(field) != "user_edited"
        ):
            data[field] = ""
            warnings.append(field + "：URL 不在原文范围，已清空")
        sources[field] = (
            "missing"
            if not data[field]
            else "user_edited"
            if field in user_fields or prior_sources.get(field) == "user_edited"
            else "source"
        )
    codes = []
    for code in data["codes"]:
        if not code["content"]:
            code["source"] = "missing"
        elif (
            "codes" in user_fields
            or code["source"] == "user_edited"
            and "codes" in prior_sources
        ):
            code["source"] = "user_edited"
        elif any(
            b["content"].rstrip("\n") == code["content"].rstrip("\n")
            and b["language"].casefold() == code["language"].casefold()
            and start <= b["start"] <= b["end"] <= end
            for b in document.blocks
        ):
            code["source"] = "source"
        elif allow_generation:
            code["source"] = "ai_generated"
            warnings.append("代码：AI 生成，待审核")
        else:
            warnings.append("代码无法在原文代码块验证，已清空")
            continue
        codes.append(code)
    data["codes"] = codes
    sources["codes"] = (
        "user_edited"
        if "codes" in user_fields
        else "source"
        if codes and all(c["source"] == "source" for c in codes)
        else "ai_generated"
        if codes
        else "missing"
    )
    paths = data["directory_paths"]
    if not paths or any(
        not 1 <= len(p) <= 6 or any(not n.strip() or len(n) > 200 for n in p)
        for p in paths
    ):
        issues.append("目录路径必须包含 1–6 个有效节点")
    data["directory_paths"] = [
        [ROOTS[data["type"]], *p] if p and p[0] != ROOTS[data["type"]] else p
        for p in paths
    ]
    sources["directory_paths"] = (
        "user_edited"
        if "directory_paths" in user_fields
        or prior_sources.get("directory_paths") == "user_edited"
        else "ai_generated"
    )
    data["field_sources"] = sources
    data["warnings"] = list(dict.fromkeys(warnings))[:100]
    data["issues"] = issues
    data["source_section_path"] = document.sections.get(start, [])
    data["needs_review"] = True
    return data
