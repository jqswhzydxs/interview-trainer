# -*- coding: utf-8 -*-
"""从原笔记和简历索引构建离线单文件。只摘原文，不生成答案。
运行 python build_bank.py；无第三方 Python 依赖。异常定位拒绝绑定答案。
"""
from pathlib import Path
from collections import Counter
import bisect
import hashlib
import json
import re
import sys
import os
from frequency_rules import MODS, FILE_MAP, back_freqmap, back_match_freq, ai_freqmap

HERE = Path(__file__).resolve().parent
BASE = Path(os.getenv('NOTES_ROOT', str(HERE / 'examples/notes')))
INDEX = BASE / '知识点索引.md'
RESUME = BASE / '示例简历.md'
OUT = HERE / '面试随机刷题.html'
SOURCE_ALIASES = {
    '07 后端-Java面试题.md': '07-01 后端-Java面试题1.md',
    '07 后端-Java面试题（下）-并发、JVM与Spring.md': '07-02 后端-Java面试题2.md',
}


def plain(text):
    text = re.sub(r'!\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+)', '', text)
    return text.replace('**', '').replace('`', '').strip()


def canonical(text):
    text = plain(text)
    text = re.sub(r'\s*[-–] 力扣（LeetCode）$', '', text)
    text = re.sub(r'^(?:\d+(?:\.\d+)+\s*|\d+\.\s+)', '', text)
    return text.rstrip('⭐').strip()


def qid(text):
    return 'q-' + hashlib.sha256(canonical(text).encode()).hexdigest()[:20]


def normfile(name):
    name = name.replace('\\', '/').strip()
    renamed = SOURCE_ALIASES.get(name)
    return renamed if renamed and not (BASE/name).exists() and (BASE/renamed).exists() else name


class Document:
    def __init__(self, name):
        self.name = normfile(name)
        self.lines = (BASE / self.name).read_text(encoding='utf-8-sig').splitlines()
        self.headings, self.in_code = {}, set()
        fence = None
        for i, line in enumerate(self.lines):
            m = re.match(r'^\s*(`{3,}|~{3,})', line)
            if m:
                self.in_code.add(i)
                if fence is None:
                    fence = m[1]
                elif m[1][0] == fence[0] and len(m[1]) >= len(fence):
                    fence = None
                continue
            if fence:
                self.in_code.add(i)
                continue
            h = re.match(r'^(#{1,6})\s+(.+?)\s*#*$', line)
            if h:
                self.headings[i] = (len(h[1]), h[2])
        self.positions = list(self.headings)
        self.location_index = None

    def match(self, line, question):
        if not 0 <= line < len(self.lines) or line in self.in_code:
            return False
        raw = self.lines[line]
        links = re.findall(r'\[([^\]]+)\]\(https?://[^)]*\)', raw)
        bold = re.findall(r'\*\*(.*?)\*\*', raw)
        return (any(canonical(text)==canonical(question) for text in links + bold)
                or canonical(raw)==canonical(question))

    def locate(self, line, question, anomalies):
        if self.match(line - 1, question):
            return line - 1
        if self.location_index is None:
            self.location_index = {}
            for pos, raw in enumerate(self.lines):
                if pos in self.in_code:
                    continue
                fragments = [raw] + re.findall(r'\[([^\]]+)\]\(https?://[^)]*\)',raw) + re.findall(r'\*\*(.*?)\*\*',raw)
                for key in {canonical(s) for s in fragments}:
                    self.location_index.setdefault(key,[]).append(pos)
        candidates = list(self.location_index.get(canonical(question),[]))
        # 带章节题号的索引来自标题；正文摘要中的同名加粗词不是其原题位置。
        if len(candidates) > 1 and re.match(r'^\d+\.', plain(question)):
            headings = [i for i in candidates if i in self.headings]
            if headings:
                candidates = headings
        record = dict(file=self.name, expected_line=line, question=question,
                      candidate_lines=[i + 1 for i in candidates])
        if len(candidates) == 1:
            record.update(status='relocated', line=candidates[0] + 1)
            anomalies.append(record)
            return candidates[0]
        record['status'] = 'ambiguous' if candidates else 'not_found'
        anomalies.append(record)
        raise ValueError('原题定位失败，拒绝绑定答案：' + json.dumps(record, ensure_ascii=False))

    def section(self, line):
        stack = []
        for i in self.positions:
            if i > line:
                break
            level, title = self.headings[i]
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, plain(title)))
        return ' / '.join(title for _, title in stack) or '正文'

    def extract(self, line, boundaries):
        """层级标题和已核验正文问题共同决定边界；忽略代码中的井号。"""
        level = self.headings.get(line, (7, ''))[0]
        end = len(self.lines)
        for pos in self.positions[bisect.bisect_right(self.positions, line):]:
            if self.headings[pos][0] <= level:
                end = pos
                break
        nextq = bisect.bisect_right(boundaries, line)
        if nextq < len(boundaries):
            end = min(end, boundaries[nextq])
        is_link = bool(re.search(r'\[[^\]]+\]\(https?://', self.lines[line]))
        if is_link and line not in self.headings:
            end = line + 1  # 链接题名之后的其他链接/考点不是答案。
        body = '\n'.join(self.lines[line + 1:end]).strip()
        meaningful = re.sub(r'!\[[^\]]*\]\([^)]*\)|^\s*[-*_]{3,}\s*$', '', body, flags=re.M).strip()
        meaningful = re.sub(r'^#{1,6}\s+.*$', '', meaningful, flags=re.M).strip()
        image_only = bool(re.search(r'!\[[^\]]*\]\(',body) and not meaningful)
        if not meaningful:
            body = ''
        brief = ''
        h = re.search(r'^\s*(#{1,6})[^\n]*简要回答[^\n]*\n', body, re.M)
        if h:
            tail = body[h.end():]
            stop = re.search(r'^#{1,' + str(len(h[1])) + r'}\s', tail, re.M)
            brief = tail[:stop.start() if stop else len(tail)].strip()
        return dict(file=self.name, line=line + 1, end=max(line + 1, end),
                    section=self.section(line), markdown=body, brief=brief,
                    raw='\n'.join(self.lines[line:end]),
                    kind='link' if is_link else ('heading' if line in self.headings else 'body'),
                    missing=('原文只有链接题名，题面和独立答案缺失。' if is_link else
                             '原文仅有插图，没有独立文字答案；请回原笔记查看图示。' if image_only else
                             '原文未提供独立答案。') if not body else '')


def parse_index():
    categories, topics, rows, declared = [], {}, [], {}
    part, category = 0, ''
    for lineno, line in enumerate(INDEX.read_text(encoding='utf-8').splitlines(), 1):
        if line.startswith('## '):
            part += 1
        if line.startswith('### '):
            category = line[4:].strip()
            if part == 1:
                categories.append(category)
        if part == 1:
            m = re.match(r'- \*\*([A-Z]\d{2}) (.*?)\*\*｜(.*?)｜依据：(.*)', line)
            if m:
                code, name, relation, evidence = m.groups()
                topics[code] = dict(id=code, name=name, category=category, relation=relation,
                                    evidence=evidence, indexLine=lineno, ids=[], prerequisites=[])
        elif part == 2 and line.startswith('| ') and not line.startswith(('| 题目原文', '| ---')):
            cells = [s.strip().replace('\\|', '|') for s in re.split(r'(?<!\\)\|', line.strip().strip('|'))]
            if len(cells) != 3:
                raise ValueError(f'索引第 {lineno} 行列数错误：{len(cells)}')
            question, files, locations = cells
            files = [re.sub(r'^（\d+）', '', s).strip() for s in re.split(r'<br\s*/?>', files)]
            locations = [re.sub(r'^（\d+）', '', s).strip() for s in re.split(r'<br\s*/?>', locations)]
            if len(files) != len(locations):
                raise ValueError(f'索引第 {lineno} 行出处数量不匹配')
            sources = []
            for file, loc in zip(files, locations):
                m = re.match(r'(\d+)／(.*)', loc)
                if not m:
                    raise ValueError(f'索引定位格式错误：{loc}')
                sources.append((normfile(file), int(m[1]), m[2]))
            rows.append(dict(q=question, category=category, sources=sources, indexLine=lineno))
        elif part == 3:
            m = re.match(r'- \*\*([A-Z]\d{2}) .*?：([0-9]+) 题\*\*(.*)', line)
            if m:
                code, count, note = m.groups()
                topics[code].update(declared=int(count), partial='部分覆盖' in note,
                                    refs=[(normfile(f),int(n)) for f,n in re.findall(r'`([^`]+\.md):(\d+)`',note)])
            if line.startswith('共 '):
                declared = dict(zip(('topics','questions','sources'),map(int,re.findall(r'\d+',line)[:3])))
        elif part == 4:
            m = re.match(r'- \*\*([A-Z]\d{2}) .*?\*\*：(.*)', line)
            if m:
                topics[m[1]]['gap'] = m[2]
    return categories, topics, rows, declared


def project_links(topics):
    """Read private project evidence from local configuration, never source code."""
    configured = os.getenv('PROJECT_LINKS_FILE')
    mapping = {}
    if configured:
        path = Path(configured)
        if not path.is_absolute():
            path = HERE / path
        mapping = json.loads(path.read_text(encoding='utf-8-sig'))
    for key, topic in topics.items():
        if key in mapping:
            topic['projects'] = mapping[key]['projects']
            topic['prerequisites'] = mapping[key].get('prerequisites', [])
        else:
            topic['projects'] = [dict(name='基础技能', text=topic['evidence'],
                                      file=INDEX.relative_to(BASE).as_posix() if isinstance(INDEX, Path) else str(INDEX),
                                      line=topic['indexLine'])]


def build_data():
    categories,topics,rows,declared = parse_index()
    project_links(topics)
    docs,located,anomalies = {},{},[]
    def doc(file):
        file = normfile(file)
        if file not in docs:
            docs[file] = Document(file)
        return docs[file]
    for row in rows:
        row['located'] = []
        for file,line,section in row['sources']:
            try:
                pos = doc(file).locate(line,row['q'],anomalies)
            except ValueError as error:
                (HERE/'bank_report.json').write_text(json.dumps(dict(status='failed',relocations=anomalies,error=str(error)),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                raise
            row['located'].append((file,pos))
            located[file,line] = row
    selections = []
    for study,module,raw in FILE_MAP:
        file = raw or study
        d = doc(file)
        if module in ('java','db','cs','arch'):
            fm = back_freqmap(str(BASE/study))
            nums = [m[1] for level,text in d.headings.values() if level==3
                    for m in [re.match(r'(\d+(?:\.\d+)+)',text)] if m]
            for pos,(level,text) in d.headings.items():
                m = re.match(r'(\d+(?:\.\d+)+)\s*(.*)',text)
                if level!=3 or not m or any(n.startswith(m[1]+'.') for n in nums):
                    continue
                freq = back_match_freq(fm,m[1])
                if freq:
                    selections.append((file,pos,text,module,freq))
        elif module in ('agent','rag','toolcall','llm','langchain'):
            fm = ai_freqmap(str(BASE/study))
            for pos,(level,text) in d.headings.items():
                m = re.match(r'(\d+)\.\s+(.+)',text)
                if level<=2 and m and int(m[1]) in fm:
                    selections.append((file,pos,text,module,fm[int(m[1])]))
        elif module=='algo':
            for pos,line in enumerate(d.lines):
                m = re.match(r'^-\s*\[([^\]]+)\]\([^)]*\)\s*(⭐+)',line)
                if m:
                    selections.append((file,pos,m[1],module,{1:'low',2:'mid',3:'high'}[min(3,len(m[2]))]))
        else:
            for pos,(level,text) in d.headings.items():
                if (module=='tool' and level==2) or (module=='agentarch' and (level==4 or (level==3 and re.match(r'\d+\.',text)))):
                    selections.append((file,pos,text,module,'high'))
    boundaries = {file:set() for file in docs}
    for row in rows:
        for file,pos in row['located']:
            boundaries[file].add(pos)
    for file,pos,*_ in selections:
        boundaries[file].add(pos)
    boundaries = {f:sorted(p) for f,p in boundaries.items()}
    bank = {}
    def add(question,file,pos,module,frequency='unrated',resume=False):
        identity = qid(question)
        if identity not in bank:
            bank[identity] = dict(id=identity,q=question,c=module,f=frequency,topics=[],sources=[],resume=False)
        q = bank[identity]
        if resume and not q['resume']:
            q['q'] = question
        q['resume'] |= resume
        priority = {'unrated':0,'low':1,'mid':2,'high':3}
        if priority[frequency]>priority[q['f']]:
            q['f'] = frequency
        if not any(s['file']==file and s['line']==pos+1 for s in q['sources']):
            q['sources'].append(doc(file).extract(pos,boundaries[file]))
    for row in rows:
        for file,pos in row['located']:
            module = 'algo' if file.startswith('算法') else next((m for s,m,r in FILE_MAP if file in (s,r)),'agentarch')
            add(row['q'],file,pos,module,resume=True)
    for file,pos,text,module,frequency in selections:
        add(text,file,pos,module,frequency)
    errors = []
    for topic in topics.values():
        for file,line in topic.pop('refs'):
            row = located.get((file,line))
            if row is None:
                errors.append(f"{topic['id']}: 第三部分定位不在第二部分 {file}:{line}")
                continue
            identity = qid(row['q'])
            if identity not in topic['ids']:
                topic['ids'].append(identity)
                bank[identity]['topics'].append(topic['id'])
        if len(topic['ids'])!=topic['declared']:
            errors.append(f"{topic['id']}: 声明 {topic['declared']}，解析 {len(topic['ids'])}")
        topic['status'] = '暂无专属原题' if not topic['ids'] else ('部分覆盖' if topic['partial'] else '已收录')
    resume_ids = {qid(r['q']) for r in rows}
    if any(not bank[q]['topics'] for q in resume_ids):
        errors.append('存在没有知识点映射的索引题目')
    actual = dict(categories=len(categories),topics=len(topics),questions=len(resume_ids),sources=sum(len(r['sources']) for r in rows))
    for key,value in declared.items():
        if actual[key]!=value:
            errors.append(f'索引总计 {key}: 声明 {value}，实际 {actual[key]}')
    for q in bank.values():
        answers = [s for s in q['sources'] if s['markdown']]
        q['primary'] = q['sources'].index(next((s for s in answers if s['brief']),answers[0] if answers else q['sources'][0]))
    report = dict(actual=actual,declared=declared,allQuestions=len(bank),legacySelections=len(selections),
                  zeroTopics=[t['id'] for t in topics.values() if not t['ids']],
                  partialTopics=[t['id'] for t in topics.values() if t['partial']],
                  missingAnswers=sum(not any(s['markdown'] for s in q['sources']) for q in bank.values()),
                  resumeMissingAnswers=sum(not any(s['markdown'] for s in bank[q]['sources']) for q in resume_ids),
                  ungraded=sum(q['f']=='unrated' for q in bank.values()),relocations=anomalies,errors=errors,
                  sourceAliases={old:new for old,new in SOURCE_ALIASES.items() if normfile(old)==new},
                  resumeMissing=[dict(id=q['id'],question=q['q'],sources=[dict(file=s['file'],line=s['line'],reason=s['missing']) for s in q['sources']])
                                 for q in bank.values() if q['resume'] and not any(s['markdown'] for s in q['sources'])],
                  modules=dict(Counter(q['c'] for q in bank.values())),
                  categoryCounts={c:len({qid(r['q']) for r in rows if r['category']==c}) for c in categories})
    (HERE/'bank_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if errors:
        raise ValueError('\n'.join(errors))
    return dict(version=3,questions=list(bank.values()),topics=list(topics.values()),categories=categories,modules=MODS,report=report)


def build_html(data):
    payload = json.dumps(data,ensure_ascii=False,separators=(',',':'))
    for a,b in [('&','\\u0026'),('<','\\u003c'),('>','\\u003e'),('\u2028','\\u2028'),('\u2029','\\u2029')]:
        payload = payload.replace(a,b)
    template = (HERE/'page.template.html').read_text(encoding='utf-8')
    vendor = (HERE/'vendor/marked.umd.js').read_text(encoding='utf-8')
    app = '\n'.join((HERE/name).read_text(encoding='utf-8') for name in ['review_model.js','app.js','review_ui.js'])
    return template.replace('/* MARKED_BUNDLE */',vendor).replace('/* REVIEW_STYLES */',(HERE/'review.css').read_text(encoding='utf-8')).replace('/* APP_BUNDLE */',app).replace('__BANK_DATA__',payload)


def load_existing_bank():
    """明确选择保留现有题库，仅更新页面；不绕过原文定位去拼接新答案。"""
    configured = os.getenv('BANK_SNAPSHOT')
    if configured:
        path = Path(configured)
        if not path.is_absolute():
            path = HERE / path
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    elif OUT.is_file():
        match = re.search(r'<script id="bank-data" type="application/json">(.*?)</script>',OUT.read_text(encoding='utf-8'),re.S)
        if not match:
            raise ValueError('现有 HTML 没有可复用的题库数据')
        data = json.loads(match[1])
    else:
        data = json.loads((HERE / 'examples/bank.json').read_text(encoding='utf-8'))
    questions = data.get('questions',[])
    if data.get('version')!=3 or not questions or len({q['id'] for q in questions})!=len(questions):
        raise ValueError('现有题库版本或题目身份校验失败')
    ids = {q['id'] for q in questions}
    if any(qid not in ids for t in data['topics'] for qid in t['ids']):
        raise ValueError('现有题库包含失效知识点关联')
    data['build'] = {'mode':'existing-bank','description':'页面功能已更新；题库内容沿用上次生成的数据快照。重新采集原笔记请运行不带 --reuse-bank 的命令。'}
    return data


def main(reuse=False):
    data = load_existing_bank() if reuse else build_data()
    OUT.write_text(build_html(data),encoding='utf-8')
    report = dict(data['report'])
    if reuse:
        report['build'] = data['build']
    (HERE/'bank_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(data['report'],ensure_ascii=False,indent=2))
    print('WROTE:',OUT)
    return data


if __name__=='__main__':
    args = sys.argv[1:]
    if '-h' in args or '--help' in args:
        print(__doc__ + '\n可选参数 --reuse-bank：保留现有题库快照，只重新打包页面功能。')
    elif any(arg!='--reuse-bank' for arg in args):
        raise SystemExit('未知参数；使用 --help 查看说明')
    else:
        main('--reuse-bank' in args)
