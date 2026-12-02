# D-016 六项集中修复提交

状态：**ACC-2A-001～006修复已提交，待统筹总复验**。日期：2026-12-01（Asia/Singapore）。不自行关闭 ACC，不新增验收通过决策，2B 未开放。D-016 [首次验收](2a-acceptance.md)及其[结构化证据](2a-acceptance-evidence.json)保持原文。

独立 run：`20261201T0844583558390Z-acc2a-fix`，目录 [完整证据](../artifacts/2a-implementation/20261201T0844583558390Z-acc2a-fix/)。修改前复制当前工作区 741 个文件、保存已有 Git 差异、环境和 34,523 个旧归档文件摘要；不是用 HEAD 覆盖用户修改。原统筹脚本复制到新 run，原件只读；新后端契约及正向浏览器脚本另存版本。

## 六项原因、修复及证据

| ACC | 原因及最小修复 | 修复前 → 修复后；兼容/回退 |
| --- | --- | --- |
| 001 当前题库来源 | `_catalog`、`observe` 原遍历全部历史来源。现在限定 Question 当前 version、匹配 SourceDocument 版本，默认优先实际可定位的当前来源；保留快照候选但不让其通过当前审核。 | 原 3 个红例（含真实 sync 答案更新）转绿。新增真实扫描/发布、插行精确重定位、答案变化失效、精确题库回滚恢复；原来源、修订、审核未删除。 |
| 002 展开来源权威性 | 自算摘要只能证明内部一致。展开 catalog 输入还核对真实 QuestionSource/Document 的身份、版本、归属、正文、路径、行号和摘要；题名参考真实历史 QuestionVersion，必要时只复用已记录的精确历史快照。私有新展开快照同样与实际当前所有权、完整内容和选区核对；已记录历史与当前可用性分开。 | 原伪造定位红例转绿，12 项逐字段自洽篡改拒绝；合法展开输入、历史引用和可证明的精确重定位保留。历史自洽性检查不等同当前来源授权，不重写旧快照。 |
| 003 关系固有语义 | 原修订摘要不包含 Relation 行的 type/from/to。现在核对原 `create_relation` 不可变收据的载荷摘要、scope/key、规范化方向、结果身份及首修订；原修订→精确审核→发布成员链因此绑定固有语义。审核、重修、投影及完整备份闭包共用此核对。 | 原导出/恢复/确认 3 个类型篡改红例及新增三个方向篡改入口拒绝，失败不发布 ZIP/恢复目录，确认保持 pending；缺少锚点明确报 `RELATION_IDENTITY_UNPROVEN`。兼容方案实施前已写入 run 的 `compatibility-before.md`；无迁移或旧摘要重算。 |
| 004 恢复确认键 | 知识命令原未检查已确认 restore marker。现在在命令统一入口保留 confirmed_request_key，同键知识命令返回 REQUEST_CONFLICT；不改变恢复检查顺序放宽共占。 | 原恢复确认→同键知识命令→确认重取红例转绿，知识事实未追加，首次确认结果可重取；知识命令先占键、跨 scope、学习请求/命令及载荷冲突规则由全量既有回归保留。 |
| 005 绑定端点显示 | 原名称取当前候选或当前公共头。关系 DTO 现在携带精确 `bound_endpoints` 的名称、领域、别名、修订及所属版本；发布/历史 DTO 还带实际 pinned public_base。页面只用绑定端点显示关系语义。 | 真实 Chrome 复现的私有 V1 显示 V2、关系 V2 审核显示未审 V3 两种错误消失；进一步验证公共停用后的私有历史、具体修订/公共基础版本。端点详情缺失只显示绑定 ID，不取最新候选替代。 |
| 006 最终差异 | 原 changes 仅计数，withdraw 从投影消失。现在最终预览列出 add/revise/stop/merge/withdraw/remove 与 rollback 操作、稳定 ID、旧/新修订和前后端点/来源，并列直接及合并链间接影响的本 scope 关系。 | 原撤回对象消失的 Chrome 红例消失。同 ID 修订、停用、合并、撤回、回滚移除及间接 canonical 影响通过；篡改差异后即使重算客户端摘要也被确认 CAS 拒绝。差异及影响本身纳入 preview_digest。 |

持久回归：[test_2a_acceptance_fixes.py](../tests/test_2a_acceptance_fixes.py)，33 项；原八条断言保留，恢复键断言进一步要求命令确实拒绝。另以原脚本的逐字副本独立运行，结果 8/0/0。真实浏览器正向脚本：[knowledge-fixes-browser.cjs](../tests/knowledge-fixes-browser.cjs)，与统筹同一 seed 输入；原“断言错误存在”脚本只用于修复前复现。

## 修改文件

应用及测试共 8 个文件：

- `backend/knowledge/provenance.py`：当前版本和展开来源权威性。
- `backend/knowledge/service.py`：收据绑定、键保留、绑定端点 DTO、最终差异及影响。
- `frontend/src/knowledge/types.ts`、`frontend/src/pages/KnowledgePage.vue`：DTO、审核/历史语义和最终差异展示。
- 新增 `frontend/src/components/knowledge/BoundEndpoints.vue`。
- `frontend/src/pages/knowledge.test.ts`：补真实 DTO 夹具和名称/版本、最终差异断言。
- 新增 `tests/test_2a_acceptance_fixes.py`、`tests/knowledge-fixes-browser.cjs`。

文档：新增本记录和 [结构化证据](2a-acc-fixes-evidence.json)；仅追加 `PLANS.md`、`architecture.md`、`behavior.md`、`2a-work-log.md`。完整前后文件摘要见 run 的 `preservation-audit.json`、`code-final.json`、`source-before.json`、`source-final.json`。应用/测试/配置映射 SHA256：`73da014ccc8512e697f98b7ada9d3564792339768d9dfcf28d58e34c5e0491f5`；不是 Git 提交哈希。

## 前后对照与实际结果

| 指标、单位及固定样本 | 修复前 | 修复后 | 口径/证据 |
| --- | --- | --- | --- |
| 统筹原后端契约，passed/failed/skipped，8 项 | **0/8/0** | **8/0/0** | 本 run `before-counterexamples` → `original-counterexamples-final`，脚本字节相同，0 collection/setup errors |
| 原错误页面展示，3 种 | **3 种复现** | **0 种再现** | 同一原 seed；`before-ui/proof` → `chrome-fixes-final/proof`；新正向契约另有8组检查通过 |
| 最终全量后端，passed/failed/skipped | D-016 历史 **629/0/7** | **662/0/7** | 本轮只重新采集八反例/三显示基线，629 不伪装本轮前测；最终 `backend-final-v2`，33 新回归包含在662中，不另加 |
| 最终前端，passed/failed/skipped | D-016 历史 **102/0/0** | **104/0/0** | `frontend-all`，测试数量变化不作为业务收益 |
| 类型检查/构建 | D-016 历史 exit0 | **exit0** | `frontend-build-final` 的 vue-tsc + Vite |
| 正常 Chrome / 修复 Chrome | 历史50正常检查；本轮复现3错误 | **50/0/0；8/0/0** | `chrome-normal-final`、`chrome-fixes-final`，分别报告，不与后端/前端累加；0页面错误 |
| 200 UID 记忆、到期日、C3，差异题数 | D-016 固定参考 **0** | **0** | 同截止 `2026-12-31T15:59:59Z`，完整参考 SHA `9445e35d63f7757380c5a1bad5a5487fa317c35abc3fd47e10d9140b8a8f01d4` |
| 旧学习表保全，表数 | 原协议要求43 | **43 张摘要一致** | `learning-drill-final/report.json`，含迁移、重建、JSON/ZIP、回滚及 ACC-1A-001 |
| 旧0010 ZIP兼容，归档数 | 原封存2份 | **2份均往返/确认/回退正常** | `old-0010-compat-final/proof/report.json`；九张知识表逐表事实摘要不变 |
| 真实记忆、负担、性能、成本收益 | 未测量 | **未测量** | 无收益比例；执行耗时不是业务延迟/算法性能；无外部模型调用 |

最终全量的7项 skipped（均未计通过）：`test_ai_import.test_algorithm_table_acceptance_sample_and_shared_identity` 缺旧174行算法表样本；以下六项缺私有1250题基线：`test_catalog.test_snapshot_ids_counts_sources_topics_and_gaps`、`test_sources_are_contiguous_and_unlocated_are_snapshot_only`、`test_project_evidence_and_shared_identity`、`test_combined_filters_and_explicit_order`、`test_publish_is_deterministic_and_idempotent`，以及 `test_sync.test_full_registered_notes_copy_and_complete_spring_answer`。完整名称和原原因保存在 JUnit 与 `test-results.json`。

中间失败不覆盖：`extended-fixes` 为29 passed/2 failed，原因是新夹具起始行999超过末行，以及测试试图沿旧 expected_revision 编辑已有未审V3；改用合法但错误的单字段行号、由最新修订追加停用，保留强断言。`frontend-tests-first` 为101/1/0，旧 mock 缺绑定端点 DTO；补齐 API 真实返回契约而非恢复当前候选名称替代。`chrome-fixes` 完成原三错误正向检查后，扩展停用路径的不存在 `data-action=edit` 选择器超时；改为真实“编辑修订”按钮。`indirect-impact-red` 单条真实业务断言失败后修复。660、661 的较早全量均保留，不能当最终版本或与662累计。

## 迁移、备份和回退兼容

未新增 schema、未改0001～0010、依赖、学习 JSON v1/v2/v3、ZIP 容器/reader/capability、C4或学习策略。既有官方0010命令生成的数据已含不可变创建收据，直接加强核对，不更新任何旧 fact/review/hash。合法停用、来源失效、已删除私有题历史继续保全；两个此前封存的ZIP已经在新副本上实际验证。

缺失、重复或矛盾的关系创建收据无法证明固有语义，明确拒绝备份语义闭包，保留原 archive 并提交人工恢复判断；没有自动补造收据/审核、静默接受或改写旧归档的路径。已损坏的旧副本不因本次补丁自动修复。新来源输入须能核对权威记录；自洽但无权威依据的历史不能升为当前来源。历史备份保留按冻结原规则处理。

`integration-head-final/drill/report.json` 实跑迁移前备份、0008→0010旧表保全、空辅助表降级/重升、JSON3并集、C3重建、ZIP跨重启pending和确认、带事实拒绝schema降级与同版fixed回退。全量包括0010迁移失败原子性、0001～0009旧ZIP与0010新ZIP、恢复确认和公私生命周期。`old-0010-compat-final` 另证明历史关系版本回退。在线固定/FSRS、评分和队列语义均未修改。

## 命令、归档与复现

每轮 `rounds/<label>/command.json` 记录实际命令数组、cwd、显式 DATABASE_URL/IMAGE_ROOT/公共notes与bank、run_id、开始时间、退出码和全部耗时；`stdout.txt`/`stderr.txt`、JUnit、前后输入/文件清单、数据库、备份、截图、API和HTML保留。索引为 `runs-index.json`。所有实际测试在独立临时连接和目录内执行；异常注入仅修改公开合成副本。

以下是实际记录器调用（仓库根目录，现有 venv）。复跑时使用新的 run 和 label，记录器拒绝覆盖已有轮次：

```powershell
$run = 'D:/桌面/interview-trainer/app/artifacts/2a-implementation/20261201T0844583558390Z-acc2a-fix'
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run backend-final-v2 -- .venv/Scripts/python.exe -B -m pytest -q -ra --basetemp ($run + '/rounds/backend-final-v2/tmp') ('--junitxml=' + $run + '/rounds/backend-final-v2/junit.xml')
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run frontend-all -- npm.cmd --prefix frontend test -- --run
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run frontend-build-final -- npm.cmd --prefix frontend run build
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run chrome-fixes-final -- node tests/knowledge-fixes-browser.cjs ($run + '/rounds/chrome-fixes-final/proof') ($run + '/seed_ui_counterexamples.py')
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run chrome-normal-final -- node tests/knowledge-browser.cjs ($run + '/rounds/chrome-normal-final/proof')
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run integration-head-final -- .venv/Scripts/python.exe -B scripts/verify_review_integration.py --target-revision 0010 --output-dir ($run + '/rounds/integration-head-final/drill')
& app/.venv/Scripts/python.exe app/scripts/record_2a.py $run learning-drill-final -- .venv/Scripts/python.exe -B scripts/verify_learning_events.py --work-dir ($run + '/rounds/learning-drill-final/work') --output ($run + '/rounds/learning-drill-final/report.json')
```

红绿命令、原八反例、旧0010兼容等所有其它轮次的完整调用在 `runs-index.json`，不省略失败。环境：Python3.14.8、SQLite3.50.4、fsrs6.3.3、Node24.18.0、Chrome158.0.8127.37；包清单前后核对。算法/规范版本仍为 knowledge-relations-v1 / knowledge-names-v1 / resume-question-content-v1；C4 SHA保持 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0`。模型/Prompt不适用；随机UUID按输入/DB归档，不用于性能比较。没有性能预热/重复实验，全部测试尝试与耗时均保留，未选最佳值。

`manifest.json`封存所有嵌套文件；独立`checksums.sha256`再覆盖manifest正文，避免循环哈希。封存核验报告保存在 run 外同级 `20261201T0844583558390Z-acc2a-fix-seal-verification.json`，含两份清单SHA。`preservation-audit.json`核对原归档、冻结提案/15候选/16生命周期/三条真人声明、0001～0010、一期模块、依赖以及追加文档原前缀；未覆盖旧结果。原始证据仅公开/明确合成数据，不公开私有题库、简历、凭据或模型原文。

可用于简历的事实表述：**“为可追溯知识关系补齐题库版本取证、不可变收据语义闭包、精确修订展示和发布回滚差异，并通过公开合成回归及真实浏览器验证兼容与恢复边界。”** 当前不能声称整体关系准确率、真实学习/记忆收益、性能或成本提升，也不能宣称本次已获统筹验收通过。
