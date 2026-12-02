# 2A 知识点规范化与人工审核关系提案

状态：**提案已修订，待统筹复核；2A 未实施**。文档修订版：r2，2026-11-30，Asia/Singapore。依据 [PLANS 第 6 节、D-012/D-013](../../PLANS.md)、[第一阶段总复验](1c-reacceptance.md)、[2A 首次统筹审核](2a-knowledge-review.md)、AGENTS 第 4、8、10 节。本文件是待复核的推荐设计，不是实现或发布授权；不重新选择 C1～C5、冻结 C4 或一期行为。三个PLAN项的状态由统筹维护，本次不关闭。

本轮只读代码、迁移文件、测试定义和公开虚构样本，定向修订本提案，并另存 [生命周期设计场景v1](2a-lifecycle-scenarios-v1.json)。原 [15条待审核样本](2a-review-samples.json)、统筹审核原文及旧封存不变。没有连接数据库、执行应用/测试/实验/基准/迁移、安装依赖或调用外部模型，也不暂存或提交Git。文档生成与静态核对只使用文件读取、标准库 JSON 和 SHA256，不是业务运行验证。D-012、D-013 和此前所有验收/证据保留。

## 1. 推荐方案及待统筹决定项

| 编号/选择 | 推荐及理由 | 备选与影响 | 当前状态 |
| --- | --- | --- | --- |
| P2A-01 身份/技术 | 独立knowledge稳定ID及人工别名，SQLite与普通Python；旧K01/目录仅候选，不安装新依赖；小图无需NetworkX | 名称/目录哈希会使改名破坏身份；NetworkX可在出现实际需求后替代纯函数，不为本阶段增加依赖 | 推荐，待用户确认 |
| P2A-02 关系/可用性 | 三类关系及第5节公私矩阵、私有版本绑定公共基础版本；停用canonical端点后保留边/审核事实、派生排除全部相关边并解释原因（第6.2节） | 可要求同批人工撤回所有相关边，但增加明确withdraw事实和审核成本；不能把停用暗改成自动撤回。跨scope先修需另审 | 推荐，待用户确认；未冻结 |
| P2A-03 人工审核 | 单一本机用户对精确修订真实确认，可同时审核/发布；AI仅整理；私有题目当前内容绑定第6.1节，不能只绑定简历摘要 | 双人复核需真实第二人，不伪造；AI自审/测试模拟不能算人工标签。批准提案不等于接受15条样本 | 推荐，待用户确认 |
| P2A-04 备份/迁移 | JSON v3学习范围不扩张，知识走完整ZIP v2；候选0010/reader-v4/knowledge-relations-v1精确分支及真实结构校验；有事实只功能回退 | 独立知识JSON交换或升容器格式需额外信任/合并设计；当前1C reader不保证识别伪装旧声明的附加表，不得交旧二进制写新库 | 推荐，待用户确认 |
| P2A-05 整份简历删除 | 当前业务库同事务清除所属私有knowledge scope，公共/其他简历不动；历史ZIP及应用本地自动SQLite快照仍保留，删除提示须说明此范围 | 保留当前库私有scope会改变旧删除含义；自动清除历史备份属于另一个数据销毁范围，本轮不授权也不承诺 | 推荐，待用户确认 |
| P2A-06 单独删除私有题目 | 当前可用图移除其关系，**同一简历内保留失效审核历史和不可变摘录**；整份简历删除再按P2A-05清除scope | 可选择单题删除也清除其私有摘录/关联历史，但需明确哪些历史hash、审核/发布闭包及备份记录允许清除/如何可解释；不得实现者代选 | 推荐，待用户确认；有隐私留存含义 |

以上P2A-01～06均未由本次修订指令批准；统筹复核不代替用户集中确认，不新增逐检查点批准流程。特别是停用边、整份删除、单题历史/摘录留存仍待选择。本轮先完成所有设计修订；即使选择待定，也不影响指出旧reader能力边界、内容摘要/CAS要求及字段类型事实。未来改变规则需新文档/规则/样本版本，不覆盖原样本或旧归档。

## 2. 只读现状与复用判断

本节是**源码判断**，不是正式数据库盘点，也不声称已运行验证。当前数据库实际部署 head 未查询；确认的是工作区迁移文件链。

| 已读位置 | 真实现状 | 2A 处理 |
| --- | --- | --- |
| `backend/catalog/models.py:21,40,49,78` | Question 的 id/question_uid、SourceDocument/QuestionSource 的文件/行号/片段/哈希/版本、目录节点和映射已存在 | 复用稳定题目身份、来源证据及版本查询；目录是组织信息 |
| `backend/sync/identity.py:34`、`sync/models.py:24,36,46` | 题目 UID 与当前措辞独立；QuestionAlias、QuestionVersion、CatalogSnapshot 保存别名和历史 | 不重算题目 UID；新知识历史引用可以关联来源快照 |
| `backend/catalog/models.py:98,111,122` | 旧 `resume_topics` 有 category/relation/status/evidence、**JSON prerequisites**；QuestionResumeTopic 为旧主题关联；ProjectRelation 的 project 只是字符串，没有独立稳定项目实体或 resume 所有权字段 | 名称、原句、旧关系标签均只作候选。不得根据字段名或“已核对关联”标题认定符合新审核契约；不直接转成公共项目 |
| `backend/sync/repository.py:392` | 发布/回滚重建旧目录、QuestionResumeTopic、ProjectRelation、ResumeTopic；移除题目通常设 retired，保留稳定身份/版本 | 新知识表不能挂在这组重建/删除表下，也不能被 catalog snapshot 回滚覆盖 |
| `backend/resume/models.py:14,36,78` | 第二套 ResumeTopic 是 `resume_analysis_topics`，有 resume_id、原文证据/行号、search_terms、confidence；私有题目有独立 ID、可编辑副本、source_question_id 和快照 | 复用所有权及私有副本语义；不能用 source_question_id 把私有编辑内容当公共题目 |
| `backend/resume/service.py:42,252,315,445,527` | owned 校验所属简历；分析校验原文和项目名、生成目录/匹配副本，重新分析会替换主题；删除简历及其数据已有明确行为 | 模型置信度与来源字面相符不等于人工审核。新项目 ID 不能采用 project_name 或本次分析主题 ID；删除链需纳入未来集成验证 |
| `backend/resume/retrieval.py:22,39` | 源快照已记录 question_uid、bank_version、文件/位置、content_hash；区分当前可定位和 snapshot_only | 可用作证据适配器；snapshot_only 不能冒充当前有效来源 |
| `build_bank.py:155,203`、`tests/test_public_bootstrap.py:46` | prerequisites 可来自可选本地 PROJECT_LINKS_FILE；没有映射时 project_links 回退为“基础技能”字符串。公开 K01 的文字是“必要前置知识”，并不指定先修端点；示例测试中的 K02 是合成映射 | 本轮不读取私有 PROJECT_LINKS_FILE。既有 prerequisites 不具备新人工记录，不能直接升格；“基础技能”不是已确认的简历项目 |
| `backend/backup/v3.py:37,135,199` | v3 严格限制顶层/state/learning 字段，做事实并集合并和目标摘要 CAS，不导出 catalog 或简历原文；target_digest 遍历全库持久表 | 知识数据不塞进学习 JSON。未来知识变化也会使已预览学习导入摘要过期，维持安全拒绝/重预览 |
| `backend/images/full_backup.py:28,38,120`、`review/restore.py:60` | ZIP 复制完整 SQLite+图片；仅认识0001～0009；ZIP2精确要求0009/reader-v3/既定能力；恢复前全库完整性/FK，恢复确认再次检查，pending跨重启 | 复用完整恢复、隔离目录和门禁，但必须扩展明确支持表，不能直接宣称新知识库已兼容 |
| 现有测试定义 | sync 有 UID 改名/移除/回滚/失败原子性；resume 有隔离/删除/重分析/伪证据；backup_v3、images、restore_gate、1C 修复及200 UID参考已有 | 获准实施后复跑相关套件；D-012 的505/88属于一期证据，不能充当本轮2A测试结果 |

未发现统一 knowledge 模型、稳定岗位要求实体、人工知识审核/发布日志。当前依赖声明没有 NetworkX/Neo4j；本轮不查询或安装它们。需要新增的最小能力是：独立身份/修订、证据契约、人工决策、范围约束、版本发布/回退及完整备份接入。

## 3. 目标、非目标及一期隔离

2A 管理知识点及少量可追溯关系，能解释“谁依据哪一版原文确认了哪条关系”。支持人工添加/修订、审核候选、查看已发布版本、撤回和回滚；不要求画可交互大图，表格足够。

不做2B学习路径、知识掌握度传播、岗位排序、推荐算法或图指标；不改变学习事件、FSRS参数/适配器、四级评分、每日队列、成功计数或独立掌握状态。knowledge 读取 catalog/resume 证据，不调用 review 写入口；learning/review 不依赖 knowledge。关闭知识入口后一期照常使用。无需新模型供应商调用、Embedding、检索栈或新框架。

依赖为已验收一期、可读来源快照、现有 SQLite 写事务和用户真实审核。本提案批准也不表示样本已经获得人工语义确认。

## 4. 身份、命名、别名及端点

知识点生产 ID 推荐 `kp-<uuid4>`，首次建候选时生成并保存一次；名称/别名/领域改变不换 ID。样本中的 `candidate:knowledge:*` 是文档占位，未登记到应用。题目端点为 `{type: question, id: 既有question_uid}`；私有题目另为 `{type: resume_question, resume_id, id: ResumeQuestion.id}`，不能退回标题散列或 source_question_id 代替。

知识点显示名使用简短明确术语；另存 `domain`（如database/api-design/llm-output）和 `scope_key`。检索/冲突键为同 scope、domain 下 NFKC、casefold、首尾空白去除和连续空白折叠后的术语；不删除 `+/#/.` 等有意义字符，不做模糊/模型同义自动合并。名称规则记为 `knowledge-names-v1`，同时记录运行时Unicode数据版本，升级需重建比较别名索引而非改身份。名称与别名共用冲突键；一词指向多个活动概念须先消歧，拒绝悄悄任选。所有别名也是待审核修订；“JSON”不自动等于“结构化输出”。旧 K01 保存为 `legacy_reference`，不作为新永久 ID。旧目录和映射界面继续按原规则工作，不改其status字段来迁就新审核模型。

合并仅允许同类型 knowledge、同 scope/domain。新增合并修订 A→B，保留A实体、名称/旧别名、历史边及审核记录；查询在指定版本内解析 canonical ID，禁止重写旧边端点。合并链须终止、无循环，不能把私有概念并入公共概念。发布前对 canonical 后的别名冲突、重复、自环、先修环重新检查；产生冲突则要求人工撤回/改边的新修订，不能自动丢边。合并的恢复使用旧版本，不靠删除A。

停用使用新修订，不删除身份；新候选不得将停用canonical知识点当有效端点。既有入/出边及merge终点停用按第6.2节**推荐、待用户确认**的统一规则处理，不因本段写入而冻结。旧版本仍可显示其当时的名称和引用。项目/岗位要求另建 `pj-<uuid4>` / `jr-<uuid4>`，从一次明确原文选区或人工输入证据建立，不以名称唯一，不把简历重新分析生成的 topic ID 当项目 ID。岗位要求仅保存可引用的要求条目及来源，不新增完整岗位匹配产品。

同一题目改名、题库移除/回滚后，知识引用仍保留原 UID 和原证据版本。知识端点登记表保存引用快照；不依赖会重建的目录/topic/project_relations，也不因当前题目暂时不存在而级联删除。

## 5. 关系矩阵与约束

| 类型 | 允许起点→终点 | 方向/唯一键 | 作用域 |
| --- | --- | --- | --- |
| covers | 公共 question→knowledge；私有 resume_question→knowledge；project→knowledge；requirement→knowledge | 起点覆盖/涉及该知识，不表示已掌握。`(scope,type,canonical_from,canonical_to)` | 公共边两端必须公共；私有起点必须属该resume，终点可公共知识或该resume私有知识，边始终私有 |
| prerequisite | knowledge→knowledge | **先修→后续**；有向唯一键同上，发布图无环 | 两个知识点与边必须同 scope；2A不允许跨公私词表先修 |
| related_to | knowledge↔knowledge | 对canonical端点按ID排序，存一条无向键；反向不再产生第二边 | 两端与边同 scope；不参与先修拓扑，不推断方向 |

非法端点、空身份、自环（包括合并后自环）、跨简历、重复有效键在写候选或发布时明确拒绝；批次检测包括同批新增边，不能只逐条查旧图。不同来源可为同一条关系追加证据修订，不为同一有效键制造多条已发布边。相同提交键同载荷返回首次结果；同键不同内容拒绝。

双向 prerequisite 或更长有向环拒绝，返回仅当前授权范围内的最短可解释环路径或稳定错误码。related_to与prerequisite同端点不必逻辑冲突，但应显示冗余提示、分别审核；不能以related_to绕过环校验再按先修使用。来源相互矛盾、别名存在歧义或撤回/接受针对同一旧修订并发时，保持待处理/拒绝CAS，不按置信度、时间最新或AI自行选边。

公共图不含私有节点、边、证据、计数或待审提示。每份简历 `scope_key=resume:<ResumeDocument.id>`；所有读/预览/修订/审核/发布/版本历史均先校验 owned，查询显式带scope。仅有项目名称相同不授权跨简历复用。私有原文不得成为公共知识点/别名的证据；确需公共概念，必须另提供公共来源并走公共审核。

私有版本固定 `public_base_release_id`：允许引用该公共版本中的知识点，但不会把私有边写入公共图。公共版本变化不偷偷改私有审核含义；私有页面标示“基于旧公共版本，需重新预览”，当前可用图排除需要重基的关系，保留历史查询。新私有发布须绑定当前公共版本并检查CAS。由于先修/related_to限定同scope，不会暗中形成跨公私环。

## 6. 来源、有效性与私有删除

每个节点/关系修订带非空证据列表，至少包含：来源种类、scope/owner、稳定 document_uid 或显式人工文档ID、文件/显示名、原文选区行号、片段哈希、文档哈希、catalog/QuestionVersion 或 resume sha256+analysis_version（实际未知则空）、摘录/引用、收集方式、prepared_by_kind、规则版本与创建UTC时刻。私有题目另强制绑定第6.1节当前内容元组，简历摘要不能替代它。项目/岗位要求无原文依据时只能保存待补证候选，不能发布“已核实”边。**字段勘误：`SourceDocument.id`是字符串，`QuestionSource.id`是整数；两者均为本库来源定位辅助，不替代稳定`document_uid`。**

公开证据可保存必要短摘录。私有证据只在所属简历范围保存，日志仅结构化元数据及脱敏错误；不把原文/项目名复制到普通日志、公共样本或公共报告。`snapshot_only`、失去归属、无法匹配的来源可保留为历史证据，**新发布不可当作当前有效证据**。

不可变原引用保存当时文件/行号/版本；当前有效性是派生判断。文件移动或插行后，只有现有来源系统能证明同UID及同片段哈希的精确重定位，才更新派生定位，不改原证据。内容/题名变化导致片段不相同时标SOURCE_STALE并重审；题目移除标QUESTION_RETIRED，历史边和审核不删。回滚至完全相同来源可恢复可用视图；不同内容不得自动恢复。**来源过期与事实损坏不同**：合法旧来源历史可以备份/恢复，不因过期删除历史，也不伪装成当前可用图。

### 6.1 PLAN-2A-001：私有题目当前内容、可用视图与发布CAS

这是对设计缺口的修订，**不是已经实现/运行验证的修复**。源码中的 `ResumeService.edit_question/restore` 会改当前title/answer，不同步改变ResumeDocument.sha256/analysis_version；source_question_id及source_metadata_snapshot也不能证明当前私有副本的内容。不得新增通用题目版本表或改造一期题目版本框架。

拟议证据绑定为 `source_kind=resume_question_current + scope_key + resume_id + ResumeQuestion.id + normalization_version + content_sha256`，另保存不可变摘录及摘录摘要。摘录位置以**当前私有title或answer字段**的规范文本为基准，记录field及1-based行区间，不冒充原简历行号。简历版本、来源快照和source_question_id仅作附加血缘。owner/id是独立身份约束，两个题目内容相同也不能共享审核授权。

拟议规范 `resume-question-content-v1`（设计版本，未批准/未实现）：

- title/answer取当前完整字符串，严格UTF-8编码；只将CRLF和单独CR规范为LF。保留空白、大小写、Unicode字形、代码块和Markdown，不做strip、NFKC、casefold或语义等价推断。
- 规范对象为 `{normalization_version: "resume-question-content-v1", title: <规范title>, answer: <规范answer>}`，用JSON `ensure_ascii=false, sort_keys=true, separators=(',', ':'), allow_nan=false` 编成UTF-8，SHA256得到content_sha256。字段边界由JSON编码保证，不能直接拼接两段文本。
- 摘录保存规范字段的1-based闭区间行片段：对规范文本按LF分行（保留末尾空行），取所选行后以LF连接，不额外增删尾换行；excerpt_sha256为该精确摘录的UTF-8 SHA256。审核同时绑定完整内容摘要和摘录。按source_kind/规范版本区分此规则与原公开样本的摘录规则，不改原15条。未知规范版本不得按当前默认解释，版本升级需新候选/确认或明确新版本比较，不能替换旧hash标签。

当前可用视图、发布预览、`BEGIN IMMEDIATE`内确认都重新查询同一resume_id和题目ID，校验简历/题目存在、归属、规范版本及当前完整内容hash。派生重建键包括release/规则/公共基础版本、该题存在性+归属+规范版本+当前hash（失效时使用明确状态）；不能仅按简历摘要缓存。只读视图必须能发现编辑/删除，即使未主动收到刷新通知。涉及其他来源的检查仍执行。

预览摘要绑定所有相关私有题目的上述观察元组及原有scope/head、公共版本、审核/内容修订摘要；确认重算比较。任何当前差异返回409并保持原release/成员/指针/收据事实不变，不复用旧预览继续发布。所有新候选可用性与既有边派生状态变化均在授权范围内展示；已审核历史不被编辑覆盖。

| 生命周期 | 当前可用视图/审核历史 | 发布及未来验收断言（未运行） |
| --- | --- | --- |
| 审核后改title或answer，简历摘要未改 | SOURCE_STALE，排除当前可用边；保留绑定原内容的审核和摘录 | 新内容须新候选/真实确认；断言不能仍按旧接受视为有效 |
| 预览后改内容，确认时仍不同 | 视图重新判断失效 | 409、无半发布，原活动头/关系/审核摘要不变 |
| 单独删除私有题目 | SOURCE_DELETED，排除当前可用边；同简历历史/摘录的保留与清除**取决于P2A-06** | 旧预览409；不能将“找不到”当合法空内容，不跨简历查找替代题 |
| 同resume、同题目ID、同规范版本精确恢复原审核内容 | 若其他来源、审核、端点/公共基础版本仍有效，可恢复派生可用性，不新增人工接受/改旧审核 | 重新预览后按相同元组判定；只调用restore并不保证满足精确内容 |
| restore恢复了另一来源快照或不同内容 | SOURCE_STALE，不能因函数名叫restore就恢复资格 | 仍排除；新建另一ID或其他resume同内容也不继承原审核 |

这里采用**内容CAS**，不声称跟踪每次编辑历史。预览后改动又精确恢复的中间状态，若确认时完整观察元组再次完全相同，内容CAS不保证检测这种已消失的变化；重验等价当前内容可按规则通过，不绕过审核/归属。页面应重新预览恢复后的状态。若未来要求任何中间编辑都强制使token失效，需另审最小变更序号方案，本轮不暗加版本框架。未来验收同时覆盖换行等价、空白/大小写非等价、ABA等价边界；“预览后编辑409”指确认时内容/身份等观察元组不一致的场景。

### 6.2 PLAN-2A-002：停用与merge终点的统一可用性规则

**以下为P2A-02推荐方案，待用户确认，未冻结。** 对指定关系版本先解析canonical知识点及其节点修订（私有公共引用使用该版本绑定的public_base_release），再验证当前来源。任一canonical端点停用时，该点全部相关covers入边、prerequisite入/出边、related_to边均从当前可用图排除，返回 `KNOWLEDGE_INACTIVE` 及有权限查看的端点/版本原因。不得删除原边、改旧审核、暗中追加withdraw；停用预览在**当前授权scope**内列出直接引用与merge别名经canonical解析后的完整影响，公共预览不汇总私有边/计数。公共版本变化使旧私有基础版本需重基时，仍按第5节排除当前可用关系，不能绕过权限展示其内容。

| 操作 | 统一规则及未来断言（未运行） |
| --- | --- |
| 查询/发布预览 | 同一可用性判定，不能API计数含停用边而页面另删；历史视图仍显示原关系/审核、当时节点状态和失效原因，明确非当前可用图 |
| 发布停用 | 人工确认的节点新修订可携带原关系/审核闭包，既有边作为保留事实变为派生不可用；不要求自动撤回。新/改关系断言不得以拟发布版本中停用的canonical节点为有效端点 |
| 合并 | 新merge的canonical起点及终点在拟发布版本均须有效且不形成merge环；A已merge到B后再停用B，原先指向A或B的边同样排除。若同批先明确重新启用B并获确认，可再校验合并，不能隐式启用 |
| 结构/循环 | 所有保留的关系断言仍校验闭包、端点类型和canonical后的先修DAG；不能通过停用过滤藏住循环或合并后自环。派生不可用不等于结构无效 |
| 历史与回滚 | 历史release显示其对应节点/merge状态，不被当前新修订重写。切回R1后按R1节点状态、公共基础版本及**当前来源**重新计算；R1当时启用不保证当前来源仍在，R1当时停用也不能因另版启用而放行 |
| 备份语义校验 | 合法历史停用/merge目标停用和不可用边可完整恢复，不据此拒绝整份备份；未知规则、坏闭包、伪审核或真实结构冲突拒绝。导出/恢复/确认与发布、查询共用同一规则版本，按操作区分结构有效性和当前可用性 |

拟议可用性规则记为 `knowledge-availability-v1`；只有获准后实施，才可记录为生产规则版本。当前可用还必须同时满足人工接受、未撤回、所有权/来源及公共基础版本等原条件。候选未审、source已过期与节点停用可并列记录原因，不能因重新启用而把未审候选变成可信。备选为“停用时必须同批人工撤回全部边”，其事实变化/审核成本与推荐方案不同，继续等待用户选择。

### 6.3 P2A-05/06：当前库删除、历史副本与摘录留存

**整份简历删除（P2A-05，推荐、待用户确认）**：当前业务库同事务清除该私有scope的实体、证据/摘录、审核/版本/操作记录，公共及其他简历不动；不让新引用阻止旧删除操作。这是显式隐私删除，不是版本回滚/普通撤回，不可作为技术降级办法。公共审核历史不受影响。

**历史副本边界**：历史完整ZIP，以及应用在数据库旁 `backups/before-*.db`（含before-migration-*等）自动生成的迁移/发布/回滚前SQLite快照，仍可能含被删简历、题目和知识摘录。当前库删除不会自动清除这些本地或用户导出副本，也不承诺SQLite旧页/底层介质安全擦除。本轮不打开、清除或改写这些历史数据库；如用户另要求销毁备份，应单独界定范围和保全影响，不能在P2A-05中默许。恢复历史副本也可能重新带回当时私有内容，必须按恢复门禁/明确确认处理。

**单题删除（P2A-06，推荐、待用户确认）**：只物理删除ResumeQuestion后，当前可用边排除；同一简历内可保留原审核历史和不可变摘录，标SOURCE_DELETED且不向公共或其他简历暴露。这意味着摘录可能仍包含已删题目的私有文字，不能宣传“单题删除已清除所有关联内容”。备选是同步清除该题关联私有摘录/历史，但须先规定历史hash、release/审核闭包如何保留可解释删除标记或清除，不能实施中自行选定。未确认前不创建数据、不执行任一删除方案；整份删除与单题删除的规则不可相互替代。

## 7. 审核、发布与回滚流程

推荐状态按“内容修订+决策”记录，避免覆盖一行状态抹掉历史：

```mermaid
flowchart LR
  C[人工或AI整理候选] --> V[结构和来源校验]
  V --> H[用户逐条查看并人工确认具体修订]
  H --> P[只读发布预览和差异]
  P --> T[短事务复核并发布新版本]
  T --> A[活动版本可用图]
  T --> W[追加撤回修订或切回旧版本]
```

1. 候选提交记录来源和AI/人工整理属性，未审核内容与已发布查询物理逻辑分离；结构非法输入立即拒绝，不进入可信图。本轮文件含这些负例输入，不是可整体导入的合格发布包。
2. 用户本人在管理页逐条确认名称、端点/方向、出处及歧义，保存 accept/reject/request_changes、理由、精确revision_id/hash、审核声明及时间。关系修订摘要同时绑定端点修订和证据；知识点改义、合并或私有版本重基影响旧边时，预览列出受影响边并取得相应新确认，不能只换名称沿用旧接受标签。AI的文档整理/建议、既有“已核对”标题、模型confidence均不得生成human accept。候选的当前reviewer/reviewed_at全为空。
3. 本机用户可同时担任审核/发布人，不伪造第二人。`reviewer_label`由用户真实输入/选择，服务记录 `local_human_confirmation` 及“本机单用户声明，未认证身份”。显式确认动作由用户操作；不提供AI自审后自动发布路径。无认证的本机系统不能密码学证明人是谁，日志只声明本次交互，不夸大身份保证。测试模拟的用户动作必须标为测试，不计入实际人工结果。
4. 知识内容编辑总是生成新修订；旧接受不能授权新哈希。发布预览固定完整候选集合、审核引用、scope、当前活动版本、公共基础版本、catalog/resume来源摘要、第6.1节每个相关私有题目当前身份/存在性/规范版本/完整内容hash，以及可用性规则版本。停用/merge终点停用的影响范围按第6.2节列出；生成规范payload摘要，不接受客户端自行声明“已审核”。
5. `BEGIN IMMEDIATE` 内重新读取并复核头版本、所有相关私有题目当前存在性/归属/内容元组、其他来源、修订/人工决策、别名唯一、合并解析、端点、重复和完整断言DAG，再原子写 release/members、操作收据、切活动指针。无新增边或沿用旧边也不能绕过这些检查。新断言必须可用；合法既有停用/失效边可按第6.2节保留闭包但从可用图排除，不能伪装为新的有效发布。失败不产生半个release、不影响原头；与预览观察元组不一致返回409重预览。无网络或模型调用放入写事务。
6. 撤回追加withdraw修订+人工决策，下一版本不包含该有效边；旧版本可解释。回滚选择同scope已封存的上一版本，记录rollback操作/CAS，保留所有修订/审核；仍按当前source做可用性判断，不假定旧来源仍新鲜。也可关闭knowledge入口，继续一期。不得通过删除关系历史或改旧人工结果回滚。

## 8. 数据模型候选与派生数据

推荐9张新增表，字段/约束需在实现评审落成冻结DDL；不是本轮生成的迁移。证据使用严格版本化JSON嵌入修订，避免另建通用文档平台。

| 表候选 | 最小职责/约束 |
| --- | --- |
| knowledge_scopes | public 或 owner_resume_id；活动release及head_revision；私有owner FK按显式删除链处理；public不可绑定resume |
| knowledge_entities | 稳定ID/type/scope/external_ref；question外部引用仍是既有UID；项目/岗位/知识点独立ID；不FK到可重建目录/旧主题或强依赖当前题目行 |
| knowledge_entity_revisions | entity FK、parent revision、命名空间/名称/别名/merge_to/停用及证据JSON、规范hash；修订不可覆盖；版本内合并目标FK/闭包校验 |
| knowledge_relations | 稳定edge ID、scope、type、from/to实体FK；端点和方向不可原位替换，修改用新候选/修订 |
| knowledge_relation_revisions | relation FK、parent、assert/withdraw、证据/说明、规范hash；私有题目证据含resume_id/ResumeQuestion.id/规范版本/当前完整内容hash及不可变摘录；不是新通用题目版本表 |
| knowledge_reviews | 指向精确entity_revision或relation_revision，二选一FK/check；决策、声明审核人、actor_kind、理由/UTC/hash；不接受AI伪装人工 |
| knowledge_releases | scope、parent、私有public_base_release FK、规则/schema版本、内容hash/创建信息；发布后不改 |
| knowledge_release_members | release FK + entity_revision/relationship_revision二选一FK；包含所需节点/关系/审核引用闭包，不存仅端点裸字符串的伪闭包 |
| knowledge_operation_receipts | scope、request_key唯一、action/payload_hash/首次结果；审核、发布、合并、回滚重试明确幂等，不复用一期学习请求键表 |

FK保证本库物理引用，严格Schema/服务校验额外保证JSON证据闭包、跨scope、审核指向与父修订同对象；全库FK不能替代语义校验。私有release只能依赖公共或自身，不允许公共release依赖私有，防止删除链伤及公共图。

事实：身份、原始来源引用、不可变修订、用户审核/撤回/合并/发布/回滚及其收据。活动指针是可追溯选择；已发布版本本身也是事实。派生：canonical/别名查询索引、邻接表、DAG结果、当前source有效性、停用原因与显示计数；按release+规则/规范版本+公共基础版本+catalog/resume摘要+第6.1节私有题目存在性/归属/当前内容元组重建，不能仅按简历sha缓存。初版可按小版本一次读取后内存计算，不引入持久图缓存。普通撤回/回滚保持事实追加；私有删除的边界仍按P2A-05/06待确认，不在此处默许。

## 9. 实际迁移链与备份兼容方案

### 9.1 文件链与候选迁移

本轮读取每个文件内的revision/down_revision，得到单链：`0001 → 0002 → 0003 → 0004 → 0005 → 0006 → 0007 → 0008 → 0009`，0001 parent=None，各branch_labels=None。当前**文件链head=0009**，不代表已经查询正式库。0007使用可变ORM的既有风险保留，不借2A重写；0001～0009和C4均不在本轮改动。

获准实现后候选为 `0010_knowledge_relations.py`，`revision=0010/down_revision=0009`，执行前再次检查工作区链，若届时已有0010则顺延追加，不抢号/悄改历史。仅新增知识表、索引及约束，不迁移/重写学习事实、旧目录、ResumeTopic或自动登记已审核关系。可提供幂等“收集旧候选”应用步骤，键绑定source/version/端点，**只生成候选，不自动批准**，不塞进DDL。

复用 `migrations/env.py` 的唯一迁移前SQLite backup API、integrity及显式DDL事务；新增前置全库FK检查并保留备份摘要。失败时备份不被覆盖、DDL整体回滚；schema成功而候选收集中断时可重试，活动图不变。schema降级仅在所有新事实/审核/发布/操作记录为空（只有约定的初始public scope也须无版本/操作）时允许；有数据禁止删除知识表，同版关闭入口/切旧关系版本。0010→0009合法不等于允许再绕过0009已有profile门禁。

### 9.2 学习JSON v3：保持当前语义

推荐**不修改JSON v3格式**，也不加入knowledge字段。它继续保留/合并学习事实、独立状态和偏好及现有图片选项，不携带完整catalog/简历/知识审核历史。当前 `_normalize` 会拒绝未知顶层/state/learning字段，恰好防止旧reader静默丢失知识字段；不可为了扩展关掉严格校验。旧v1/v2兼容、同ID事实冲突和目标摘要CAS原样保留。

知识备份不借学习JSON“并集合并”来激活版本或授予审核身份。管理页应清楚说明“学习JSON不含知识关系，完整迁移请用完整ZIP”，这是备份范围提示。无需新增跨库知识JSON发布/审核信任协议；若以后确需局部知识交换，应单独审核，不能伪装成既有v3无损全库备份。

### 9.3 完整ZIP v2：复用容器，明确新reader能力

现实现精确限制ZIP2为0009、`interview-study-reader-v3`及旧CAPABILITIES，schema_head仅接受1～9。导出version条件目前也只判断 `head == '0009'`，manifest_context的v3学习闭包分支同样只识别0009；新增head不能错落ZIP1或旧v2学习校验。新增表后**必须**成套改支持分支、export/restore/confirm，不能只让SQLite多几张表就声称兼容。

推荐保留 `interview-study-full/version=2` 及现有顶层字段集合，因完整SQLite已容纳所有知识事实，现有 `schema_head/minimum_reader/required_capabilities` 足够表达能力。将来0010分支声明 `minimum_reader=interview-study-reader-v4`，能力精确为 `[typed-learning-v1, rating-command-v1, c3-shadow-v1, knowledge-relations-v1]`（新增标识待审核）；0010继续验证v3学习事实，再验证知识闭包。不更改0009的原声明，不把“版本大于等于”当认识所有schema。

| 归档 | 将来2A reader | 当前1C reader |
| --- | --- | --- |
| 合法旧ZIP1/0001～0008，实际结构符合对应旧版本 | 保留已知旧分支，先验真实结构再恢复新目录/fresh pending | 按原规则；不声称旧代码有知识结构白名单 |
| 合法ZIP2/0009、reader-v3、旧能力，实际结构符合0009 | 保留明确兼容分支，可在新副本依既有迁移路径升级 | 按原规则读取；本轮未运行回归 |
| 合法声明ZIP2/0010、reader-v4、新能力集合 | 真实结构/全库完整性/FK及知识语义闭包通过后staging发布、新pending | 源码检查明确拒绝这些新声明；不是本轮已运行的反例结果 |
| manifest声明0009但数据库alembic_version仍为0010 | 版本/真实结构不一致，拒绝 | 现有head范围/声明一致性检查会拒绝；仅源码判断 |
| manifest与alembic_version都伪装0009、reader-v3/旧能力，另附知识表，其他旧检查可能通过 | 必须因真实结构与0009白名单不一致而拒绝，不能略过附加表 | **不能保证拒绝**：现有reader没有知识/全库结构白名单；不据此保证接受，也未构造/运行数据库反例 |
| 其他未知head、未知manifest字段/能力 | 新reader按明确分支拒绝 | 已有相应声明检查可能拒绝；不能泛化为任意附加表必被发现 |
| 声明受支持但额外/缺失表、列、约束或未知扩展对象 | 无对应受支持结构则拒绝，不降格为旧版 | 无全库结构保证，取决于现有其他检查；本轮无运行结论 |

**PLAN-2A-003承诺边界**：以上当前1C行为只是代码静态判断。本轮不修改旧reader、不补造拒绝能力、不创建或运行伪装库，也不据此撤销D-012工程验收。关闭knowledge入口不使新库变为旧二进制可安全写入的库。

未来2A reader在**导出的一致SQLite快照、恢复staging目录发布前、pending库恢复确认事务内**均重新检验实际结构、数据库版本与manifest能力/reader声明。结构规范从受支持head的冻结迁移定义/明确历史结构基线取得，核对实际表/列/类型、PK/FK、必要约束/触发器/索引及知识schema/rule版本，不只读取alembic_version或检查表名。SQLite内部对象按明确规则允许；其他额外对象/未知扩展无对应能力则拒绝。不能用当前ORM动态形状代替旧迁移结构，也不借此改写0007等冻结历史。具体结构基线的未来正反验收须覆盖旧合法归档和“声明旧但附新表/列”的两类独立输入。

完整快照保留所有知识scope/节点/修订/人工记录/历史release/公共基础版本/活动指针和私有归属，包含私有内容，应按现有完整备份隐私边界保存。在结构校验之外，未来统一 `knowledge.validate_snapshot` 再验FK、类型/归属、内容hash/规范版本、父修订/人工审核/发布闭包、别名/merge和各版本DAG。按第6.1节区分当前私有题目匹配/缺失/内容变化，按第6.2节区分结构合法与当前可用：合法历史停用、merge终点停用、来源过期或按P2A-06保留的单题删除历史只标不可用，不误拒绝完整合法归档。未知规则/坏闭包/伪造结构不得以“历史”名义跳过。恢复后显式丢弃重建派生索引，确认前复查后续结构/事实变化，失败保持pending。

复用路径/链接/容量/图片/hash检查、仅新目录原子发布、每次新restore_id和跨重启pending。确认事务先验证一期事实/策略及知识，再重建派生并确认；后续损坏仍不得解除pending。确认键与学习旧请求/评分命令和新知识操作收据均检查冲突，保持键语义。恢复失败保留原库/图片和失败证据，不开放写入、不在原路径覆盖修复。关闭knowledge入口可回退功能，不能把0010伪装0009交旧程序持续写。

## 10. 预计模块、API与最小交互

以下均为**未来候选文件/接口，当前不存在或未接入**。

| 预计文件 | 职责/边界 |
| --- | --- |
| `backend/knowledge/{models,schemas,service,api}.py` | 模型、严格DTO、事务用例和路由；可将纯规则放`rules.py`、证据/版本读取放`provenance.py`，不另造框架 |
| `backend/models.py`、`backend/main.py` | 元数据/路由注册及关闭知识入口的配置；复用恢复门禁，不为knowledge绕过pending |
| 候选0010、`migrations/env.py`/迁移备份辅助 | 增量冻结DDL和迁移前FK；不动既有迁移 |
| `backend/images/full_backup.py`、`review/restore.py` | 明确0009/0010分支、统一知识闭包校验及确认收据冲突；一期学习语义不改 |
| `backend/resume/service.py` | 只增加私有删除/归属生命周期接点；不重构分析/RAG/评分流程 |
| `frontend/src/pages/KnowledgePage.vue`、`knowledge/types.ts`与薄store | 独立管理页，列表/来源/修订/发布差异；现有App仅加入口，DataManagement仅提示备份范围 |
| `tests/test_knowledge*.py`、`frontend/.../knowledge.test.ts`、`tests/knowledge-browser.cjs`、`scripts/verify_knowledge.py` | 获准后新增正常/边界/失败/回放和备份演练，不以本轮候选的预期当已通过结果 |

必要的既有验证适配也计入未来范围：`test_1c_acceptance_fixes.py:115`、`test_review_foundation.py:291` 等断言0009的旧门禁用例，届时明确使用0009夹具保留原断言，另加0010门禁，不能简单换数字或删掉断言。`verify_review_integration.py` 目前实际upgrade head而摘要写0008→0009，需区分目标head并保留原0009路径；`verify_learning_events.py` 在main内清理临时目录，未来增加显式 `--work-dir` 保留选项（目前未有），或等效清理前归档支持，原断言不变。它们是迁移/证据验证适配，不是重新实施一期业务。

候选API：`GET /api/knowledge?scope&release_id` 默认仅返回已发布且可用关系；另 `GET /candidates`、`GET /releases`，均明确scope。`POST /candidates`、`POST /candidates/{id}/revisions`、`POST /reviews`、`POST /publish/preview`、`POST /publish/confirm`、`POST /rollback` 执行上述严校验/幂等/CAS；知识合并/停用作为entity新修订，撤回作为edge新修订。返回值为业务DTO，不含NetworkX/FSRS类型。跨范围访问404或固定脱敏错误，不输出他人端点摘要。

前端只需：scope选择、待审表、逐条原文/方向/歧义与人工接受/驳回/要求补证、发布差异与显式确认、版本列表/回滚。公共/私有标签始终可见；私有筛选不通过全图加载后前端过滤。候选与已发布页分开，不将置信度显示成人工通过。不开启学习路径或改动每日学习流程。

## 11. 公开候选样本及审核方法

[2a-review-samples.json](2a-review-samples.json) 共 **15条关系候选/场景**：3条公开题面依据的covers、1条旧索引标签的未验证先修推断、11条明确合成的正常/边界输入。7个知识点占位（3个具体术语、1个旧宽泛主题、3个合成概念）；只有前3个用于公开题目映射建议。全部为**待人工审核**，reviewer/reviewed_at/approved_revision为空，没有人工正确标签。

已有公开来源为 `examples/bank.json` 和 `examples/notes/{示例题库,知识点索引,示例简历}.md`。题库3条UID：`q-e7885293803382a522d0`（事务）、`q-710620d27e0774ce3ce4`（幂等性）、`q-1f4fbc530061fc355c94`（结构化输出）。每条source带1-based闭区间行号或JSON pointer、原文短摘录、文件原字节SHA256及规范LF片段SHA256。文件哈希是本轮源码快照身份，**不是已运行的BankVersion.id**；后者明确为空，未伪造数据库版本。

公开示例简历只有合成技能描述，没有实际项目或岗位要求；因此项目/岗位关系单独使用文件内显式合成前提，不冒充现有映射。合成literal有自身摘要/JSON pointer，不给候选文件本身循环填自身哈希。正常候选也不因可解释就算人工通过。

| 样本 | 未来人工/工程核验重点 |
| --- | --- |
| P01～P03 | UID与题面一致、术语/别名范围、是否covers；不推断prerequisite |
| L01 | “必要前置知识”标签未给出端点依赖，需补证；不能自动发布 |
| B01/B09 | 别名后的重复covers、无向related_to反向去重 |
| B02/B03 | 自环、同批/增量A→B→A拒绝 |
| B04/B05 | 副本中错误摘要、题库移除/回滚，历史不删且可用性正确 |
| B06/B07/B08 | 跨resume、私有边试图公开、非法端点拒绝 |
| B10/B11 | 合成私有项目/公共岗位要求covers的正常归属与人工确认流程 |

用户审核时逐条给accept/reject/request_changes及理由；不以AI重新读自己生成的JSON代替人工。正式审核结果应另存新版本，不回填覆盖本轮待审文件；样本修改、标签修订或补充来源均更换dataset_version/hash。

将来测试装载器须在临时库为 `candidate:*` / `fixture:*` 分配并冻结有效测试实体/虚构owner ID，保存 `id-map.json` 和初始快照；生产仍首次分配UUID4。三个现有题目UID原样使用，不能映射成新题目。结构负例按条执行预期拒绝，不能把含负例的整个文件当发布包，也不能把测试模拟审核回写为本文件的真实人工结果。

D-013修订**不改上述15条原样本**。另建 [2a-lifecycle-scenarios-v1.json](2a-lifecycle-scenarios-v1.json)，16条显式合成的未来生命周期/结构校验设计场景，来源为D-013、只读模型/服务与公开题面；文件记录来源版本/哈希和原15条摘要，交付清单再封存新文件摘要，避免自哈希。它不是新增16条语义关系正例，也未生成真实人工接受；审核、测试、运行结果均为空或“未运行”。真实人工审核的有充分来源先修/相关正例仍然缺少，保持本节和第12节的正式验收门槛。

## 12. 将来实现检查点与验收

一次完整2A交付可按以下内部检查点连续实施；当前均未开始。每项先写有意义失败回归、再最小实现、再相关验证，保存红/绿；不要为常规实现选择逐项等待用户批准。

| 检查点 | 未来交付/用例及明确断言 | 独立回退 |
| --- | --- | --- |
| K1 身份/范围 | `test_knowledge.py`：重命名ID不变、命名空间/别名冲突、merge无环与旧引用不丢；跨scope/非法端点拒绝；读取无写副作用 | 关闭知识入口，不触学习 |
| K2 候选/审核 | `test_knowledge_review.py`：候选不出现在published；AI整理不创建human记录；精确hash审核、改内容需重审；伪reviewer/旧确认不授权；幂等与并发409 | 保留候选/审核，活动指针不切 |
| K3 发布/回滚 | `test_knowledge_versions.py`：全批DAG、合并后自环/重复、断点注入和CAS无半发布；withdraw/rollback保留完整历史；related_to不当先修；按第6.2节覆盖三类关系停用、merge终点停用、历史/回滚（LC-008～011） | 切上一版本或关入口，原审计保留 |
| K4 来源/隐私 | `test_knowledge_lifecycle.py`：sync改名/移除/回滚不删关系；重分析不换项目ID；私有当前title/answer改动失效、预览后改动409、精确/不同恢复、删题/身份/规范边界（LC-001～007）；所有读/预览/历史隔离；整份删除与历史副本边界（LC-016）按P2A-05/06确认结果测试 | 停止候选收集、标不可用，禁止错误公开；不预选删除方案 |
| K5 迁移/备份 | `test_knowledge_migrations.py`、`test_knowledge_backup.py`：0009→候选head旧表逐表hash相同、备份失败不迁移、DDL中断可重试；真实结构/版本/能力+知识闭包，合法旧、新ZIP与伪装旧声明附表/列分开（LC-011～015）；发布后损坏确认仍pending；新知识事实阻止删表降级 | 保留新库/完整ZIP，兼容同版服务，空库才受控降级；不改旧reader制造保证 |
| K6 联合/页面 | 既有sync/resume/images/backup/1A～1C/200UID+全量后端，前端/类型/构建；真实Chrome候选→用户模拟确认→发布→撤回/回滚，页面/API条数一致；学习输入前后事件/配置/评分状态/队列摘要不变 | 关闭知识导航，旧学习功能仍可独立使用 |

验收前必须先有**实际用户审核的小范围正例**，至少覆盖公开covers以及有充分来源的先修/相关关系；当前只有待审样本，不满足此人工准入。合成循环/项目/岗位场景可证明工程约束，不能证明现实关系准确。若没有足够先修来源，不能为凑图伪造；保留为空并报告来源缺口，统筹据此决定语义样本是否足够。禁止把无先修边的“图无环”作为真实知识依赖质量证明。

复核重点：alias/merge后才出现的环；私有版本绑定的公共基础版本改变；合法旧来源过期与结构损坏的区别；目录重建删除链误伤；私有显式删除及已导出ZIP的隐私边界。以上五项分别落在K1/K3、K4、K5，不以happy path代替。

### 12.1 获准后才可使用的复现命令

以下只是**未来方法，未执行**；知识测试/演练/浏览器脚本尚未编写。使用现有venv和已装依赖，不写安装命令。每次新建run，不使用本次提案归档或任何旧封存目录；数据只用公开固定样本。

```powershell
# 未来：仓库根目录。每次新run且显式连接，不能沿用正式环境。
$twoARunId = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8)
$twoARoot = Join-Path (Get-Location) ("app/artifacts/2a/" + $twoARunId)
New-Item -ItemType Directory -Path $twoARoot -ErrorAction Stop | Out-Null
$env:DATABASE_URL = 'sqlite:///' + (($twoARoot + '/process.db') -replace '\\','/')
$env:IMAGE_ROOT = $twoARoot + '/images'
$env:NOTES_ROOT = (Get-Location).Path + '/examples/notes'
$env:NOTES_SYNC_CONFIG = (Get-Location).Path + '/app/importer/notes.json'
$env:BANK_SNAPSHOT = (Get-Location).Path + '/examples/bank.json'
$env:RUN_PRIVATE_BASELINE_TESTS = '0'
Remove-Item Env:PROJECT_LINKS_FILE -ErrorAction SilentlyContinue
Push-Location app
.venv/Scripts/python.exe -B -m pytest tests/test_knowledge.py tests/test_knowledge_review.py tests/test_knowledge_versions.py tests/test_knowledge_lifecycle.py tests/test_knowledge_migrations.py tests/test_knowledge_backup.py -q --basetemp="$twoARoot/pytest-focused" --junitxml="$twoARoot/focused.xml"
.venv/Scripts/python.exe -B scripts/verify_knowledge.py --output-dir "$twoARoot/drill" --samples docs/2a-review-samples.json --lifecycle-scenarios docs/2a-lifecycle-scenarios-v1.json
.venv/Scripts/python.exe -B scripts/verify_learning_events.py --output "$twoARoot/legacy-drill.json" --work-dir "$twoARoot/legacy-work"
.venv/Scripts/python.exe -B scripts/verify_review_integration.py --output-dir "$twoARoot/review-drill"
.venv/Scripts/python.exe -B -m pytest -q --basetemp="$twoARoot/pytest-all" --junitxml="$twoARoot/backend.xml"
npm --prefix frontend test
node frontend/node_modules/vue-tsc/bin/vue-tsc.js --noEmit -p frontend/tsconfig.json
npm --prefix frontend run build
node tests/knowledge-browser.cjs "$twoARoot/chrome"
Pop-Location
```

未来记录器应在每条命令前后保存环境白名单、stdout/stderr、退出码、秒数及inventory，每次运行独立label；以上直接命令只是复现入口，不替代原始结果归档。新的知识演练脚本内部必须验证所有解析后DB/图片/恢复目录均在output-dir下，独立创建0009/新head/失败副本，不默认连接其他库；不依赖运行者shell默认值。相关一期演练沿用独立临时目录策略，先完成上述head/保留选项适配再执行这些未来命令，原始DB/备份清单在清理前归档，结果输出到本次新目录；不能因设置process.db就假定其所有子进程路径已验证。迁移由未来测试/演练控制，提案阶段没有执行任何一条。

## 13. 测量计划与证据归档

初次提案run_id为 `20261130T012458166447Z-bb33360d`，旧 `app/artifacts/2a/<run_id>/` 已封存且保留。D-013本轮新run_id为 `20261130T072013669502Z-c844614a`，基线/修订副本、源码文件清单、原样本/审核原文摘要、生命周期v1来源及静态审计在 `app/artifacts/2a-revision/<run_id>/`。没有业务运行日志、JUnit或模型输出可归档，因为本轮未运行。元数据字段为“未运行/未审核/未测量”或不适用，不能填0表示通过。静态文档/引用/哈希核对不计应用测试，也不将设计缺口写成已经运行的应用反例。

主要指标只选三组，来源版本或人工标签变更必须重新冻结分母：

| 指标 | 定义/单位/样本和分母 | 未来方法及限制 |
| --- | --- | --- |
| 候选题目覆盖率 | 在冻结3条公开question UID中，有至少1条具备可定位证据covers候选的UID数/3，单位%（同时报告原始分子/分母）；合成和L01不进入分母 | 收集前先冻结原始文件哈希、截止源码清单/候选规则；收集后同3题比较。只衡量有候选，不是关系准确率、人工通过率或学习改善 |
| 人工审核结果 | 对固定3条grounded候选逐条accept/reject/request_changes/未审核及理由；报告条数，已处理/总数 | 单独保存实际用户标签及审核版本；无真实人工标签时不计算准确率。AI审阅/测试模拟不进入这组 |
| 工程契约正确性 | 原固定15场景与另版16条生命周期设计输入分别冻结；未来逐项预期/实际及passed/failed/skipped/errors、失败输入；备份前后逐表行/hash、版本/原始事实一致 | 未获准的规则只可作待审预期；固定时钟、ID、源快照、顺序，不把场景数量或全部绿换算成业务收益。逐个解释私有基线/缺旧174行样本等跳过 |

本阶段没有优化性能目标；回放/发布耗时若后续确需测量，应先批准固定图规模、预热和重复次数，再保存全部运行值及失败，不能只选最佳或用测试套件总耗时冒充接口性能。本轮预热/重复次数“不适用”，不填0模拟测量。

| 前后对照项 | 单位/分母 | 当前基线 | 提案后 | 差值 | 证据/适用范围 |
| --- | --- | --- | --- | --- | --- |
| 文件链head/现有模型 | 源文件定义 | 0009；两套旧主题/来源/隔离能力存在 | 未改应用，仍同一源码定义 | 不适用 | source-inventory-before/after；不代表正式DB状态 |
| 公开候选准备 | 文件条数 | 该2A文件原先不存在 | 3 grounded+1旧标签+11合成，均待人工审核 | 不作收益比较 | 当前JSON，可手工逐条定位；不是运行指标 |
| 候选覆盖率 | UID/冻结3题 | 未测量（无2A运行基线） | 未测量 | 未测量 | 未来按同样本执行；不能用本轮写了3条直接冒充收集器效果 |
| 人工结果/关系准确率 | 处理条数/固定样本 | 未审核/未测量 | 未审核/未测量 | 未测量 | 没有真实用户审核，未形成黄金标签 |
| 工程测试 | passed/failed/skipped/errors分别记录 | 未运行 | 未运行 | 不适用 | 未来K1～K6，不能借一期505/88冒充2A |
| 记忆/负担/性能/成本收益 | 相应真实数据 | 未测量 | 未测量 | 未测量 | 无随访、实验、外部模型调用，无收益结论 |

未来每次运行保留：run_id、代码commit+工作区SHA、数据/候选规则/关系Schema/审核集/活动及public-base release版本、一期C4哈希、模型/Prompt（本轮不适用）、参数、Python/SQLite/依赖环境、命令、输入和输出规模、固定UTC时钟/种子/并发/缓存设置、各次耗时、失败示例、原stdout/stderr/JUnit/JSON/截图。固定事实/未运行字段不冒充0。相同数据和口径先基线再候选；若原功能不存在标“不适用/缺可运行基线”。

归档仍使用每次新的 `app/artifacts/2a/<run_id>/`，原始结果不覆盖；先封存完整manifest，再用独立SHA清单覆盖manifest正文，避免循环哈希；失败保留原因且不发布成功报告。已存在的1A～1C封存目录只读保留。本轮静态文档审计记录在本run，不等于运行测试；私有实际数据不进公共报告/仓库，未来私有专项如未授权或缺样本明确跳过，不冒充通过。

## 14. 提交范围与当前不能声称的结论

初次提交新增本文件与原15条JSON的历史事实保持。D-013本轮只修订本提案、另建生命周期设计场景v1，PLANS仅追加“提案已修订，待统筹复核”；不修改原15条、统筹审核原文、应用/测试/依赖/迁移，不暂存或提交Git。额外新artifacts仅为公开源码/文档副本、哈希/静态核对清单，无数据库文件或业务执行。当前没有knowledge模块、人工审核结果、发布图、候选0010、知识备份新reader或2B学习路径的实现。

可用于简历的事实表述：**“完成轻量知识关系的版本化设计与公开待审核样本准备，明确稳定身份、人工确认、公私隔离及备份回退验收契约。”** 当前不能说已实现/已通过2A、已建立人工正确图谱、关系准确率提高、路径推荐有效、学习或性能收益提升，也不能把这15条候选写成15条已审核事实。

提交统筹集中审核后停止；等待方案、样本范围及上述关键选择获批，不自动进入实施或2B。

## 15. D-013逐项修订对照与静态证据

| 项目 | 修订前的设计缺口 | r2修订及未来验收入口 | 当前结论 |
| --- | --- | --- | --- |
| PLAN-2A-001 | 未明确私有题目当前title/answer与审核/预览绑定，可能只查简历摘要 | 第6.1、7、8、12节；resume_id+题目ID+规范版本+完整内容hash及摘录，读取/预览/事务重验、内容CAS边界；LC-001～007 | 设计已补充，待统筹复核；未关闭PLAN，未运行应用 |
| PLAN-2A-002 | 停用/merge终点停用后的既有边不明确 | 第4、6.2、7、9.3、12节共用结构/可用性规则，三类边派生排除、保留审核/历史、回滚重判；LC-008～011 | 推荐、待用户确认；未冻结、未关闭PLAN |
| PLAN-2A-003 | 将合法新声明拒绝泛化为伪装旧声明附表也必拒绝 | 第9.3节拆分矩阵；当前旧reader不保证发现伪装附表，未来三入口验真实结构/版本及知识闭包；LC-012～015 | 仅源码判断和未来设计，未构造/运行反例；未改旧reader、未关闭PLAN |
| 来源ID勘误 | 混淆SourceDocument与QuestionSource的主键类型 | 第6节明确字符串/整数分别所属，二者不替代document_uid | 已改设计文字，模型不变 |
| P2A-01～06 | 选择分散，单题摘录与自动快照留存说明不足 | 第1节集中编号，推荐/备选/影响/待定状态；第6.3节区分整份删除、单题删除和历史ZIP/自动SQLite快照，LC-003/016 | 全部待用户确认，不把本次修订当批准 |
| 样本/验收 | 不能让新增场景覆盖原候选或冒充人工正例 | 原15条SHA不变，补充独立v1文件带来源/版本/哈希；真实人工先修/相关正例仍为门槛 | 待审核，不新增人工接受；测试/收益未运行/未测量 |

原15条文件SHA256保持 `325597c5ec66d893c596476245404b6c5083fab34cbc50271c69186881ae248e`。原提案/统筹审核/源码基线在新run的 `source-before/`，原15条和旧2A封存逐文件哈希在 `source-before.json`、`old-2a-artifacts-before.json`；静态边界核对、修订后文件SHA/数据版本、命令/环境与未运行状态见 [delivery-index.json](../artifacts/2a-revision/20261130T072013669502Z-c844614a/delivery-index.json)。[manifest.json](../artifacts/2a-revision/20261130T072013669502Z-c844614a/manifest.json) 与独立 [checksums.sha256](../artifacts/2a-revision/20261130T072013669502Z-c844614a/checksums.sha256) 封存正文；静态验算放在run外，避免改封存自身。

| 本轮前后口径 | 基线 | 修订后 | 差值/限制 |
| --- | --- | --- | --- |
| 设计契约 | D-013列出3项待补及1处类型勘误 | 对照表定位到具体规则和未来断言 | 文档修订，不是应用修复/通过率 |
| 原15条及人工标签 | 15条待审，无真实人工接受 | 原字节/标签不变；另版16条合成设计场景 | 不增加语义正例、不推算准确率 |
| 应用测试 passed/failed/skipped/errors | 未运行 | 未运行 | 不填0，不借一期结果 |
| 记忆、负担、性能或成本收益 | 未测量 | 未测量 | 不计算提升比例 |

可据证据表述：**“依据代码静态核对，完善知识关系提案的私有内容证据绑定、停用生命周期和备份兼容边界，并保留可追溯的设计场景与修订记录。”** 不能声称已实现/通过2A、已运行拒绝反例、原样本已人工接受、已获得关系准确率或学习/性能收益。当前提交状态仅为**提案已修订，待统筹复核**。
