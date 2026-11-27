"""Export a source-comparison checklist without publishing a bank or changing notes."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import ROOT
from backend.review.calendar import today
from importer.build import prepare
from importer.legacy import parser as old

KEYWORDS = {
    "C13": r"进度查询|进度持久化|终态回写",
    "S08": r"MyBatis\s*插件|动态表名|DynamicTableName|StatementHandler",
    "D09": r"\bSQL\s+Server\b|\bT-SQL\b",
    "D10": r"\bEAV\b|实体[—－\- ]*属性[—－\- ]*值",
    "D11": r"批量写入|批次大小|先校验后替换|分批事务",
    "R05": r"调用级缓存|请求级缓存|request.?scope",
    "U01": r"Spring\s*Security|SecurityFilterChain|FilterChainProxy",
    "U03": r"\bQuartz\b|\bMisfire\b",
    "U04": r"Spring\s*Cloud.{0,12}Gateway",
    "P02": r"ProcessBuilder|Runtime\.exec|\bsubprocess\b|\bMATLAB\b",
    "A01": r"Spring\s*AI",
    "A02": r"OpenAI\s*兼容|兼容\s*OpenAI|base_url",
    "A04": r"Prompt\s*版本|Prompt.{0,8}版本管理|提示词版本|prompt_version",
    "G03": r"\bChroma(?:DB)?\b",
    "G04": r"\bFTS5\b",
    "G06": r"\bRRF\b|Reciprocal Rank Fusion",
    "T02": r"\bSQLite\b",
    "B06": r"指标.{0,12}(?:聚合|评分|计分)|(?:聚合|计分|评分).{0,12}指标",
    "C09": r"@Async|ThreadPoolTaskExecutor",
    "P01": r"Python和Java|Python.{0,12}异常|Python.{0,12}异步",
    "A05": r"Pydantic|JSON\s*Schema|JsonOutputParser|StructuredOutputParser",
    "G08": r"源码引用|文件.{0,8}行号|版本一致性",
}

SEARCH_WORDS = {
    "C13": "任务进度、取消状态、完成回写、终态竞争",
    "S08": "MyBatis 插件、Interceptor、动态表名、SQL 改写",
    "D09": "SQL Server、T-SQL",
    "D10": "EAV、实体 属性 值模型",
    "D11": "批量写入、批次大小、分批事务、先校验后替换",
    "R05": "调用级缓存、请求级缓存、作用域与清理",
    "U01": "Spring Security、SecurityFilterChain、过滤器链",
    "U03": "Quartz、Job、Trigger、Misfire",
    "U04": "Spring Cloud Gateway、路由、过滤链",
    "P02": "ProcessBuilder、Runtime.exec、subprocess、MATLAB、标准流",
    "A01": "Spring AI",
    "A02": "OpenAI 兼容、base_url、供应商参数适配",
    "A04": "Prompt 版本、模板版本、版本绑定、回滚",
    "G03": "Chroma、ChromaDB",
    "G04": "FTS5、虚拟表、全文索引",
    "G06": "RRF、互倒排名融合、Reciprocal Rank Fusion",
    "T02": "SQLite、WAL、事务、检查点后端",
    "B06": "指标聚合、计分方式、评分报告计算",
    "C09": "@Async、ThreadPoolTaskExecutor",
    "P01": "Python 集合、异常、异步、subprocess",
    "A05": "结构化输出解析器、JSON Schema、Pydantic、业务校验",
    "G08": "源码文件与行号绑定、源码版本一致性、引用校验",
}


def source_link(file: str, line: int | None = None, label: str | None = None) -> str:
    path = old.BASE / file
    target = path.resolve().as_posix() + (f":{line}" if line else "")
    text = label or file + (f":{line}" if line else "")
    return f"[{text}](<{target}>)"


def clean(text: str) -> str:
    return old.plain(text).replace("|", "\\|").replace("\n", " ")


def problem_slugs(text: str) -> set[str]:
    return set(re.findall(r"https?://leetcode\.cn/problems/([^/?#)\s]+)", text))


def main():
    payload, report = prepare()
    questions = {q["id"]: q for q in payload["questions"]}
    topics = {t["id"]: t for t in payload["topics"]}
    missing = sorted(
        (q for q in questions.values() if not any(s["markdown"] for s in q["sources"])),
        key=lambda q: (q["sources"][0]["file"], q["sources"][0]["line"], q["id"]),
    )
    source_files = sorted({s["file"] for q in questions.values() for s in q["sources"]})
    documents = {file: old.Document(file) for file in source_files}
    before = {
        file: hashlib.sha256((old.BASE / file).read_bytes()).hexdigest()
        for file in source_files
    }
    index_lines = old.INDEX.read_text(encoding="utf-8").splitlines()

    # Only a question's heading URL establishes the candidate match. URLs inside an
    # answer may be prerequisites or related problems and cannot establish identity.
    algorithm_sections = []
    for path in sorted((old.BASE / "算法").rglob("*.md")):
        file = path.relative_to(old.BASE).as_posix()
        doc = documents.get(file) or old.Document(file)
        for position, (_, title) in doc.headings.items():
            slugs = problem_slugs(doc.lines[position])
            if not slugs:
                continue
            source = doc.extract(position, [])
            if source["markdown"]:
                algorithm_sections.append(
                    dict(
                        file=file,
                        line=position + 1,
                        end=source["end"],
                        title=old.plain(title),
                        problemSlugs=sorted(slugs),
                        hasCode="```" in source["markdown"],
                        excerpt=source["markdown"][:400],
                    )
                )
    candidates = {}
    for q in missing:
        slugs = set().union(
            *(problem_slugs(s["raw"].splitlines()[0]) for s in q["sources"])
        )
        found = [s for s in algorithm_sections if slugs.intersection(s["problemSlugs"])]
        if found:
            candidates[q["id"]] = found

    def topic_record(code):
        topic = topics[code]
        coverage = [
            i + 1
            for i, line in enumerate(index_lines)
            if re.match(r"- \*\*" + code + r" .*?：\d+ 题\*\*", line)
        ]
        gap_lines = [
            i + 1
            for i, line in enumerate(index_lines)
            if re.match(r"- \*\*" + code + r" .*?\*\*：", line)
            and i + 1 not in coverage
        ]
        hits = []
        for file, doc in documents.items():
            file_hits = []
            for i, line in enumerate(doc.lines):
                if re.search(KEYWORDS[code], line, re.I):
                    file_hits.append(dict(file=file, line=i + 1, text=line))
            # Keep a few useful locations from different files. Hits are navigation
            # aids, not assertions that the source is a dedicated interview question.
            file_hits.sort(
                key=lambda h: (not h["text"].lstrip().startswith("#"), h["line"])
            )
            hits.extend(file_hits[:3])
        return dict(
            topic,
            coverageLines=coverage,
            gapLines=gap_lines,
            searchWords=SEARCH_WORDS[code],
            keywordLocations=hits[:8],
        )

    zeros = [topic_record(code) for code in report["zeroTopics"]]
    partials = [topic_record(code) for code in report["partialTopics"]]
    by_reason = Counter()
    for q in missing:
        if all(s["kind"] == "link" for s in q["sources"]):
            by_reason["link_only"] += 1
        elif any("插图" in s["missing"] for s in q["sources"]):
            by_reason["image_only"] += 1
        else:
            by_reason["no_separate_body"] += 1

    special = {
        "q-8ac3350db2c43816ea8f": dict(
            explanation="旧独立题干已不在当前文件中。当前 1.2.4 与 1.2.5 仍有类型转换内容，是否视为题目合并或改题名，请人工比对。",
            currentLocations=[
                dict(file="07-01 后端-Java面试题1.md", line=158),
                dict(file="07-01 后端-Java面试题1.md", line=165),
            ],
        ),
        "q-c46f09437988c6cde609": dict(
            explanation="旧设问行已不在当前文件中，但旧快照的答案正文仍完整出现在当前 final 章节。无法定位的是题干，不是这段答案正文。",
            currentLocations=[dict(file="07-01 后端-Java面试题1.md", line=653)],
        ),
    }
    string_q = questions["q-c46f09437988c6cde609"]
    current_java = documents["07-01 后端-Java面试题1.md"].lines
    assert string_q["sources"][0]["markdown"] == "\n".join(current_java[652:655])
    assert len(missing) == report["missingAnswers"]
    assert len(zeros) == len(report["zeroTopics"])
    assert len(partials) == len(report["partialTopics"])
    assert not set(special).intersection(q["id"] for q in missing)

    lines = [
        "# 面试笔记数据缺口核对清单",
        "",
        f"核对日期：{today()}。题库版本：`{report['version']}`。原文路径均可点击跳转到当前文件行号。",
        "",
        "当前统计反映的是题库已关联来源中的文字答案覆盖情况，并不等于整份原始笔记中没有答案。知识点缺少专属原题、部分覆盖、题目未关联到文字答案、题干无法定位是不同的问题，不能把数量直接相加。",
        "",
        "| 项目 | 当前数量 | 核对重点 |",
        "|---|---:|---|",
        f"| 无专属原题知识点 | {len(zeros)} | 核实是否存在独立原题，还是只在答案、代码或示例中提到 |",
        f"| 部分覆盖知识点 | {len(partials)} | 已有关联原题与尚未覆盖的具体内容分别核对 |",
        f"| 题库已关联来源无独立文字答案 | {len(missing)} | {by_reason['link_only']} 道仅链接、{by_reason['image_only']} 道仅插图、{by_reason['no_separate_body']} 道章标题无独立正文 |",
        f"| 上述仅链接题中有其他正文候选 | {len(candidates)} | 按同一 LeetCode 题目链接，在算法笔记标题下找到正文或代码，暂未自动绑定 |",
        f"| 题干无法重新定位 | {len(report['unlocated'])} | 有旧快照答案，不属于上述无文字答案的题目 |",
        "",
        "## 两道 Java 题的旧快照与当前原文",
        "",
        "旧快照行号只作为历史记录，不应拿来直接绑定当前文件。下面提供当前可比对位置，并保留旧原文供逐字比较。",
        "",
    ]
    for anomaly in report["unlocated"]:
        q = questions[anomaly["question_id"]]
        detail = special[q["id"]]
        s = q["sources"][0]
        lines += [
            f"### {clean(q['q'])}",
            "",
            detail["explanation"],
            "",
            f"- 旧快照位置：`{s['file']}` 第 {s['line']} 至 {s['end']} 行。",
            "- 当前比对入口："
            + "；".join(
                source_link(x["file"], x["line"]) for x in detail["currentLocations"]
            )
            + "。",
            "- [ ] 确认题目是否已删除、改题名，或并入其他题目。",
            "",
            "旧快照原文：",
            "",
            "~~~~markdown",
            s["raw"].rstrip(),
            "~~~~",
            "",
        ]

    lines += [
        "## 无专属原题的知识点",
        "",
        "以下“无专属原题”沿用简历索引的归类标准。关键词命中只说明某段正文、标题或代码含有相关词，不自动认定为独立原题。无关键词命中也不排除同义表达；可按检索词人工扩大搜索。",
        "",
    ]

    def append_topic(topic, include_existing=False):
        nonlocal lines
        code = topic["id"]
        gap_line = (topic["gapLines"] or [topic["indexLine"]])[0]
        lines.extend(
            [
                f"### {code} {topic['name']}",
                "",
                "- 涉及项目："
                + "、".join(sorted({p["name"] for p in topic["projects"]}))
                + "。",
                "- 简历依据：" + topic["evidence"],
                "- 索引位置："
                + source_link(
                    "项目学习/简历相关八股原题索引.md", topic["indexLine"], "知识点定义"
                )
                + "；"
                + source_link(
                    "项目学习/简历相关八股原题索引.md", gap_line, "原缺口说明"
                )
                + "。",
                "- 原缺口说明（其中行号为索引历史记录）：" + topic.get("gap", ""),
                "- 建议搜索：" + topic["searchWords"] + "。",
            ]
        )
        if topic["prerequisites"]:
            lines.append(
                "- 已有前置知识："
                + "；".join(
                    code + " " + topics[code]["name"] for code in topic["prerequisites"]
                )
                + "。这些不计为本项专属题。"
            )
        if topic["keywordLocations"]:
            lines += ["- 当前关键词比对入口："]
            for hit in topic["keywordLocations"]:
                lines.append(
                    "  - "
                    + source_link(hit["file"], hit["line"])
                    + " — "
                    + clean(hit["text"][:180])
                )
        else:
            lines.append(
                "- 当前关键词比对入口：本次题库来源文件扫描未命中上述严格关键词；可从前置知识与索引缺口说明继续查找。"
            )
        if include_existing:
            lines += ["", f"当前已关联原题 {len(topic['ids'])} 道：", ""]
            for identity in topic["ids"]:
                q = questions[identity]
                lines.append(
                    "- "
                    + clean(q["q"])
                    + " — "
                    + "；".join(source_link(s["file"], s["line"]) for s in q["sources"])
                )
            if code == "P01":
                lines += [
                    "",
                    "索引缺口说明概括提到了 Python 与 Java 的区别；当前实际关联还包含“编译型语言和解释型语言的区别”，共 2 道语言比较类题目。",
                ]
        lines += ["", "- [ ] 已核对，结论：", ""]

    for topic in zeros:
        append_topic(topic)
    lines += [
        "## 部分覆盖的知识点",
        "",
        "逐项列出已有原题与缺少的内容，避免把“部分覆盖”理解成整个主题没有题。",
        "",
    ]
    for topic in partials:
        append_topic(topic, include_existing=True)

    lines += [
        "## 在其他算法原文中找到正文的候选",
        "",
        f"在 {by_reason['link_only']} 道仅链接题中，以下 {len(candidates)} 道能按标题中的同一 LeetCode 题目链接找到正文或代码。这些是来源关联的复核候选，不是已经修改的题库关系；本文不判断代码正确性。题名中的难度标签、括号、空格等差异，也请一并核对。",
        "",
        "| 题库中的题名 | 原链接位置 | 有正文或代码的位置 |",
        "|---|---|---|",
    ]
    for q in missing:
        if q["id"] not in candidates:
            continue
        lines.append(
            "| "
            + clean(q["q"])
            + " | "
            + source_link(q["sources"][0]["file"], q["sources"][0]["line"])
            + " | "
            + "；".join(
                source_link(c["file"], c["line"], clean(c["title"]))
                for c in candidates[q["id"]]
            )
            + " |"
        )
    lines += [
        "",
        f"剩余 {by_reason['link_only'] - len(candidates)} 道仅链接题，本次按同一 LeetCode 标题链接检索未找到上述正文候选；完整名称和现有关联来源均在下一节。",
        "",
        "## 无独立文字答案的完整题目清单",
        "",
        f"共 {len(missing)} 个稳定题目 ID。多来源题只算 1 道；每道题仍列出全部现有关联来源。行号均按当前原文核验。",
        "",
    ]
    grouped = defaultdict(list)
    for q in missing:
        primary = q["sources"][q["primary"]]
        grouped[(primary["file"], primary["section"])].append(q)
    ordinal = 0
    for (file, section), items in grouped.items():
        lines += [f"### {file}　{section}", ""]
        for q in items:
            ordinal += 1
            lines += [
                f"- [ ] {ordinal:02d}　{clean(q['q'])}",
                "  - 当前来源："
                + "；".join(
                    source_link(s["file"], s["line"]) + f"（截至第 {s['end']} 行）"
                    for s in q["sources"]
                )
                + "。",
                "  - 当前判定："
                + "；".join(dict.fromkeys(s["missing"] for s in q["sources"])),
            ]
            if q["topics"]:
                lines.append(
                    "  - 简历知识点："
                    + "；".join(
                        code + " " + topics[code]["name"] for code in q["topics"]
                    )
                    + "。"
                )
            if q["id"] in candidates:
                lines.append(
                    "  - 同题链接的其他正文候选："
                    + "；".join(
                        source_link(c["file"], c["line"]) for c in candidates[q["id"]]
                    )
                    + "。"
                )
            if q["id"] == "q-caa657b5e002a6012181":
                lines.append(
                    "  - 核对提示：这是第 2 章章标题。详细讲解从 "
                    + source_link(
                        "01 Claude Code源码拆解.md",
                        2163,
                        "2.1 敲完回车，Claude Code 内部到底发生了什么？",
                    )
                    + " 开始；不能据此说整章没有答案。"
                )
            if q["id"] == "q-c3474ea3768c7967609f":
                lines.append(
                    "  - 原文插图："
                    + source_link("image/03-005.webp")
                    + "；请直接看图核对，并决定是否需要文字版。"
                )
            lines.append("  - 核对结论：")
        lines.append("")
    assert ordinal == len(missing)
    lines += [
        "## 核对结论记录方式",
        "",
        "可在每条下方记录“确实缺独立原题”“原文已有答案但未关联”“题干改名或并入其他章节”“仅图片答案”“只保留外部题解链接”及确认后的文件和行号。",
        "",
        "本次只生成核对清单，没有修改原始面试笔记、简历索引、题库关系或学习数据库。",
        "",
    ]
    output = ROOT / "docs/数据缺口核对清单.md"
    output.write_text("\n".join(lines), encoding="utf-8")
    counts = dict(
        zeroTopics=len(zeros),
        partialTopics=len(partials),
        missingAnswers=len(missing),
        missingKinds=dict(by_reason),
        otherAlgorithmCandidates=len(candidates),
        unlocated=len(report["unlocated"]),
    )
    after = {
        file: hashlib.sha256((old.BASE / file).read_bytes()).hexdigest()
        for file in source_files
    }
    assert before == after, "原始来源文件在生成期间发生变化，请重新生成核对清单"
    print(
        json.dumps(
            dict(output=str(output), counts=counts, checklistItems=ordinal),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
