"""保留旧题库的频率映射规则；频率与简历关联程度独立。"""
import re, io

MODS = [
    ("java",      "Java",        "#C0562E"),
    ("db",        "数据库",       "#0E7A72"),
    ("cs",        "计算机基础",   "#2C5E8F"),
    ("arch",      "架构设计",     "#6C4FA0"),
    ("tool",      "工具命令",     "#7A6B2F"),
    ("agent",     "AI·Agent",     "#B3475E"),
    ("rag",       "AI·RAG",       "#2E8A5E"),
    ("toolcall",  "AI·工具调用",  "#C07B2E"),
    ("llm",       "AI·模型工程",  "#4263A0"),
    ("langchain", "AI·LangChain", "#6B7B2F"),
    ("agentarch", "AI·Agent工程", "#8A5FA8"),
    ("algo",      "算法手撕",     "#A84B8A"),
]

FILE_MAP = [
    ("07 后端-Java面试题-高频重点梳理.md", "java", "07-01 后端-Java面试题1.md"),
    ("07 后端-Java面试题-高频重点梳理.md", "java", "07-02 后端-Java面试题2.md"),
    ("08 后端-数据库面试题-高频重点梳理.md", "db", "08 后端-数据库面试题.md"),
    ("09 后端-计算机基础篇-高频重点梳理.md", "cs", "09 后端-计算机基础篇.md"),
    ("10 后端-架构设计面试篇-高频重点梳理.md", "arch", "10 后端-架构设计面试篇.md"),
    ("11 后端-工具命令面试题.md", "tool", None),
    ("01 Claude Code源码拆解-面试重点与Agent实践.md", "agentarch", None),
    ("02 大模型-Agent面试题-面试重点与项目实践.md", "agent", "02 大模型-Agent面试题.md"),
    ("03 大模型-RAG面试题-面试重点与Agent实践.md", "rag", "03 大模型-RAG面试题.md"),
    ("04 大模型-LLM工具调用面试题-面试重点与Agent实践.md", "toolcall", "04 大模型-LLM工具调用面试题.md"),
    ("05 大模型-大模型工程面试题-面试重点与Agent实践.md", "llm", "05 大模型-大模型工程面试题.md"),
    ("06 大模型-LangChain 框架面试题-面试重点与Agent实践.md", "langchain", "06 大模型-LangChain 框架面试题.md"),
    ("算法题单.md", "algo", None),
]

def ai_parse_nums(s):
    # 从梳理文档标题中提取被引用的原题题号，支持"第 8、9、12 题"与"1、4～7、17～18 题"
    res = set()
    for m in re.finditer(r"(?:第\s*)?([0-9]+(?:\s*[、,，～~\-]\s*[0-9]+)+)\s*题", s):
        seg = m.group(1)
        for part in re.split(r"[、,，]", seg):
            part = part.strip()
            rng = re.match(r"(\d+)\s*[～~\-]\s*(\d+)", part)
            if rng:
                a, b = int(rng.group(1)), int(rng.group(2))
                if a <= b:
                    res.update(range(a, b + 1))
            else:
                d = re.match(r"\d+", part)
                if d:
                    res.add(int(d.group()))
    for m in re.finditer(r"第\s*(\d+)\s*题", s):
        res.add(int(m.group(1)))
    return res

def ai_freqmap(shuli_path):
    # 从梳理文档按 P0/P1/P2 小节，把被引用的原题题号映射到 高/中/低
    mp = {}
    freq = None
    for ln in read(shuli_path):
        s = ln.strip()
        if s.startswith("### "):
            H = s.upper()
            if re.search(r"\bP0\b", H) or re.match(r"^\s*\d*\.?\s*P0", H):
                freq = "high"
            elif "P1" in H or re.match(r"^\s*\d*\.?\s*P1", H):
                freq = "mid"
            elif "P2" in H or re.match(r"^\s*\d*\.?\s*P2", H):
                freq = "low"
        elif s.startswith("#### "):
            if freq:
                for n in ai_parse_nums(s):
                    mp[n] = freq
    return mp

def read(path):
    return io.open(path, encoding="utf-8", errors="replace").read().split("\n")

def back_sec_nums(text):
    res = set()
    for m in re.finditer(r"\d+(?:\.\d+)+(?:\s*[～~\-]\s*\d+(?:\.\d+)+)?", text):
        tok = m.group(0).replace(" ", "")
        if re.search(r"[～~\-]", tok):
            a, b = re.split(r"[～~\-]", tok)
            ap, bp = a.split("."), b.split(".")
            if ap[:-1] == bp[:-1]:
                for v in range(int(ap[-1]), int(bp[-1]) + 1):
                    res.add(".".join(ap[:-1] + [str(v)]))
            else:
                res.add(a); res.add(b)
        else:
            res.add(tok)
    return res

PRI = {"high": 3, "mid": 2, "low": 1}

def back_freqmap(shuli_path):
    mp = {}
    cur = None
    for ln in read(shuli_path):
        s = ln.strip()
        k = None
        if s.startswith("## "):
            H = s.upper()
            if re.search(r"\bP0\b", H) or re.match(r"^\s*\d*\.?\s*P0", H): k = "high"
            elif "P1" in H or re.match(r"^\s*\d*\.?\s*P1", H): k = "mid"
            elif "P2" in H or re.match(r"^\s*\d*\.?\s*P2", H): k = "low"
            if k: cur = k
            continue
        if s.startswith("### "):
            if re.match(r"^###\s+P0-", s): k = "high"
            elif re.match(r"^###\s+P1-", s): k = "mid"
            elif re.match(r"^###\s+P2-", s): k = "low"
            if k: cur = k
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            refcell = cells[-1] if cells else ""
            if cur and refcell and re.search(r"\d", refcell):
                for n in back_sec_nums(refcell):
                    if n not in mp or PRI[cur] > PRI[mp[n]]:
                        mp[n] = cur
            continue
        if ("原文定位" in s or "**原文：" in s or "关联" in s) and "：" in s:
            if cur:
                for n in back_sec_nums(s):
                    if n not in mp or PRI[cur] > PRI[mp[n]]:
                        mp[n] = cur
    return mp

def back_match_freq(fm, num):
    parts = num.split(".")
    for k in range(len(parts), 0, -1):
        pre = ".".join(parts[:k])
        if pre in fm:
            return fm[pre]
    return None
