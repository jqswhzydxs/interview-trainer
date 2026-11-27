"""可重复的数据验收。产物只写入 _verification，不改原笔记。"""
import hashlib
import json
import re
import build_bank as b


def verify():
    data = b.build_data()
    report = data['report']
    questions = {q['id']:q for q in data['questions']}
    topics = {t['id']:t for t in data['topics']}
    categories, parsed, rows, declared = b.parse_index()
    assert report['actual']['questions'] == len(rows) == len({b.qid(r['q']) for r in rows})
    assert report['actual']['topics'] == len(parsed)
    assert report['actual']['categories'] == len(categories)
    assert report['actual']['sources'] == sum(len(r['sources']) for r in rows)
    assert all(report['actual'][key]==value for key,value in declared.items())
    assert sum(len(t['ids']) for t in topics.values()) > len(rows), '知识点复用同题，不能求和充当总题数'
    assert len(questions) == len(data['questions'])
    assert all(t['declared']==len(t['ids']) for t in topics.values())
    assert len(report['zeroTopics'])==sum(not t['ids'] for t in topics.values())
    assert not topics['G06']['ids'] and not topics['S08']['ids']
    assert 'G05' in topics['G06']['prerequisites'] and 'C12' in topics['S08']['prerequisites']
    assert all(questions[qid]['resume'] for t in topics.values() for qid in t['ids'])
    assert all(t['id'] in questions[qid]['topics'] for t in topics.values() for qid in t['ids'])
    assert all(q['id'] in topics[t]['ids'] for q in questions.values() for t in q['topics'])
    assert all(q['topics'] for q in questions.values() if q['resume'])
    # 核验每一出处是原文的连续切片，完整 Markdown 没有字符上限。
    docs = {}
    for q in questions.values():
        for s in q['sources']:
            if s['file'] not in docs:
                docs[s['file']]=b.Document(s['file'])
            doc=docs[s['file']]
            assert s['raw']=='\n'.join(doc.lines[s['line']-1:s['end']])
            assert s['markdown'] in s['raw']
            assert s['line']-1 not in doc.in_code
            if s['markdown']:
                assert s['markdown'] != q['q']
            else:
                assert s['missing']
    assert max(len(s['markdown']) for q in questions.values() for s in q['sources'])>2000
    spring=next(q for q in questions.values() if 'SpringBoot里面有哪些重要的注解' in q['q'])
    answer=spring['sources'][spring['primary']]['markdown']
    for text in ['`@Bean`','@ConfigurationProperties','@EnableConfigurationProperties','@ConfigurationPropertiesScan']:
        assert text in answer
    assert 'springboot怎么开启事务' not in answer
    samples={}
    for module in ['java','db','agent','algo']:
        q=next(q for q in questions.values() if q['c']==module and any(s['markdown'] for s in q['sources']))
        s=q['sources'][q['primary']]
        # 主答案不得穿过下一个相同或更高层级标题（代码井号不算）。
        doc=docs[s['file']]; start=s['line']-1
        level=doc.headings.get(start,(7,''))[0]
        assert not any(start<i<s['end'] and h[0]<=level for i,h in doc.headings.items())
        samples[module]=dict(question=q['q'],file=s['file'],line=s['line'],end=s['end'])
    for t in topics.values():
        for p in t['projects']:
            original=(b.BASE/p['file']).read_text(encoding='utf-8').splitlines()[p['line']-1]
            assert p['text']==b.plain(original) or p['text']==t['evidence']
    # 同题多来源取有答案的出处，多知识点共享唯一 ID。
    three=next(q for q in questions.values() if q['q']=='15. 三数之和')
    assert len(three['sources'])==3 and three['sources'][three['primary']]['markdown']
    assert any(len(q['topics'])>1 for q in questions.values())
    assert b.qid('### 5.3.14 **原题？**')==b.qid('1. 原题？')
    assert b.qid('3个线程？')!=b.qid('个线程？')
    # 行号移动只能按文字唯一重定位；歧义和未找到必须报错。
    verification=b.HERE/'_verification'; verification.mkdir(exist_ok=True)
    fixture=verification/'relocation-fixture.md'
    fixture.write_text('插入一行\n\n### 1.1 原题？\n\n原答案。\n',encoding='utf-8')
    doc=b.Document(fixture.relative_to(b.BASE).as_posix()); anomalies=[]
    assert doc.locate(1,'1.1 原题？',anomalies)==2 and anomalies[0]['status']=='relocated'
    fixture.write_text('### 1.1 原题？\n\n### 1.2 原题？\n',encoding='utf-8')
    doc=b.Document(fixture.relative_to(b.BASE).as_posix())
    for question in ['原题？','消失的原题？']:
        try: doc.locate(2,question,[])
        except ValueError: pass
        else: raise AssertionError('歧义/未找到不应成功绑定')
    malicious={'q':'</script><script>window.PWNED=1</script>\u2028&<x>'}
    html=b.build_html(malicious)
    embedded=re.search(r'<script id="bank-data" type="application/json">(.*?)</script>',html,re.S)[1]
    assert '<' not in embedded and json.loads(embedded)==malicious
    # 构建确定性：重新执行不会改变样式、脚本、题目身份或嵌入数据。
    first=b.build_html(data); second=b.build_html(b.build_data())
    assert first==second
    assert b.OUT.read_text(encoding='utf-8')==first
    baseline=verification/'legacy_questions.json'
    legacy={}
    if baseline.exists():
        old=json.loads(baseline.read_text(encoding='utf-8'))
        missing=[q['q'] for q in old if b.qid(q['q']) not in questions]
        # 旧正则把 MCP Python 示例中的四行注释误认成面试题。
        code_comments=['创建一个 Server 实例，名字叫 "calculator"','定义工具列表 (告诉 Client 我有什么功能)','实现工具的具体逻辑','启动 Server (使用标准输入输出模式)']
        assert set(missing)==set(code_comments), missing
        assert all(q['f']==questions[b.qid(q['q'])]['f'] for q in old if b.qid(q['q']) in questions), '旧题频率应保持一致'
        legacy=dict(previousRows=len(old),preservedRows=len(old)-len(missing),excludedCodeComments=missing)
    result=dict(result='PASS',counts=report['actual'],allQuestions=len(questions),
                multiSource=sum(len(q['sources'])>1 for q in questions.values()),
                multiTopic=sum(len(q['topics'])>1 for q in questions.values()),samples=samples,
                legacy=legacy,deterministicSha256=hashlib.sha256(b.OUT.read_bytes()).hexdigest())
    (verification/'data-validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


def verify_snapshot():
    """快照验收只核验已嵌入数据与页面打包，不冒充对当前笔记的重新核验。"""
    data=b.load_existing_bank()
    questions={q['id']:q for q in data['questions']}
    topics={t['id']:t for t in data['topics']}
    assert len(questions)==len(data['questions'])
    assert all(b.qid(q['q'])==q['id'] for q in questions.values())
    assert len(topics)==data['report']['actual']['topics']
    assert len(data['categories'])==data['report']['actual']['categories']
    assert sum(q['resume'] for q in questions.values())==data['report']['actual']['questions']
    assert len(questions)==data['report']['allQuestions']
    for t in topics.values():
        assert len(set(t['ids']))==len(t['ids'])==t['declared']
        assert all(t['id'] in questions[qid]['topics'] for qid in t['ids'])
    for q in questions.values():
        assert q['f'] in {'high','mid','low','unrated'}
        assert 0<=q['primary']<len(q['sources'])
        assert all(q['id'] in topics[t]['ids'] for t in q['topics'])
        assert all(s['raw'] and s['line']>0 and s['end']>=s['line'] for s in q['sources'])
    first=b.build_html(data)
    assert b.OUT.read_text(encoding='utf-8')==first
    assert b.build_html(b.load_existing_bank())==first
    assert '/* REVIEW_STYLES */' not in first and '/* APP_BUNDLE */' not in first
    embedded=re.search(r'<script id="bank-data" type="application/json">(.*?)</script>',first,re.S)[1]
    assert '<' not in embedded and json.loads(embedded)==data
    spring=next(q for q in questions.values() if 'SpringBoot里面有哪些重要的注解' in q['q'])
    assert '@ConfigurationPropertiesScan' in spring['sources'][spring['primary']]['markdown']
    result=dict(result='PASS',mode='existing-bank',scope='只核验现有题库快照及页面打包；未重新采集当前笔记',
                counts=data['report']['actual'],allQuestions=len(questions),
                deterministicSha256=hashlib.sha256(b.OUT.read_bytes()).hexdigest())
    (b.HERE/'_verification/snapshot-validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    verify()
