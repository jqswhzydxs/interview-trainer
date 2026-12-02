# 2B 薄弱项与岗位学习路径提案

状态：**提案已修订，待统筹复核；2B未实施。** 版本：`2b-proposal-r2`；日期：2026-12-01，Asia/Singapore。本次独立文档 run_id：`20261201T1508580448305Z-2b-r2-368208b7`。依据 [D-018 审核](2b-knowledge-path-review.md)及[结构化意见](2b-knowledge-path-review-evidence.json)修订三项开放契约与 NOTE-2B-001；PLAN 项仍由统筹复核，P2B-01～07未确认，规则未冻结。r1原始提案及必要输入已先归档到本run的 `inputs/`；原[场景v1](2b-path-scenarios-v1.json)原字节保持，新[场景v2](2b-path-scenarios-v2.json)只记录设计候选。

## 1. 集中待决策项

下表全部是本轮设计建议，尚未冻结。统筹可集中确认后另行授权完整 2B；未来内部检查点无需逐小步批准。D-012、D-015/P2A-01～06、D-017、C1～C5、冻结 C4 及原验收历史已经明确，不重复索要确认。

| 编号 | 推荐方案 | 备选方案及影响 | 推荐理由 / 待定边界 |
| --- | --- | --- | --- |
| P2B-01 岗位与范围 | 一个目标对应一版明确要求集合；复用已审核、已发布 requirement→knowledge。真实岗位未给出时只使用标为 synthetic 的设计样本，产品返回缺目标/待确认 | 只做薄弱项探索模式，无岗位相关结论；或一次混合多个 JD，会增加权重及冲突规则 | 本轮没有用户确认的具体 JD；AGENTS 的“本科 AI 应用开发”是项目方向，不是用户已确认的目标岗位 |
| P2B-02 规则证据 | 保留第5节30日/3评分日/4:2:1/60与70阈值建议，自报mastered不满足先修；接受fixed仅打卡/自报用户的受限诊断路径（第5.4节） | 用自报直接跳过会改变规则，需重新评估；本轮不放宽阈值、不自动启用FSRS | 少量数据下可解释，但**fixed不能产生新的四级评分，只有打卡/自报时不能自动取得ready**；数值仍是未验证启发式，须连同体验限制知情确认 |
| P2B-03 覆盖与私有证据 | 全覆盖保守合成、多映射正向反馈不归因；私有题只提供阅读/缺口，不能靠公共原题评分推进私有ready | 取最好题会掩盖缺口；新增私有评分是新学习事实范围，另审后才能设计，不在2B中代选 | covers只表涉及；**即使公共FSRS启用，私有题也没有独立评分**。含私有unknown的全覆盖知识可能持续阻断，界面须诚实说明，不承诺完整自动推进 |
| P2B-04 路径与数量 | 岗位目标加全部有效先修闭包；多个前置为 AND；related_to 只展示；完整分页路径，每节点最多一个主题练习入口，全路径去重，不设每日额度 | related_to 自动扩图会稀释岗位目标；每日 N 题/分钟预算需用户给额度及负担取舍 | 保持确定性及最小产品范围；日预算不是 FSRS 配置，不能据此截断一期队列 |
| P2B-05 业务持久化与恢复 | 推荐目标/不可变修订/内容收据三表加独立最小占键表，共四表；候选0011、ZIP v2/reader-v5及goals-v2精确分支；JSON v3不扩张 | 可把最小凭据并入第三张收据表的严格联合Schema，保持三表；会增加空字段/历史状态约束。无持久目标则不能满足当前跨刷新闭环 | PLAN-2B-003要求删除后仍有服务端拒绝旧命令的依据；第四表是安全事实，不是路径缓存；留存需P2B-07确认 |
| P2B-06 技术与运行 | 普通Python，在完整闭包稳定Kahn后省略ready；请求计算、无持久路径缓存；服务端签名无状态cursor及当前复查，第8节建议30分钟上限 | NetworkX仍无必要；持久分页快照会增加私有缓存和删除责任。更短cursor有效期可减小窗口，但要重新翻页 | 标准库即可；正常同日无事实变化时仅请求时间前进不失效，跨日/到期等明确重开。30分钟也是待审配置，不是性能结论 |
| P2B-07 删除与用户体验 | 删除目标正文/修订/内容收据；保留不含JD/目标/owner关联的最小退役占键凭据，owner删除也保留，默认不自动清理；所有旧键全局禁复用（第4.3节） | 三表联合Schema保留相同最小凭据；若要求删除全部凭据，须停写并更换命令命名空间/使旧协议整体不可接受，不能按原协议直接清键 | 凭据仍是可关联的运行痕迹，**不是“零个人信息/彻底擦除”**，永久保留与owner删除后残留须用户明确选择；不在本次修订中批准。共享2A事实及历史副本边界不变 |

需用户/统筹一次性补齐：具体岗位名称与级别；一份允许本地保存、可逐条审核的 JD 原文/片段及出处（或明确自定义要求）；取得日期、是否仍有效、公开/私有属性与所属简历；必需/加分条目划分；愿意审核的有限知识映射及路径原因链。若选择每日预算，还需题数或分钟、到期任务是否计入及超额行为。以上信息目前未提供，不能视为已确认。缺信息不妨碍本方案和合成样本提交，但真实岗位路径与人工语义验收须等待补齐。

## 2. 当前基线、核对方法及能力缺口

以 [AGENTS](../../AGENTS.md)、[PLANS 第3.4/6节及D-018](../../PLANS.md)、[2A总复验](2a-reacceptance.md)为准。第一阶段及完整2A验收保持，ACC-2A-001～006关闭；D-018登记三项2B设计问题，未授权实施。下表保留r1源码只读核对及D-018复核的现状：**迁移文件head=0010**，不代表正式部署head。本轮只读取指定文档、解析JSON及核对文件摘要，没有重新运行代码或查询任何数据库。旧待验收提交文字和原验收历史不改写。

r1记录的HEAD为`1b3b4000af7561a31f10ca29e3be4da13f5d667c`且已有大量2A工作区修改，本轮没有查询Git或把HEAD当全部现行代码。以新run的source-before/after文件摘要保全既有状态，不覆盖/暂存原修改。下表源码路径相对app，均是r1核对与D-018复核的引用。

| 真实读取位置 | 代码已具备的能力 | 2B 复用 / 尚缺 |
| --- | --- | --- |
| `backend/catalog/models.py`、`sync/models.py`、`sync/identity.py` | 永久 Question ID/UID、别名、QuestionVersion、CatalogSnapshot，来源文件/稳定 document_uid/行号/原片段/hash/版本；退役保留历史 | 题目和来源身份直接复用，不能重编号；当前身份有效不代表过去练习内容与当前内容相同 |
| `backend/knowledge/models.py`、`service.py:_members/_dto/_project/graph/validate_snapshot`、`rules.py` | 九表独立 metadata；knowledge/question/resume_question/project/requirement 稳定实体；精确修订、审核、发布成员与收据；合并 canonical、完整断言 DAG、当前可用图及不可用原因 | 从指定已发布成员和绑定修订取数，不用 candidates 或最新候选覆盖；现有 graph DTO 私有只列私有边，不能误以为已包含公共先修边，适配器要另取固定公共基础版本 |
| `knowledge/provenance.py:capture/observe` | manual、catalog_question、resume_question_current 三类来源；公共当前 Question 版本和权威来源验证；私有完整 title/answer LF 内容摘要及归属；失效与损坏分开 | 复用当前来源观察值。**manual 的 observe 总是 current，只证明存储的人工文本，不证明 URL 仍在招聘或 JD 新鲜**；岗位生命周期需另记录，不宣称联网核验 |
| `knowledge/service.py:review/_relation_identity/preview/confirm` | 逐条精确 hash 接受；生产 local_human_confirmation 与 test_simulation 分开；原创建收据绑定 type/from/to；预览差异和事务 CAS | 复用 2A 审核/发布，不新造关系审批系统；路径读取不创建审核、不自动重基/发布 |
| `review/models.py`、`facts.py`、`online.py:capture/compute` | 不可变 LearningEvent，sequence/event_id、occurred/recorded、本地日/精度、rating/retract、profile/bank version；有效反馈与 C3；显式一致读后计算，版本化策略及记忆状态 | 读取有效事实与实际策略配置。sequence 只作本库游标，还需全事实摘要。在线 rating 当前记录 bank_version_id，question_version_id 可为空，不能假定均有精确题目版本 |
| `learning/models.py`、`service.py:progress_action`、`review/mastery.py` | 当前 viewed/status 独立事实；weak/mastered/clear；owner/guard/status_revision 防止旧忘记撤销覆盖后来标记 | viewed 不是掌握；标记没有完整逐次时间历史。owner 可证明旧 forget 归属，空 owner/revision 不能证明真人操作来源或标记发生时刻；历史导入来源不推断 |
| `review/scheduler.py`、`fsrs_adapter.py`、`registry.py` | 业务记忆 DTO 含 stability/difficulty/phase/due；FSRS SDK 封在适配层，固定与 FSRS 的配置身份可取 | 记忆状态只能作为复习调度证据，不能叫知识掌握概率；本轮不计算新 retention 概率，不修改 C4 |
| `resume/models.py`、`service.py:get/delete/edit_question` | 独立简历/分析主题/私有题目、原文证据、可编辑副本、source_question_id；整份删除清私有 knowledge scope | get 的 learning_state 按 source_question_id 取公共 LearningProgress；没有私有副本自己的四级事件或调度。项目可通过 2A project 实体稳定表达，但分析 project_name/topic_id 本身不能当审核身份 |
| `catalog/models.py:ResumeTopic/ProjectRelation`、`resume/models.py:ResumeTopic` | 旧 JSON prerequisites、项目字符串与两套主题；模型分析 confidence/原文行号 | 全部只作候选线索；旧目录/字符串/模型置信度不是已审核先修、岗位标签或掌握证明 |
| `knowledge/api.py`、`review/api.py`、`resume/api.py`、`learning/api.py`、`main.py` | 已有知识读/候选/来源/审核/发布/回滚，学习、复习、简历 API；本机范围与恢复门禁 | **没有目标聚合、知识掌握度或路径 API**；评分只针对可用全局题，私有题不借 source_question_id 写公共反馈 |
| `frontend/src/{App.vue,pages/KnowledgePage.vue,pages/ReviewPlanPage.vue,pages/ResumeQuestionsPage.vue,stores/knowledge.ts,knowledge/types.ts}` | 知识管理与范围切换、精确绑定端点/来源/版本、并发响应序号；一期复习/恢复页面 | 尚无岗位目标及路径页。可复用范围、来源、加载/错误组件与公共题打开流程；不得将整个私有图下载后由前端过滤 |
| `migrations/versions`、`migrations/env.py`、`migration_backup.py` | 文件单链 0001→…→0010；0010 冻结 DDL；backup API 唯一迁移前副本、完整性/FK及事务 DDL | 候选新迁移从实施时真实 head 顺延；不创建本轮迁移文件，不改 0001～0010。0007 只对四个图片表 create，受控维护风险仍不借机重写 |
| `images/full_backup.py`、`knowledge/structure.py/structure_signatures.json`、`review/restore.py`、`backup/v3.py` | ZIP v2：0009/reader-v3 与 0010/reader-v4 精确分支；知识能力 knowledge-relations-v1；真实表列/约束/索引/触发器与语义闭包；恢复 staging 新目录、fresh pending、确认重验；JSON v3 严格学习范围 | 有目标事实必须成套新增受支持 head/能力/闭包；不能只加表。当前 0010 reader 不认识候选 0011。JSON target_digest 包含全库，目标变化也应令旧导入预览失效 |

现有测试定义已覆盖知识候选隔离、名称/合并/全断言环、精确审核与来源 CAS、公私所有权、停用、重基、删除、备份真实结构和损坏闭包；六 ACC 有专门回归。`test_review_public_reference.py` 用 `public-1a-v2.json` 与 `fsrs-public-paired-v1.json` 对 200 个虚构 UID 比较记忆、到期日和 C3。`test_knowledge_lifecycle.py` 有原 15 候选及生命周期工程场景，`knowledge-browser.cjs`、`knowledge-fixes-browser.cjs` 有页面闭环。这是静态覆盖清单，**不是本轮执行结果**。

D-017 历史证据记录后端 662/0/7、前端 104/0/0、正常 Chrome 50/0/0、修复 Chrome 8/0/0，各组不累加；本轮不重测。七项跳过（六私有基线及缺旧 174 行算法表）仍是已知覆盖限制。三条真人接受声明 HR-C01/P01/R01 在独立文件中，不自动发布；原 15 候选没有批量接受。公开 bank 只有三条虚构题，示例简历没有真实项目/JD；不足以覆盖真实岗位/多前置路径，也不能提供真实学习收益。新路径、冲突规则、请求一致性、目标备份和原因链均需新增验证，现有通过不能外推。

## 3. 目标、非目标、模块及用户闭环

目标：在可信的已发布知识关系上，把岗位要求、当前学习证据和先修缺口组合成可解释的补强顺序，逐项说明“为何推荐、依据哪一版、先学什么、哪些证据未知”。2B 对应 AGENTS 第二阶段；复用一期事实和 2A 审核，SQLite 和普通 Python 足够，不重复 CoreCoder 基础设施。

非目标：预测真实掌握概率、保证招聘通过、训练 BKT/IRT、推断/自动审核新先修、自动改评分/到期日/参数、给私有题补建评分系统、语义召回、岗位自动爬取或 LLM 抽取、自动 JD 新鲜度判断、跨用户服务、第三阶段通用评测平台。没有新增供应商、Embedding、NetworkX、Neo4j、向量库、Agent 或中间件。

依赖：D-017、可读取且校验通过的发布闭包、用户目标和要求的真实确认、版本化规则及有限人工原因链审核。工程可用合成输入验证；真实岗位输出须有真实要求确认，语义效果不能由工程绿灯替代。

| 未来候选位置 | 职责 |
| --- | --- |
| `backend/knowledge/mastery.py` | 纯函数：证据分层、逐题/知识点离散规则；不与 `review/mastery.py` 的 undo 归属保护混同 |
| `backend/knowledge/path.py` | canonical 后目标过滤、闭包、拓扑、选题、原因 DAG；无数据库/时钟副作用 |
| `backend/knowledge/path_service.py`、`path_schemas.py`、`path_api.py` | 严格 DTO、权限、一次快照、版本/失效校验和 API；读端口适配 2A、catalog、review；算法不直接用 ORM/SDK |
| `backend/knowledge/goals.py`、候选目标模型文件 | 目标事实和短写事务、精确要求选择/确认、CAS/幂等、归档/删除；通过既有知识用例进入审核，不代签接受 |
| `frontend/src/pages/LearningPathPage.vue`、`knowledge/path-types.ts`、薄路径 store | 目标选择、要求与映射确认状态、证据层次、顺序/缺口/原因链、刷新和失效；只经 API |
| 最小集成点 | App/导航和简历入口、DataManagement 范围提示、备份/恢复/私有删除、新迁移/结构基线；现有 review 写算法不改 |

完整用户流程：选scope → 提供要求来源/公开性/有效性 → 2A逐条核对审核发布 → 确认目标 → 看顺序、未知/薄弱与原因 → 打开允许的题目 → 在已有策略下主动操作 → 刷新重算。公共FSRS题有真实合格评分时才可能逐步ready；fixed仅打卡/自报时只是受限诊断与学习指引，不能承诺自动完成；私有题仅阅读及缺口，不能自动闭合评分链。查看、展开、切换不写评分。补证/改映射返回知识管理且新版本显式更新目标；不自动启用FSRS或新增私有评分。删除/失效/恢复待确认时停止可执行路径，一期独立使用。

## 4. 岗位要求事实和候选目标模型

### 4.1 来源、审核与映射

场景v1及本轮v2中的岗位“合成初级AI应用开发”与要求优先级均为AI设计，不是用户目标、真实招聘或真人标签。v2以原文件摘要和逐条ID/hash关联v1，新增先修、分页、占键和产品限制样本；不修改v1。真实输入仅限已有公开文件及审核记录的客观存在；不访问招聘网页，不伪造公司/URL。

未来来源可为用户粘贴的 JD 短选区、可公开的固定文档片段或用户自定义要求。记录 `source_nature`（user_provided_jd/public_snapshot/self_authored/synthetic）、引用/URL（无则 null）、取得时刻、源字节及选区 hash、行号/JSON pointer、来源 scope、用户确认身份声明/时刻，以及显式 `validity=active/expired/withdrawn/unknown`、可选 `valid_until`。URL 只是引用；只有用户核对过原文才标“原文已确认”，不能显示“招聘仍有效已核验”。无过期时间也显示“按取得版本，当前招聘状态未知”。过期/撤回不能生成可执行岗位路径；unknown 须用户明确选择“按此快照制定学习目标”，该选择不改变招聘有效性字段。

requirement/project 与 knowledge 已有 2A 稳定实体，不另建第二套知识身份。要求节点与每条 covers 均使用精确 revision/hash/review/release；多映射保存各边，人工解释范围。不把目录、search_terms、topic_name、模型 confidence 或“项目做过”转换为掌握。简历项目 covers 仅作岗位相关的背景说明，可标“项目涉及”，不能替代 requirement covers，也不改变目标权重或先修。

复用现有 manual 来源保存明确人工文本及 reference，不改变 `knowledge-relations-v1` 来源 Schema。JD 的生命周期/来源性质和取得时刻置于目标修订的有限 provenance 字段，并绑定 manual snapshot_hash/要求修订摘要。manual current 与 JD validity 两层同时检查。修改 JD 原文或映射必须新要求/关系修订、真实审核和发布；只改目标优先级/选区元数据也新建目标修订，不修改旧证据。保密 JD 和私有项目只允许所属 resume scope；无简历归属的私有 JD 暂不接收持久化，不能借 public 范围保存。public 图查询不暴露个人目标、学习记录或私人要求。

### 4.2 目标四表候选（未创建；替换r1三表推荐）

| 事实表候选 | 核心字段与约束 |
| --- | --- |
| `learning_path_goals` | `id=goal-uuid`；scope（public/resume:id）；owner_resume_id（私有与 scope 一致、显式级联）；current_revision_id、revision_counter；本机 learner 上下文，不作为公共图的一部分 |
| `learning_path_goal_revisions` | id/goal_id/parent_id/ordinal；schema_version；display_role；status active/archived；固定 graph_release_id/public_base_release_id；要求条目数组（requirement_id、revision_id/hash、review_id、来源 hash、must/nice 权重）；有限 provenance/validity/valid_until；真实用户 confirmed/actor_kind/reviewer_label/UTC；payload_hash。修订不可 UPDATE，普通 DELETE 禁止，仅明确目标/所属简历隐私删除允许同事务级联 |
| `learning_path_goal_receipts` | 活目标命令的request_key、goal_id/scope/action/payload/hash及首次结果；与第四表live键一一对应。目标/owner删除时清除这些内容收据，不能返回被删正文。删除命令自身不保留内容收据，成功时直接留下retired键 |
| `learning_path_command_keys` | `key_digest=SHA256(规范UUID4 request_key的UTF-8)`主键、`guard_schema=1`、`state=live/retired`；无目标ID、scope、owner FK、载荷摘要、时间、姓名、JD或结果正文。live由唯一内容收据解释；删除时只允许live→retired，retired不可UPDATE/DELETE。它是持久防重放安全事实，不是可丢弃派生表 |

要求条目是“选哪些已发布事实及优先级”的业务选择，不复制整幅图或完整简历；引用闭包需语义校验，不能只靠 JSON 字符串 FK。目标 ID 不绑定名称；同名两个目标独立。目标确认不能创建/代替 2A 人工审核，角色“confirmed”也不是用户已确认本提案。目标修订的 graph 必须与当前活动版本一致；旧目标保持历史可读，版本变化返回需重新选择/预览状态，绝不静默升级要求。

写入在短 `db.writing()` 内先执行第4.3节占键检查，再检查owner/目标revision/图头/公共基础/要求/来源，核对确认摘要后同事务写live键、修订和内容收据、更新指针。预览不占键、不生成目标；服务端预览新签发随机UUID4 request_key，客户端不能要求为任意旧键重新签发。确认需要签名预览（绑定该key、action、scope、目标/修订、内容摘要、签发/失效时刻和数据库incarnation）。未知目标的修订确认一律404，不得自动转成创建。来源/图/目标变动409、无半写。删除例外只允许正文级联和键状态单向退役，不授予任意修改历史的权限。

### 4.3 PLAN-2B-003：服务端删除、防重建和全局键契约

**以下为P2B-07待确认的推荐，尚未实现。** 新目标写命令只接受规范小写UUID4随机request_key；用SHA256查询第四表，不依赖客户端停止重试。learning/rating/knowledge/policy/恢复确认等既有命令在原幂等逻辑前增加该表只读冲突检查；已有旧非UUID键仍按原契约读取，仅用其原字节摘要查询，不重写旧事实。旧请求原来合法重试的语义不变，因为一个合法旧键不得同时占为目标键。

占键检查属于新Schema的写入兼容门禁，即使LEARNING_PATH_ENABLED=0仍在其他命令入口和备份/恢复中生效；关闭路径不能释放旧键。读取Schema不支持或占键闭包损坏时拒绝相关写入，不降级为“不查键”。新目标预览Schema不接收客户端指定request_key；所有新键由服务端签发且在确认事务检查碰撞，碰撞409要求新预览，不自动重试写入。

| 当前服务端键状态 | create / confirm / revise / delete / 其他写命令 |
| --- | --- |
| absent | 当前scope/owner、签名预览与全部CAS成立后才可新执行；还必须检查一期、知识、恢复确认键的原全局冲突域 |
| live且唯一对应当前可访问的活目标内容收据 | 同action及同规范载荷取首次结果；不同action/载荷/目标或被其他模块使用均409 REQUEST_CONFLICT，不重新执行 |
| retired | **所有入口统一409 REQUEST_KEY_RETIRED**，不返回原目标ID/正文/操作者，也不尝试按原载荷创建；同payload、不同payload、原create、原confirm、原delete及跨命令都禁止复用 |
| live却缺收据/缺目标，或与其他事实键冲突 | 属闭包损坏，拒绝命令/备份校验，不把它当absent补执行，不自动补造retired记录 |

首次删除G：鉴权及expected revision/CAS通过后，在一个BEGIN IMMEDIATE内收集G的全部内容收据键，将其live占键全部转retired；为当前新Kdelete直接登记retired；删除G/修订/内容收据，返回一次无正文的`{deleted:true}`。第一次响应丢失后用Kdelete重试也返回409 REQUEST_KEY_RETIRED，**不承诺原删除结果逐字重放**。它表示该键已终止，客户端须重新GET目标确认404；不把409当删除失败后再次自动创建。用全新键删除不存在的G返回404且不登记新键。用Kcreate调用delete也因action冲突拒绝，不能消费其活收据。

键检查顺序区分已执行与未执行：严格解析命令及key后，retired无条件拒绝；live只可在当前owner/goal仍存在且可访问、载荷与原收据精确一致时重取首次结果，不执行新确认，因此不要求为已执行结果重新签发预览。即使恢复副本中G确实已存在，live重取也只回当时结果，不新建G。absent才继续验证签名预览的当前incarnation/有效期/CAS并执行。恢复前未执行的旧预览没有live收据，必须拒绝；不能把“旧live结果可重取”扩展为“旧预览可再执行”。

因此“Kcreate创建G → Kdelete删除 → owner和共享要求仍在 → 原Kcreate/confirm载荷重试集合接口”会在**查集合或生成新目标之前**被retired命中，G不重建。普通重启只读同一持久表，结论相同。并发create重取与delete按写锁串行：删除前重取仅返回当时活结果；删除提交后的任何旧键均退役拒绝。删除事务失败则正文/键状态一起回滚，无半退役；重试可按原CAS处理。真正新建目标必须用户发起新预览及新键，不允许系统把旧失败换键自动重发。

整份简历删除也在原同事务删除链中先退役所属所有目标键，再清目标正文/修订/内容收据与私有知识事实；**不保存owner→键列表，不保留scope/goal关联，第四表退役摘要继续占全局键**。旧owner缺失的全新命令404；旧键先统一409且不透露该owner是否存在。第四表无owner FK，不能被级联误删。public目标删除同理；公共图/共享requirement不被删，不能以它们仍存在为由重建G。

### 4.4 凭据留存、备选及恢复边界（P2B-07未确认）

最小凭据只保存随机键摘要、Schema和状态，避免JD/目标/owner/时间/载荷指纹。它仍可能被持有原request_key的一方关联，属于假名化运行痕迹，不宣称匿名化或全部个人信息已擦除。默认数据库生命周期内无限期保留，不按TTL自动清理，owner删除也不清；没有普通列表/导出单键API，public图和日志不暴露键摘要/数量。此项留存及跨owner删除保留必须集中获得P2B-07确认，本轮不批准、更不实际留存真实用户凭据。

推荐第四独立表便于不变约束与备份检验。等价备选是第三张收据表采用严格联合类型：live行含goal/scope/载荷，retired行仅key_digest/schema/state且其余字段全NULL；删内容时转换为retired、不能级联删整行，三表数量不变。备选保留完全相同的键占用及隐私成本，NULL/FK/触发器闭包更复杂。彻底清除所有占键凭据无法在原协议下证明拒绝无限期迟到的旧创建，故不作为安全默认；若用户选择清除，须另审停写、归档和整体更换命令命名空间/拒绝旧协议的方案，不能只清表后继续收旧请求。

完整ZIP必须带占键表，live键对应且仅对应一条活目标收据，retired键不得有内容收据/旧模块同键事实；合法“目标已删、只剩retired”可恢复，不能当孤立损坏或可清缓存。新目录恢复及确认保留这些键且创建新的数据库incarnation，使旧签名预览/cursor失效；恢复后旧retired请求仍409。恢复早于删除的备份可能合法带回当时G/活收据，甚至早于创建的副本不含Kcreate，**不承诺跨时间点恢复的全局删除记忆**。新恢复incarnation会拒绝原创建预览，不能仅凭旧Kcreate+旧载荷无声创建；要在新副本新建必须新用户预览/确认及新键。旧副本原有G的保留属于明确恢复的历史数据，须在恢复确认提示中说明，可再次显式删除。不把旧归档原地合并成当前键真源，不覆盖后来的删除历史。JSON学习合并不含目标/键，不能清空目标占键域。

## 5. 可解释证据与掌握度候选规则

规则名暂定 `path-evidence-v1-proposed`，不能记录为已冻结生产版本。规则输出是 `weak/conflict/developing/unknown/ready_by_rule` 等**规则结论**和足量原因，页面不显示“知识掌握 82%”。FSRS 的 stability、difficulty、phase、due_day 独立显示为记忆/复习证据，不与知识分数加权，不以到期与否证明掌握。

### 5.1 输入与内容资格

证据观察T/D/S在首请求由服务端捕获（第8节T0/D0/S0），连续分页复用该锚点；当前Tc仅用于额外有效性检查，不更换证据截止。时区Asia/Singapore，窗口D-29至D含端点，评分还须occurred_at≤T；精度day的旧事实按原日保留。取sequence≤S的一致快照，验证撤销后再筛窗口；截止后的撤销不影响旧快照，但当前请求须按第8节失效检查。同题同日多有效评分为事实损坏，拒绝而不取最后一条；改分撤销和旧事实原样保留。

可用题目必须有 2A 已发布、已接受且当前可用的题目→知识 covers、权威来源及当前题目存在/归属。学习内容证据资格保守限定为：真实 rating 的 `bank_version_id == 当前被审核题目来源 question_version`，且同 UID、来源可用；若未来存在非空 question_version_id，再校验其指向同内容版本，冲突拒用。跨 bank version 即使可能只是无关题变动，首版也标 `EVIDENCE_VERSION_UNVERIFIED`、不作为当前 ready 正证据；可显示旧评分辅助信息。null 版本、旧布尔事件、退役/孤立题都不能假冒当前知识的已验证正向评分。本轮不新增内容等价算法或回填历史版本；放宽跨版本需新规则及证据。来源精确重定位恢复可用性并不自动让不同 bank_version 的评分通过此规则。

私有 resume_question 尚无独立评分事件/标记，故 `private_evidence=unknown`；source_question_id 只展示公共原题参考，不参与私有题公式。public 知识在简历上下文可使用固定公共基础版本中**公共题本身**的有效证据，并明确来自公共练习；不能写成私有项目或副本已经熟练。不同简历同名/同内容/同源 UID 不继承对方私有证据。

### 5.2 逐题规则、公式和冲突优先级

对合格评分，按 local_day 降序、event_id 升序取最近最多 3 个有效评分日，n 为取到的天数。四级映射 `s(Again)=0, s(Hard)=40, s(Good)=70, s(Easy)=100`，权重从新到旧 `w=[4,2,1]`，`S_q=Σ(w_i*s_i)/Σw_i`；无评分时 S_q=null，不能填 0。保留分子/分母整数，比较阈值用整数交叉乘，不因浮点/展示四舍五入改变分支。不同日确保最少三次，n=3 才是本规则“证据足量”，不声称统计上充分。

| 按顺序命中的情况 | 逐题结论及解释 |
| --- | --- |
| 当前独立标记 mastered 且最新合格评分≤2 或 S_q<60 | conflict；自报掌握与近期低评分冲突，先做诊断，不覆盖任一事实 |
| 当前 weak 且评分已满足下述 ready 条件 | conflict；保留 weak，提示标记/练习证据冲突，不能自动清除标记 |
| 当前 weak（含无评分） | weak；reason 区分可证明归属的 legacy_forget、无归属的当前 weak；不把未知来源标记写成真人标记时间 |
| 最新合格评分≤2，或有评分且 S_q<60 | weak，附 n/稀疏标记；一次 Again 是“该题低反馈证据”，不宣称知识已被验证薄弱 |
| n=3、S_q≥70、最新≥3，且无上述冲突 | ready_by_question_rule；标记空/clear 不等于反证，mastered 仅附加自报说明 |
| n=3、60≤S_q<70、最新≥3 | developing |
| 其余（n<3 的正向反馈、旧反馈超窗、无练习、仅 view、只有旧 checkin、仅 mastered） | unknown，分别给 INSUFFICIENT_RATINGS/NO_RECENT_EVIDENCE/NO_PRACTICE/LEGACY_ONLY/SELF_REPORTED_ONLY。clear 表示清标记，不表示掌握 |

owner/guard 用于说明当前 weak 是否属于 legacy forget；status_revision 仅为快照/CAS 证据，不是掌握程度/时间。旧/导入的 mastered/weak 保留为“当前标记，来源未证实”，不推断实际操作者。标记没有时间衰减，本规则既不猜时间，也不改它；最近评分通过 30 日窗口自然退出。仅旧忘记可以产生 attention 原因，但没有四级评分就没有 S_q。若近期评分因内容版本不明被排除，保留被排除原因，不显示“没练过”的绝对结论。

### 5.3 从题到知识点：覆盖、多个映射及冲突

Q(k) 是指定发布/可用版本中所有 canonical 后去重的 question/resume_question covers 起点；project/requirement covers 不在 Q 中。每题 m(q) 为该上下文所有可用 covers 指向的不同 canonical 知识数。n、S_q、mark、来源资格独立列出；多映射不会复制评分或学习事件。

按顺序：任何题 conflict → knowledge conflict；否则任何题 weak → knowledge weak（明确“关联题薄弱信号”，列出其他相反证据）；否则有仍被断言但因来源/端点失效而排除的题目 covers → unknown/COVERAGE_INCOMPLETE；否则 Q 为空 → unknown/NO_QUESTION；否则 Q 中任一无足量/无资格评分、私有 unknown 或 m(q)>1 的正向证据 → unknown/PARTIAL_EVIDENCE 或 MULTI_COVERAGE_UNATTRIBUTED；否则所有题 ready_by_question_rule 且 m(q)=1 → ready_by_rule；其余 → developing。一个弱题和一个好题不平均抵消；一个多映射题的失败只叫关联风险，成功不能证明所有点均 ready。失效 covers 不提供评分，但保留覆盖缺口，不能因删除薄弱题就使剩余好题自动证明该知识已满足；显式审核撤回后才按新的断言覆盖范围重算，仍展示版本变化。

可显示诊断量 `S_k=min{S_q | S_q非空}`，集合空则 null；它不覆盖上述分支，不展示百分比、不把无评分题放入数值分母。覆盖单列 `有足量且单知识映射的题数 / |Q|`，|Q|=0 显示不适用。只有 `ready_by_rule` 满足先修；unknown、developing、conflict、weak、自报 mastered 都不足以自动跳过。无映射知识点/未被任何有效要求映射的条目作为缺口，不能标掌握。先修/related_to 不传播掌握状态，也不从“学过后续”倒推前置已掌握。

阈值依据：1～4 为既有反馈含义；近期窗口/三日门槛避免把一次自评当稳定能力；负证据优先避免薄弱被平均；多映射保守处理避免能力归因。30/3/4:2:1/0-40-70-100/60-70 都是待审核产品选择，未经本项目真实数据验证，未来改值须新规则/样本版本、同样本对比，不能改旧结果标签。D-007 冻结 C4 的 0.9 与这里的规则阈值无关。

### 5.4 NOTE-2B-001：受限路径、可用动作和推进条件

`ready_by_rule`继续仅由上述证据产生；不新增“已阅读即完成”、手动跳过先修或等价评分。`can_open`表示可打开合法题目，`executable_now`表示本路径祖先门禁满足且有相应练习/诊断入口，`can_produce_new_qualified_rating`表示现有策略/题型支持评分；三者不能混成“完成”。即使能打开，反馈也不必然够三日/覆盖/阈值，路径不自动标完成。

| 产品情形 | 可用的受限路径 / 不可承诺 | 页面候选文案 / 下一步动作 |
| --- | --- | --- |
| fixed、只有旧打卡/查看/自报mastered | 可展示未知/薄弱、完整先修和根节点诊断入口，继续fixed练习/打卡。**这些动作不能产生新四级评分，不能承诺自动ready或解锁后续** | “当前固定间隔模式不记录四级评分，本路径仅提供诊断与补强指引；打卡或自报掌握不会自动完成先修。” 可继续fixed；用户愿意时主动进入已有策略备份/预览/确认界面了解FSRS，不由路径自动切换 |
| fixed但保留过去真实合格FSRS评分 | 仍在窗口、内容版本及覆盖合格的历史评分可以使用，超窗会回unknown；fixed自身仍不能补充新评分 | “此结论来自历史评分；当前固定模式不能更新四级证据。” 不删除历史，也不把当前fixed解释成历史评分不存在 |
| 私有题，不论公共策略fixed/FSRS | 所属scope内仅阅读/来源/补题与缺口；can_produce_new_qualified_rating=false。阅读和公共原题评分都不能证明私有副本ready，含其unknown的全覆盖知识可能持续阻断 | “此私有题暂无独立评分；阅读及公共原题反馈不计入本题掌握证据。” 可阅读、修正来源或人工审核映射；确需私有评分单列未来需求，不能生成反馈或借用公共UID |
| 私有上下文中的公共题 | 以公共题真实UID及当前策略练习；合格反馈只证明公共练习，不授予私有副本/项目状态 | “公共练习证据，未证明私有副本已掌握。” 更新后重算，仍展示剩余私有缺口 |
| 无题、未知或继承先修阻断 | 无题study_gap；未知根可diagnose/阅读但不保证能评分；后续blocked可从一期独立浏览，不能在路径上显示已解锁 | “缺少可验证证据/题目，请先补充所列前置。” 补来源/映射仍须审核；页面动作不改学习事实 |

受限用户流程不等于自动推进闭环。验收须分别演示fixed-only不ready、历史合格评分按规则读取、私有阅读/公共评分不ready、可打开与先修可执行/能评分分离；文案和API原因一致。UX201～204为未运行设计候选。P2B-02/03未确认前不假定用户接受长期unknown体验。

## 6. 路径生成、稳定排序和一期隔离

规则r2暂名 `learning-path-v2-proposed`（r1候选未冻结，旧名仅历史）。先在授权范围验证完整发布闭包及**全部保留断言**（包含停用/失效边）的身份、端点、合并、重复和 DAG，再计算当前可用图。不能先过滤停用/来源失效而把环藏起来。损坏/循环/未知规则返回 `GRAPH_INVALID`，不输出看似可信的部分路径；一期入口仍可用，错误仅含当前授权身份。

1. 读取目标固定图版本；public 取该公共版本，private 同时取该简历 release 及其 pinned public_base_release 的公共图。私有 prerequisite/related_to 仍只在同 scope，禁止合成跨范围先修。目标版本/私有公共基础不是当前活动版本时返回 `GOAL_GRAPH_STALE/PUBLIC_BASE_STALE`，只供历史查看，不给当前可执行结果，不把旧图和新公共图拼起来。
2. 仅已确认要求经**当前可用 covers**到达的知识点为岗位种子 R；must 权重2、nice权重1，同知识点多个要求取最大权重，保留全部要求原因。无 covers/只有候选时输出 UNMAPPED_REQUIREMENT，不从要求文字、目录或项目相似度补边；其余有效要求可生成明确标“部分覆盖”的路径。来源过期/撤回的目标整体不可执行。
3. prerequisite方向仍为“先修→后续”。从R反向遍历全部有效先修，多个直接前置为AND；得到完整闭包H，包含ready节点及其全部祖先，先不删任何ready节点。W(v)为可达岗位种子的最大权重。节点本身evidence_state=ready_by_rule与其祖先是否满足分开；后续ready不能证明祖先满足，不能据此停止遍历。
4. 可用性过滤掉的已断言 prerequisite 若指向闭包中的节点，必须显示 UNAVAILABLE_PREREQUISITE/具体失效原因，并将该后续及其后继标为有未解析前置；不把删掉的边当作没有前置。撤回是明确移除断言，不沿用其旧先修；无边不代表已验证图完整。断连但被要求直接覆盖的节点作为独立分支；既非 R 又非其有效祖先的薄弱/related 节点不进入岗位路径，可列“本目标之外”但不计路径收益。
5. canonical 合并按指定 release 解析，不改旧 ID/事件。相同知识点只输出一节点，保留原引用→canonical 链及各要求原因；同一题 UID 不合并学习历史到另一个 UID。合并形成自环/重复/循环必须拒绝，不静默丢边。停用 canonical 的 covers/先修/related 均按 2A 排除并报告，不自动追加撤回。
6. **PLAN-2B-001：在完整H及其原已审核有效先修边上运行稳定Kahn，再仅从最终待学步骤中省略ready节点。** 就绪堆键`(-W(v),severity(v),canonical_id)`，severity为conflict=0、weak=1、unknown=2、developing=3、ready=4；ready仍参与入度、出边释放和完整拓扑位置。先得到full_order，再按其原序过滤ready得到pending_order；不对“闭包减ready”的诱导子图重排。ID按Unicode码点，同名不影响排序。可展示由原审核链推导的传递约束，但**不写A→C新事实边**，保留原A→B→C证据。
7. 对每节点取可用 Q(k)，题目候选排序 `(due_rank, question_severity, due_day_or_9999-12-31, question_kind_rank, stable_question_id)`；due_rank 到期/逾期=0、无计划=1、未来=2；question_severity 与上同，ready=4；global=0、private=1。到期信息来自**实际当前策略**，不假定 FSRS 已启用。每节点最多一主入口；全路径按 `(scope,kind,id)` 去重，同题覆盖后续点时引用首次入口，不复制练习或推断先修完成。所有被覆盖知识点和原因保留，不能用题名/公共来源 UID 去重私有副本。
8. 对H中每个v计算`blocked_by(v)=所有通过有效已审核先修可达v、且自身非ready的严格祖先`，去重并按full_order排序，不能只看直接前置；`blocked_by_unavailable(v)`收集第4步在v及其祖先处发现的失效先修断言并向后继继承，含端点/边修订及原因。ready节点也显示两类阻断，不因省略步骤而清除；它仅表示本节点证据ready。executable_now须两阻断集合均空且有合法练习/诊断入口：公共unknown/conflict为diagnose、其他为practice，fixed可练习但不能评分；**仅私有阅读入口为read_only_gap，can_open=true而executable_now=false、不能评分**。无题study_gap且不可执行；有阻断为blocked，仍可列合法planned_question/缺口，不能因题目已被推荐而解锁。用户真的产生合格事实后重算；related_to/项目只附注。

具体r2静态例：A未知→B ready→C薄弱且C为目标，full_order=[A,B,C]、pending_order=[A,C]；A可诊断，C的blocked_by=[A]、direct_prerequisites=[B]、executable_now=false。原因DAG保留pAB/pBC及B的ready证据。多个ready中间节点同理；共享祖先只输出一次，每个后续仍继承它；多前置AND保留全部未满足严格祖先。若A的前置来源失效，该失效也经ready的B向C继承。独立浏览一期仍可用，不能把浏览授权写成路径解锁。

输出含canonical/original ID、精确修订、full_order/pending_order位置、evidence_state/证据排除、direct_prerequisites、要求修订、完整原因DAG（原边ID/revision/source/review，含省略ready节点及证据）、blocked_by/blocked_by_unavailable、题目或缺口、can_open/executable_now/can_produce_new_qualified_rating及due overlay。多前置展示全部严格祖先阻断，DAG共享节点去重但保留全部边；UI可折叠，不能只展示最短一条原因链。对前置图无未满足祖先且本身ready的目标可无待学步骤；若目标本身ready但祖先未知，祖先仍待学且目标旁显示继承阻断，不宣称整条目标已完成。

与一期：到期队列仍按原 due_day/UID 独立完整排序，包含已掌握题及孤立历史；路径只是额外建议，公共题若也到期可双处标识，不能从一期队列扣除。推荐/点击/读状态不写评分、不自动 checkin、不更改调度配置、到期日或 C3；fixed 练习仍走 fixed，不能为收集评分自动启用 FSRS。用户主动反馈之后依据原事务重算，再刷新路径。完整路径分页采用输入摘要绑定 cursor，不设每日截断；产品若选每日预算须另给新规则、超额/前置断裂行为和对照，不能截一期队列。

## 7. 公私边界、来源失效与删除

| 变化 | 路径行为 / 保留边界 |
| --- | --- |
| 候选新修订/AI 提议 | 不进入输入；已发布精确修订仍按原版本读取。候选本身不使已发布结果被新名字替换 |
| 题目改答案/来源失效/退役/snapshot_only | 复用 SOURCE_STALE/QUESTION_RETIRED 等观察；排除对应题目练习及正向证据，保留历史原因。先修证据失效不能当无前置；没有可用题输出缺口 |
| 停用/合并/撤回/关系回滚 | 精确 release 决定 canonical/断言；活动版本改变旧路径失效。旧事实保留；回滚后仍查**当前来源**，不保证原路径恢复 |
| 公共头变化 | public 目标 GOAL_GRAPH_STALE；私有目标 PUBLIC_BASE_STALE，不自动重基，不偷换新名称。用户在知识管理明确重基审核发布后，新目标修订显式确认 |
| 私有题编辑、移主、删除 | 按同 resume/id/规范版本/完整内容 hash 重查；失效排除，旧审核摘录按 D-015 保留同简历；不能借另一简历或公共原题替代 |
| 精确恢复原私有内容 | 其他版本/来源/审核条件仍满足才重新可用；2A 内容 CAS 不保证观察已消失的中间编辑，2B 不夸大为完整变更审计 |
| 单独删除目标 | 同事务退役全部相关命令键及本次删除键，删除目标/修订/内容收据；最小无内容占键继续保留（P2B-07待确认）。清页面结果，不删除共享2A事实或学习事件；旧create/confirm/delete均不能重建G |
| 整份简历删除 | 先退役所属目标键，再同事务清所属目标正文三表、私有knowledge及简历数据；不保留owner/目标→退役键关联。第四表无内容占键仍全局占用，须明确提示；公共及其他简历不动，迟到结果废弃 |
| ZIP/自动 SQLite 备份中旧私有内容 | 不随当前删除自动清除，沿用 D-015 明确提示；恢复可能带回历史内容，须新目录及本次恢复确认。公开证据仅保存合成私有样本，不复制真实简历 |
| 功能关闭 | 建议 `LEARNING_PATH_ENABLED=0` 关闭目标/路径入口，保留事实和备份/恢复语义校验。`KNOWLEDGE_ENABLED=0` 时路径也不可用；一期、已存知识事实和 FSRS 保持 |

scope 先校验再查询，公共路径不得含任何私有对象/计数/错误提示；私有 A 只能取 A 和固定公共基础，不能取 B；个人学习状态属于本机 learner，不能被解释成公共图属性。未来扩为多用户要新增认证和 learner 隔离，本提案不作多用户安全承诺。端点/版本/目标越权统一 404/脱敏错误，不暴露存在性。普通日志仅 run_id、状态、版本 ID 和脱敏错误，不存 JD 原文、简历、题目答案或整份路径。已允许保存的私有运行证据只在本机受控位置，跟随 owner 删除，不进公共文档。

## 8. 可复现输入、快照、并发与缓存

建议服务用同一显式 `BEGIN` 只读快照复制：目标修订/确认及来源生命周期；公共/私有活动头和指定 release/hash、绑定端点/review/收据闭包；当前 catalog/question 版本与来源观察；精确私有内容存在性/归属/hash；学习事件截止 S 与完整事件集合 hash；当前标记/owner/guard/status_revision 摘要；实际 policy revision/profile_id/config_hash/完整配置；规则、规范及适配/投影版本。事务外计算，不在计算中读新数据库/系统日期/调用网络。

每次输出path_run_id（文档run之外）、input_digest、goal/revision/要求、graph/private/public-base/current-public版本、catalog/来源观察hash、event_cursor+events_hash、有效事件hash、mastery_snapshot_hash、实际policy/config、规则/代码身份。首请求捕获一次T0/D0，后续页**沿用签名锚点T0**，另捕获当前校验时刻Tc；不能每页用Tc替换T0后比较旧摘要。C4只是已批准配置引用，不推断当前已启用。

**事件游标不是完整回放能力。** 当前显式标记可覆盖、私有内容可编辑、源可删除、manual 无外部时效历史；仅靠“事件截止 S + 旧图 ID”不能还原旧标记/来源。复现需保留实际使用的脱敏输入快照/合成 fixture；真实私有数据未授权归档则只保摘要并声明“缺输入，无法独立回放”，不补造。历史回放模式标为 snapshot-replay，不作为当前可执行路径；当前请求一律重查存在性和来源，不能从历史快照复活已删除内容。

同输入、同规则/代码、同参数和稳定ID下规范结果一致；随机path_run_id、Tc/响应产生时间不纳入规范结果摘要。集合排序、null、日期、整数比较及Unicode顺序固定；临时测试ID映射也冻结。以下是`path-pagination-v1-proposed`，未实现、未冻结。

### 8.1 PLAN-2B-002：服务端锚点、摘要及cursor字段

首个compute请求只接受scope、goal/revision、规则和page_size等当前选择，**不接受客户端T、D、S或离线input快照**。服务端在一致读中捕获T0、D0及窗口[D0-29,D0]、全事件截止sequence=S0和事件原始集合hash。将用于结果的完整事实快照以T0评价，得到`input_digest=SHA256(canonical(snapshot+T0+D0+S0+规则参数/版本+代码版本))`。精确T0确实在摘要内；后续页重用同一T0而不是重取。

同时生成`validity_fingerprint=SHA256(canonical(current-validity-material))`：包含本机learner/scope权限绑定、owner存在性及归属、目标存在/修订/状态/要求/validity/valid_until、所有相关图活动头与公共基础、当前源存在性/归属/完整内容观察、catalog版本、全学习事件集合hash与实际最大sequence、当前标记/owner/guard摘要、实际policy/config、规则/代码/功能状态、数据库incarnation、当前本地日/窗口边界及**时间资格掩码**。掩码是同一完整事件集合在Tc下的occurred_at资格、目标是否已过valid_until；不放Tc原始字符串。它使“只是04:00→04:01、没有资格边界变化”仍相等；若原先已有未来发生时刻事件在这一分钟变成可计入，即使无DB写入也会失效。窗口规则版本或时区变化同样改变指纹。首请求V0在T0评价；后续当前V(Tc)须等于V0。

服务端先构造完整规范pending_order/原因/选题，得到`result_digest`和total_count，再切第一页。无持久快照/缓存；后续每页在当前一致快照中重查权限和V，相等后用T0/S0重新构造同一结果并核对input_digest/result_digest。不能只凭cursor中自报的摘要或只查最大sequence认定没变。若快照不能重建，拒绝并重开，不沿用客户端旧数据。

cursor为严格canonical JSON载荷加标准库HMAC-SHA256签名（base64url，无正文）：`cursor_schema=1,key_id,db_incarnation,anchor_id,learner_binding,scope,goal_id,goal_revision_id,T0,D0,timezone,window_start,window_end,S0,events_hash,input_digest,validity_fingerprint,result_digest,rule/config/code_refs,page_size,next_offset,total_count,issued_at,expires_at`。所有字段均被签名；next_offset是pending_order下一位置，不是数据库offset，ready节点不占位置。绑定page_size，下一页不可改scope/目标/规则/页长。拒绝未知字段、重复JSON键、非canonical/无效签名/越界offset，不信任客户端自行改T0/input_digest。载荷仅版本和不透明ID/hash，不含JD/标记/答案；hash/ID仍属可关联数据，POST及日志不记录cursor。

签名密钥建议从专用本机配置注入（至少256位），不进入普通日志、JSON/ZIP或仓库；未配置时路径capability明确不可用，不使用固定默认秘钥。key_id轮换或配置丢失使旧cursor/未执行预览返回409 CONTEXT_CHANGED，重新开始；正常重启密钥及incarnation相同可继续分页。数据库incarnation为独立不透明安全元数据，初次启用登记、普通重启保留；完整恢复时与fresh pending同事务换新，不能继承源副本签名上下文。可放明确内部AppSetting键，**不是用户偏好/目标正文/派生缓存，学习JSON不导入导出该键**；须在未来协议校验中明确，不假设现有reader已支持。占键表不随incarnation轮换清空。

### 8.2 正常分页与当前复查

建议expires_at取`min(T0+30分钟, D0下一本地午夜, 非空valid_until)`，到达边界即失效；30分钟为P2B-06待审产品上限。Tc不得早于T0（校时回拨拒绝PAGE_CLOCK_CHANGED）。正常例：路径[A,B,C,D]、page_size=2，T0=04:00首段[A,B]，04:01提交原签名next_offset=2且V不变，返回[C,D]、next_cursor=null；input_digest及result_digest均不变。连续使用服务端next_cursor形成互不重叠的区间[0,2)、[2,4)，无遗漏；重复提交同一cursor返回同一段，客户端按anchor_id/offset替换该段，不重复追加，也不生成学习事实。

每页步骤：严格解析/验签与上下文匹配 → 当前scope/owner/goal权限存在性（缺失404）→ 当前Tc/有效期/日期/资格检查 → 新一致快照算V(Tc) → 相等则用锚点重建同一input/result摘要 → 切片 → 返回前再次短读校验权限、V和时间边界。最后复查也不把Tc写回T0；相同日且纯时间变化不因精确Tc不同失败。锚点有效也不允许历史T绕过现在的来源、权限或删除；历史回放是离线设计/未来专门回放，不接受到current compute入口。

错误优先级固定：非法格式/可验证key_id下MAC错误为400；已退出支持的key_id或incarnation不同为409 CONTEXT_CHANGED；随后当前权限/owner/goal缺失404；目标已过valid_until/撤回优先于分页时效；D/窗口跨日及校时回拨优先于cursor自身TTL（即午夜同时达到expires_at时返回PAGE_DAY_CHANGED）；再检查TTL、图版本与其余V差异。错误不附私有历史内容。此优先级也用于返回前复查，避免同一输入在不同页随机报不同原因。

| 变化 | 返回 / 后续动作 |
| --- | --- |
| 纯请求时间增加，同D/窗口、未过expires/valid_until且所有V材料不变 | 正常下一页；保留T0/S0/input_digest，不因Tc精确值变化重开 |
| cursor篡改/伪签名/改offset或请求绑定字段 | 400 CURSOR_INVALID；无结果，客户端丢弃并可从第一页重新发起；不能按被篡改T查询 |
| 新评分/撤销/导入事件、标记即使同值revision变化、策略/配置、来源、catalog或目标内容改变 | 409 PATH_INPUT_CHANGED；清全部旧页。goal仍可用时用户刷新从第一页新锚点开始，不拼旧页；全库事件摘要保守地使无关新事件也失效，不声称只影响相关题 |
| 图头/公共基础变更 | 409 GOAL_GRAPH_STALE/PUBLIC_BASE_STALE；先按2A显式审核发布/更新目标，再从第一页开始，不自动重基 |
| owner/goal已删或权限丢失/移主 | 404，不回历史片段；清本scope所有页；不自动创建替代目标 |
| 午夜导致D/窗口改变、时区/窗口规则变化、校时回拨 | 409 PAGE_DAY_CHANGED/PATH_INPUT_CHANGED/PAGE_CLOCK_CHANGED；目标仍有效时从第一页以新锚点开始 |
| Tc达到valid_until或目标expired/withdrawn | 409 GOAL_SOURCE_EXPIRED/GOAL_SOURCE_WITHDRAWN；更新并确认目标前不返回路径；不以旧T0继续 |
| 未到目标过期但cursor达到30分钟上限，或重启后密钥轮换、完整恢复换incarnation | 409 PAGE_EXPIRED/CONTEXT_CHANGED；确认恢复且目标仍可用时从第一页重开；普通重启上下文未变不拒绝 |
| 目标valid_until字段改动，即使尚未到新/旧截止 | 目标修订/指纹变化，409 PATH_INPUT_CHANGED，从新目标第一页开始，不能延长旧cursor |
| 第一页/任意下一页计算后发生并发变化 | 最后复查按上述错误拒绝该页；无部分成功结果。复查之后的变化仍可能发生，显示截至T0，激活/打开题目前重新当前校验，不承诺推送级瞬时一致 |

删除/切scope即时清页并用响应序号丢迟到结果；失败不无限自动重试，不静默换新锚点拼接。原因DAG可跨页引用省略ready节点和其他页祖先的ID/证据，输出当前页所需完整原因闭包；不能因祖先在前页就把blocked_by隐藏。PG201～214为这些规则的设计候选，不是已签发cursor或运行验证。

首版按请求计算，无持久路径/知识掌握缓存，不用 AppSetting 偷存派生结果。内存只保当前授权页面结果，不跨 resume/用户/版本复用；删除/切换/关闭/恢复清空。若未来证明性能需要缓存，必须单独审批键：learner+scope+owner 存在性+目标修订/要求/validity+graph/public/current head+所有来源观察/私有内容+event 集合及游标+标记摘要+实际 policy/config+T/D/窗口+规则/代码版本；任一失效即丢弃，删除必须清缓存原文。缓存可删除重算、不能独自证明权限，命中仍鉴权。没有基准不新增缓存表。

## 9. API 与页面责任（全部是候选）

| 接口 | 输入 / 输出 / 边界 |
| --- | --- |
| `GET /api/learning-path/capabilities` | enabled/schema_ready/rule_version/restore state；不创建目标/状态 |
| `GET /api/learning-path/goals?scope=`、`GET /goals/{id}?scope=` | 只列本范围目标与精确修订及可用性；不是所有公共图读者的学习画像接口 |
| `POST /goals/preview`、`POST /goals/confirm` | 预览由服务端签发新request_key和绑定action/正文摘要/incarnation/有效期的签名预览；confirm原样携回并真实确认，禁止客户端用任意旧键取得新预览。执行前先查持久占键；retired统一409，不重新创建 |
| `POST /goals/{id}/revisions/preview`、`POST /goals/{id}/revisions/confirm` | 同契约用于目标变更/归档；不更新旧修订，不自动发布知识事实 |
| `POST /goals/{id}/delete/preview`、`DELETE /goals/{id}?scope=` | 真实删除确认绑定revision及服务端新键；事务内退役全部旧键/本次删除键再删正文三表。首次deleted=true；旧键retry统一409 REQUEST_KEY_RETIRED；全新键访问不存在目标404，不擅自登记凭据 |
| `POST /api/learning-path/compute` | 首次：scope、goal/revision、规则、page_size及可选期望版本，禁止客户端T/D/S；继续：仅cursor及相同绑定选择。响应含anchor_id/T0/D0/S0/input_digest/validity/result_digest、offset/total_count/next_cursor及当前checked_at；签名字段/校验顺序/错误见第8节。纯读POST、no-store；pending仍由原门禁阻止 |

正常结果 `status=complete/partial/blocked`，包含第 6/8 节版本和每项原因；422 用于非法 Schema/图损坏，409 用于旧版本/策略/来源变化及待恢复，404 用于不可访问资源，disabled 返回明确不可用而非空成功。输入拒绝 NaN、未知字段、未知规则和过量 ID；暂建议上限 100 个要求、5000 节点/20000 边，超限 `PATH_SCOPE_TOO_LARGE`，不截断图伪装完整；上限属实现防护建议，首次实测后可版本化调整，非性能承诺。

上述complete只表示本次路径生成/覆盖结果完整，**不是学习已经完成或用户可自动推进**；另返回progress_mode=rating_supported/diagnostic_only/read_only_gap及逐步能力。fixed-only显示diagnostic_only，私有只读步骤显示read_only_gap。CLIENT_ANCHOR_NOT_ALLOWED为首次请求含历史T/D/S的422；分页400及各409的优先级按第8节，不用空成功掩盖失效。签名确认预览建议与cursor同样最大30分钟且不越目标valid_until/本地日边界；已执行live结果重取按第4.3节例外，删除退役键无此例外。

页面职责：scope/目标与锚点始终可见；按第5.4节明确fixed/私有受限文案，分别显示可打开、先修可执行和能否评分；ready仅是本节点证据，继承阻断不能隐藏。按anchor_id/offset管理分页，重复响应替换而非追加；失效清全部页，重开不拼接。要求状态、原始标记、近期评分、记忆状态分层；来源/多前置DAG可展开。删除确认说明内容移除、最小占键留存及旧备份保留，退役键不显示正文。人工接受不能默认勾选；不前端复算权威规则。当前页面不改动。

## 10. 迁移、格式兼容与回退设计

本轮不创建迁移。P2B-05/07确认后候选0011/parent0010，实施前重新核对head顺延；推荐显式DDL建四表与live/retired不变约束，独立metadata，不改旧迁移/0007，不回填自动确认、不增加路径/掌握缓存。内部数据库incarnation安全元数据初始化与业务候选分开，普通重启不轮换。若选三表联合Schema备选须用另一冻结结构资源，不能同head同时接受两种实际结构；最终只能选择并验收一种，不由实现者静默切换。

迁移前停相应写入，用现有backup API唯一快照并验integrity/FK，失败不迁移，不复制WAL主文件替代。未来临时库覆盖空库、0009/0010升级、故障事务/重试、四表闭包/退役触发器及全部既有表hash（含2A九表）；历史43表数字不充当新保护范围。旧迁移/结构资源、C4、依赖不变。

JSON v3保持现有学习范围及v1/v2兼容，不放JD/目标/占键/cursor/incarnation，不通过preferences夹带业务或安全元数据；导入不清占键、不激活目标/图/策略。备份页说明目标及最小删除凭据只随完整ZIP保全。目标/键变化仍参与全库target_digest，使旧导入预览409；不得扩张顶层字段或放松严格校验。

ZIP保留容器v2，候选0011使用reader-v5，能力为原三项学习能力+knowledge-relations-v1+`learning-path-goals-v2`，明确包括占键和新incarnation恢复契约。r1的goals-v1从未冻结/实现，无合法生产归档可迁移；不声称读取任意假想r1备份。0009/reader-v3、0010/reader-v4及旧ZIP1分支保持原样。新head/真实结构须被旧reader拒绝，不伪装0010交旧程序写。密钥不入ZIP，恢复使用本机配置及fresh incarnation使源cursor/预览失效；keys表按原值恢复而不随incarnation清空。

导出快照、恢复staging发布前、确认写事务三入口统一验证真实结构、integrity/全库FK、学习/2A闭包，以及目标引用/确认/收据/owner与占键闭包：每个live键有唯一合法内容收据，retired键无正文/关联也无旧模块同键；未知Schema/伪live缺收据拒绝，合法仅retired行可恢复且不能删。目标旧图/JD过期/来源删除是合法历史，不误拒全备份。新restore_id/pending跨重启，fresh incarnation不复用旧预览；路径/链接/容量/图片/恢复键门禁保留，确认前不compute，失败仍pending，不重基/改策略/造评分。

有目标事实或**仅余retired占键**都禁止降到0010删表，优先同版关路径；四表均空且符合原门禁才可受控降级，不能以“正文已删”清安全事实。空表降级还须移除不再支持的内部incarnation元数据以保证旧reader语义，先保全/演练，不动旧迁移。恢复旧时间点的删除记忆边界按第4.4节明确提示，先保全当前完整副本，恢复新目录不覆盖。关闭路径/knowledge不关闭备份闭包校验，历史学习/FSRS独立可用。

## 11. 连续内部检查点与验收

以下仅供将来完整实施授权后连续执行，当前全部未开始。先基线后改动，有缺陷修复则保留原失败/新通过；没有旧路径实现的功能不编造“修复前通过率0”。每点测试均限定隔离公开/合成数据，不操作正式库，不为常规实现选择反复请求用户批准。

| 检查点 | 交付物 / 依赖 | 计划测试与验收 | 回退 |
| --- | --- | --- | --- |
| B1 输入与版本契约 | 依赖2A，严格DTO/快照适配、样本 id-map、来源/版本/mark边界；冻结独立代码与数据摘要 | P01、N01～N09：只用发布成员、候选不替换、private public-base完整拼装、manual不冒充在招、未知版本降级、同输入稳定；GET/compute无写。验收输入可独立还原 | 关闭适配/入口，无学习写入 |
| B2 证据规则 | 依赖B1，证据DTO及受限模式能力 | E01～E13、UX201～204：原阈值/评分兼容外，验收fixed打卡/自报不能新ready、私有阅读/公共评分不能归因、历史评分及可打开/可执行/能评分分层，页面措辞一致 | 停规则输出，不改事实，不自动切FSRS |
| B3 图路径与选题 | 依赖B1/B2，完整闭包拓扑/过滤、严格祖先阻断与原因DAG | G01～G14、G201～205：单个/多个ready中间节点、共享祖先、多前置AND、失效先修经ready继承；顺序及每步executable_now/blocked_by精确断言，ready不删除约束、不新增事实边 | 关路径，2A/一期独立 |
| B4 目标事实和恢复 | 依赖B1，推荐四表/目标命令签名/占键及ZIP闭包 | L01～L12、DEL201～213：删除后旧create/confirm/delete和跨命令拒绝、服务重启/owner删除留存、并发原子、仅retired备份/恢复/禁降级、旧副本恢复fresh incarnation；正文与安全凭据分别核对 | 同版关闭，保留占键；四表空才可演练降级，不覆盖旧证据 |
| B5 API/前端闭环与分页 | 依赖B3/B4，无状态签名cursor/当前指纹/页面片段管理 | C01～C09、PG201～214：正常多页、纯时间、重复页、签名/T/offset篡改、事件/标记/目标/图/策略/owner/日/expiry/未来事件资格变动、重启/恢复；失效不拼页。Chrome分别展示可推进公共FSRS及受限fixed/私有流程 | 关入口/清页；不删除安全事实，不改学习 |
| B6 联合回归与人工验收 | 依赖前五点，独立证据、同样本基线/候选表、人工结果另档 | 现有knowledge/review/resume/sync/backup/restore及六ACC；一期200UID逐题memory/due/C3一致（固定锚点与参考hash），全部旧事实/配置摘要不变；全量后前端、类型/构建、Chrome组别分报。人工原因链见下，未齐如实缺口 | 关闭路径/选择前一规则，保留原验收和失败样例，提交统筹不得自批 |

本轮[场景v2](2b-path-scenarios-v2.json)追溯原58条并新增36条，共94条；v1原字节不变。v2继承项附原文件/逐条hash及修订说明，G01的D阻断按严格祖先由[C]明确为[A,B,C]；删除/分页旧契约以r2附注替代，不冒称原v1就是新规则。所有预期均AI设计候选、未运行、待人工审核。一条可扩多个有意义用例，不等于测试通过数；不得删旧断言或把缺私有样本计通过。

人工原因链审核与程序测试分开：用户在另版审核包中看到精确目标/图/证据/规则及完整多前置原因，分别标目标相关、先修方向/完整性、薄弱措辞、可执行顺序、缺口诚实性为 accept/reject/request_changes/无法判断并给理由。至少覆盖正常有题、多前置、unknown/冲突、无题与版本失效、公私各一组；不足来源则保留空图/缺口，不伪造先修。工程 test_simulation 能验证流程，AI 的预期只能候选，不算真人标签/黄金集。用户批准规则也不等于逐条接受场景。

## 12. 测量计划与证据保留（全部未执行）

沿用 PLANS 3.4，只选三项主指标；所有本轮数值结果为**未测量**，功能实现前基线“不适用”。历史D-017数字只说明依赖，不进入本轮前后表。

固定解释基线 `direct-requirement-v1-proposed`：与候选使用相同已确认目标、发布/来源/学习快照、相同逐题/知识证据规则、相同权重及选题去重；仅列要求直接 covers 的未 ready 知识，按 `(-W,severity,id)` 排，不扩先修，不用 related_to。输出也完整报告缺映射/失效/私有边界。该基线目前只有算法说明，未来需编写独立小函数并与候选同时运行；不是现有产品已有能力，也不是“零推荐”。以相同证据规则隔离“补齐前置和拓扑”的差异；若评估证据规则变化，另冻结对照、一次只改一组参数，不能把两种变化混算。

| 主指标 | 样本/单位/分子分母 | 未来成功标准与限制 |
| --- | --- | --- |
| M1 安全与事实保持 | 固定场景v2逐条断言，passed/failed/skipped/errors分报，单位条；另200UID及全既有事实表hash，单位UID/表 | 完整祖先顺序/阻断、正常分页无重漏且纯时间不误失效、删除后旧请求不重建、受限产品措辞等必需断言全符合；无越权/事实变动，200UID memory/due/C3零差异。v1与v2分母不同不算提升率；本轮未运行 |
| M2 岗位先修缺口表达完整性 | 对人工确认的固定图和要求，人工列必需祖先中未ready且应显示的集合H；分子为正确出现在路径或明确阻断/缺口的H项，分母为H条目数，空集不适用；保留遗漏/多余/顺序违例，单位项及比例 | 同样本下候选100%表达、先修顺序违例0、must遗漏显式报告；无差异也保留。未审核合成H只用于设计断言，不能报告为真人路径质量 |
| M3 人工原因链审核 | 固定审核包每条链逐维accept/reject/request_changes/无法判断/未审核条数；已给决定/总条数单列，单位条；首轮建议至少6条链，真实与合成分层 | 范围内每链有真实审核记录，待执行链无未解决的错误来源/前置/私有泄露；歧义修订新样本后重新审核。不从小样本外推准确率，不将AI预期作标签 |

图与要求来源：本轮 JSON 的合成 fixture + 公开三题 UID/文件摘要 + 既有真人审核包身份。人工包先补来源与确认再冻结新数据版本；不得在 v1 原文件回填假标签。D-017 的真人关系标签不自动变成 M2/M3 路径标签。200 UID 取现有两个 fixture 和 `test_review_public_reference.py` 的同锚点 `2026-12-31T15:59:59Z`，不将未来日期当本轮真实行为；既有参考全文 SHA 为 `9445e35d63f7757380c5a1bad5a5487fa317c35abc3fd47e10d9140b8a8f01d4`，未来同时比较原文件与逐字段，若输出序列化变化须解释，不重写旧证据。

| 对照项 | 单位/样本 | 固定基线 | 候选规则 | 差值 / 证据 |
| --- | --- | --- | --- | --- |
| 产品路径功能 | 固定v2输入 | 不适用（当前无实现） | 未实施/未测量 | 不适用；本提案及JSON |
| M1契约/200UID/旧表 | 场景/UID/表 | 未运行/未测量 | 未运行/未测量 | 未测量；未来JUnit、逐项JSON、hash |
| M2先修表达 | 固定审核图H | 未测量 | 未测量 | 未测量；未来两份原始路径/遗漏列表 |
| M3人工链评价 | 同审核包/分层 | 未审核/未测量 | 未审核/未测量 | 未测量；未来用户原回复/精确版本 |
| 真实学习效果 | 真实随访用户/时间 | 未测量 | 未测量 | 未测量；本轮无随访，不能以合成模拟推收益 |
| 业务延迟/资源/成本 | 同固定规模 | 未测量 | 未测量 | 未测量；无外部模型调用，不把未调用成本填0当优化 |

学习效果需要未来明确授权的真实练习随访、相同口径的后续反馈/负担数据及混杂说明，本轮只设计功能与人工路径评价；不能据节点减少、排序改变或测试增长宣称记忆/效率提升。

没有性能优化目标，默认不测；若实施发现交互延迟问题，先固定公开图规模（建议100/1000/5000节点、边不超4倍）、有效评分数量/源类型、单并发、关闭缓存、固定Python/SQLite/代码/规则，基线候选各预热3次再各测10次（交替执行防顺序偏差）。分别记录预热与全部10次（含失败）、阶段耗时（快照、校验、证据、图、编码），报告原始值/中位数/min/max；少量样本不宣传P95，套件/应用启动/迁移耗时不算业务接口延迟。没有授权不实际执行，没有证据不以该设计上限承诺延迟指标。

未来每次新 `app/artifacts/2b-implementation/<run_id>/`，基线和候选分子 run_id；存环境白名单、工作区文件hash/commit、输入原始JSON及hash、ID映射、schema/目标/要求/审核集/图/公共基础/来源/事件/mark/policy/C4/规则版本、T、随机和缓存/并发设置、命令/stdout/stderr/退出码、原始路径及失败、JUnit/JSON/CSV/截图，模型/Prompt填写不适用。每项前后表保留单位、分母、差值、证据和适用范围；只有相同分母且非零才计算相对变化，百分点与百分比区分。丢输入不能重现则标缺基线，不覆盖原失败、旧D-016或历史封存。私有输入另受控，不进入公开报告。

## 13. 本轮交付及停止位置

r1原始提案及本轮八项必要输入已在编辑前复制到新run的inputs，含原字节摘要。当前只修订本提案为r2、新增场景v2，PLANS只追加“2B提案已修订，待统筹复核；未实施”及两项交付引用；v1和D-018审核文档/证据均不改。未修改应用/仓库测试/迁移/依赖，未安装、启动、执行测试/算法/实验/迁移、连接数据库、调用模型或暂存提交Git。

新证据目录：`app/artifacts/2b-revision/20261201T1508580448305Z-2b-r2-368208b7/`。inputs.json/inputs保留r1和D-018输入；source-before/after.json比对既有文件，revision-map.json对应四项意见；delivery-index.json记录未执行与交付摘要；manifest.json及独立checksums封存正文，run外另存静态核验。原r1 run `20261201T1432233055828Z-2b-proposal-77cb62f0`、D-018 run与所有旧证据不覆盖。JSON解析、引用及摘要核对只是文档静态检查，不能登记业务通过；本轮无算法实际输出。

## 14. D-018逐项修订对照（待统筹复核，不自行关闭）

| 项目 | r1缺口 / 静态反例 | r2推荐及同步位置 | 设计场景 / 状态 |
| --- | --- | --- | --- |
| PLAN-2B-001 | 删ready后对诱导子图拓扑，A未知→B ready→C薄弱可能C先出队；直接前置B也不能证明C可执行 | 第6节完整闭包Kahn后省略ready；blocked_by含全部未满足严格祖先；失效先修向后继继承；DAG保留ready及原边，不写新事实 | G201～205及G01修订说明；预期顺序/可执行明确。设计已修订，仍待统筹复核，未运行 |
| PLAN-2B-002 | 每页重取T而摘要含T，正常翻页也会失效；cursor无锚点/验签/当前有效性定义 | 第5.1、8、9节固定服务端T0/D0/S0；签名cursor绑定input/result/offset，Tc只做V/权限/时间边界复查；正常连续页与失效重开分类 | PG201～214；普通重启、当前删除、跨日/过期、篡改等均设计。未签发实际cursor、未运行 |
| PLAN-2B-003 | 删除所有收据后旧Kcreate可被当新建；集合确认入口无法靠DELETE 404约束 | 第4.2～4.4、7、9、10节推荐第四最小占键表及全局命令前置检查，删除/owner删除退役键、旧键全部409，服务端预览签发新键；ZIP及incarnation约束 | DEL201～213；三表联合Schema作等价备选。涉及留存纳入P2B-07待确认，未批准、未实现 |
| NOTE-2B-001 | fixed只有打卡、自报不能取得新评分；私有题没有独立评分，不能承诺自动推进 | P2B-02/03、第3/5.4/6/9/11节区分受限诊断、can_open/executable_now/能评分；给候选文案及下一步，历史真实评分与当前策略分开 | UX201～204；未知/阻断不伪装完成，不启用FSRS、不新增私有评分，待用户知情选择 |

规则身份：证据公式仍path-evidence-v1-proposed；路径改为learning-path-v2-proposed；分页path-pagination-v1-proposed；目标能力建议learning-path-goals-v2。全为未冻结候选，无部署/测量。原58条与新增36条不能当相同分母比较；后续冻结v2后基线和候选必须使用同一版本/锚点，r1静态问题不写成“运行失败→已通过”。

可据证据表述：“依据统筹静态审核，修订学习路径的传递先修阻断、稳定分页和删除后防重放设计，并补充产品限制及可追溯场景。” 当前不能声称技术复核通过、PLAN已关闭、P2B已确认、2B已实现或任何真实收益。**提案已修订，待统筹复核；2B未实施。** 完成后停止，等待统筹审核。
