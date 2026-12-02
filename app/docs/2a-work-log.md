# D-015 完整 2A 实施记录

状态：**完整2A已实施，待统筹验收**。开始于2026-11-30，验证及交付于2026-12-01（Asia/Singapore）。不新增统筹验收结论，不进入2B。依据为已冻结r2，原提案、15条候选、16条生命周期设计场景和D-013～D-015原文保留。

run_id：`20261130T075531140058Z-70767964`。以下 `RUN` 指 `app/artifacts/2a-implementation/20261130T075531140058Z-70767964/`。开始前保留初始脏工作区446个公开源/配置文件及副本、环境、固定输入和旧归档摘要；不以Git HEAD代替用户修改。所有应用、测试、迁移、故障注入、图片和恢复只使用明确的公开合成副本。没有连接正式数据库、安装/升级依赖、Git暂存/提交或改动0001～0009。C1～C5、C4及第一阶段验收保留。

## 检查点与修改范围

| 单元 | 实现与验证 |
| --- | --- |
| K1 身份/范围 | 独立稳定知识ID、NFKC/casefold/空白规范、保留+/＃/.等有意义符号、人工别名、合并链、端点类型和公私矩阵；完整断言图校验重复、自环和先修环。原题引用既有UID，旧目录/K01不自动成为事实 |
| K2 候选/审核 | 不可变修订、来源快照及摘要；审核绑定精确修订/端点/证据。AI只整理候选。服务端区分本机声明的人工确认与test_simulation；本机无认证，不声称能密码学证明审核人身份。专用幂等收据保留首次结果 |
| K3 发布/回滚 | 预览绑定head、活动版、公共基础版、所选修订、审核及当前来源；写事务内重新校验、原子发布版本/成员/收据/指针。改义须重审关系；停用保留旧事实并排除可用边。撤回追加修订，回滚保留历史且重新判断当前来源 |
| K4 生命周期 | 私有完整title/answer按冻结LF规范和内容CAS处理；编辑、删除、换owner/ID、错误恢复不继承资格；精确同身份恢复可重新可用。公共头变化需显式重基。整份简历删除同事务purge所属scope，单题删除保留同简历摘录；公共及另一简历不变 |
| K5 迁移/备份 | 0010追加九表；独立metadata不污染旧模型。逐head真实结构资源、reader-v4/knowledge-relations-v1、ZIP v2闭包三入口校验、完整恢复pending门禁。保留旧ZIP v1/0009 reader-v3分支和JSON v3学习范围。有知识事实拒删表降级，支持同版关闭入口/关系版本回退 |
| K6 管理页面 | 公共/简历入口、候选与来源、修订差异、逐条审核、预览确认、撤回、历史/回滚、失效解释、原请求重试和删除提示。真实Chrome使用业务表单及实际API，不手工填store |

精确文件及每文件前后SHA见 [preservation-audit-final-v2.json](../artifacts/2a-implementation/20261130T075531140058Z-70767964/preservation-audit-final-v2.json)。主要新增`backend/knowledge`、0010、前端knowledge类型/store/页面/来源组件、四组知识测试及迁移/浏览器测试。必要接点为main/models、ResumeService删除、完整ZIP/恢复确认、迁移env、App/导航/简历/数据页、两个既有演练脚本。原0009门禁测试只将夹具明确固定0009，未放宽断言。

## 基线与最终实测

| 指标、单位与样本口径 | 实施前 | 实施后 | 范围/证据 |
| --- | --- | --- | --- |
| 后端全量，passed/failed/skipped | 505/0/7 | **629/0/7** | 本run同一Python/公开样本环境；共同512个测试ID结果全部相同，新增124例，无旧用例移除；数量增长不是业务提升 |
| 前端全量，同上 | 88/0/0 | **102/0/0** | 最终ui-all-02，13文件；新增14例，不计算质量提升比例 |
| 类型/生产构建 | exit0 | exit0 | ui-build-02包含vue-tsc和Vite；无依赖变更 |
| 200 UID状态/到期日/C3参考，差异题数 | 已冻结一期解释器及同两份公开fixture | **200/200一致，差异0** | 截止`2026-12-31T15:59:59Z`，最终全量实际重算；原expected/actual见[参考索引](../artifacts/2a-implementation/20261130T075531140058Z-70767964/reference-200-index.json) |
| 真实浏览器业务检查 | 不适用，原无2A页面 | **50 passed/0 failed/0 skipped** | 最新ui-chrome-04，10截图、8次API/DOM对照、2项删除提示、0页面错误/外网请求；不与Pytest/Vitest相加 |
| 内部复审反例 | 原4条反例全部失败 | 定向复核13/0/0 | 原4例、持久6例及3个合法历史兼容检查；不等于统筹验收 |
| 人工语义标签 | 待审 | 用户接受covers/先修/相关各1条 | 独立审核包，不批量接受原15候选，不自动发布，不估计整体准确率 |
| 记忆、负担、性能、成本收益 | 未测量 | 未测量 | 无真实随访/收益实验/模型调用；执行秒数不代表接口或算法性能 |

后端7 skipped为6项私有1250题基线（catalog五项、sync一项）和缺少旧174行算法表的一项；逐个名称与原始原因在 [test-comparison.json](../artifacts/2a-implementation/20261130T075531140058Z-70767964/test-comparison.json)。关键新增回归无跳过。环境为现有Python3.14.8、fsrs6.3.3、Node24.18.0、Chrome158.0.8127.37；最终SQLite3.50.4、Unicode数据16.0.0另实录，不将未单列的初始SQLite版本伪装成前测。环境与包清单前后另存。每轮命令/退出码/秒数/随机设置/原始输出均在 [runs-index-v2.json](../artifacts/2a-implementation/20261130T075531140058Z-70767964/runs-index-v2.json)。没有性能预热或重复实验，保留全部尝试，未择取最快值。

## 红绿、复审与失败保留

最初core-red八项因模块未实现而失败；core-green-01为0010种子行早于被引用表创建的八项setup errors，调整建表顺序后core-green-02八项通过。另有immutable-sql-proof独立18/0/0，直接SQL对八类事实及公共scope执行UPDATE/DELETE均被拒绝、数据不变，不与全量629相加。K5原实现允许伪装旧schema及缺失修订对象，分别保留schema-red及semantic-closure-red；最终知识备份57/0/0、迁移4/0/0、相关一期兼容103/0/0。

生命周期四轮保留：第一轮23通过/16失败中15项为测试读取冻结JSON键的夹具错误；修正后38/1，唯一真实缺陷为删除私有题应返回冻结的SOURCE_DELETED；修复并增强全文规范变体后最终46/0/0。原15逐ID与LC001～016的真实测试映射见 [lifecycle-test-map-v1.json](../artifacts/2a-implementation/20261130T075531140058Z-70767964/lifecycle-test-map-v1.json)，结构验证不冒充真人语义接受。另以新轮次fixed-sample-materialization实跑相同15条结构用例（15/0/0），在每例创建候选前封存initial.db，并记录真实分配的实体ID及创建输入/结果、after.db，见 [id-map.json](../artifacts/2a-implementation/20261130T075531140058Z-70767964/rounds/fixed-sample-materialization/fixtures/id-map.json)。这是当前版本的测试前置快照，不追补实施前不存在的结果；三条原题UID保持原样，测试领域/owner为明确合成变换。

根补充节点边界三项原失败，修复后与core合计11/0/0：无边节点也显示来源失效、私有公共端点列表只给当前可用公共知识点、新候选立即拒绝停用canonical端点。前端相应显示先红后绿。Chrome首轮失败为测试脚本等待原生confirm的顺序错误；修正脚本后48项通过，再扩展单题删除显示50项通过；最终在后端复审补丁后用新目录重跑50项通过，旧轮次不覆盖、不累加。

独立fresh复审曾要求修改，见 [初审](../artifacts/2a-implementation/20261130T075531140058Z-70767964/internal-review.md)：显式manual不能替代题目权威全文绑定、catalog来源须严格按类型验证、历史release不得把新节点含义与旧关系审核拼接。原四条独立红例与新增持久回归均保存；补上强制身份来源、类型/摘要闭包及每版本端点语义核对后，相关120例通过，独立定向[复核13例通过](../artifacts/2a-implementation/20261130T075531140058Z-70767964/internal-rereview.md)。最终全量629是在这些补丁之后执行；较早candidate的623不作为最终版本结果。

清单初稿曾因扫描器扩展名范围不同把仍存在的ini/examples等误列为删除；保留原review-package，v2及最终审计逐个核对原路径实际存在性，不据扫描缺失推断删除。K5静态审计首次Windows反斜线过滤误判也保留，独立v2纠正。以上工具/夹具失败不冒充产品缺陷。早期说明将0007误称create_all已勘误：实际冻结迁移是四个图片模型的__table__.create，未修改它。

## 迁移、JSON/ZIP、恢复及回退

[K5详细记录](../artifacts/2a-implementation/20261130T075531140058Z-70767964/k5-report.md)连接所有实际命令、备份、库和哈希。`test_knowledge_migrations`验证0009→0010全部旧表逐行摘要相同、唯一迁移前备份、备份失败不改schema、DDL中断整体回滚/重试、空知识降级重升及有事实拒绝降级。旧0001～0009签名与迁移文件摘要保持不变。

[集成演练](../artifacts/2a-implementation/20261130T075531140058Z-70767964/rounds/k5-review-head-drill-02/drill/report.json)实测0008→0010旧表摘要、JSON3闭包并集不激活源策略、状态重建、ZIP2新目录/跨重启pending/明确确认以及fixed功能回退保留全部事实；另有明确0009分支演练。`verify_learning_events`新增保留工作目录，43张原表及ACC-1A-001兼容继续验证。

真实结构与完整性/FK/知识闭包在导出、恢复发布前和恢复确认均检查；伪装旧声明、附加/缺失表列、约束/索引/触发器改变、未知版本及破损审核/端点闭包均拒绝。合法停用、merge终点停用、私有题目删除后的历史仍可ZIP往返。恢复失败不发布目录或保持pending，不自动篡改事实。严格结构资源仅支持已知迁移定义；手工附表/索引等非标准对象会拒绝，不能宣称任意SQLite均兼容，也不能保证旧二进制识别伪装声明。

有知识事实不能删表降级。`KNOWLEDGE_ENABLED=0`同版关闭入口/新命令，备份校验保留；关系版本可显式回滚。纯空0010可受控降0009，但不得绕过冻结0009的非legacy profile门禁。未操作正式库，正式启用需另行明确路径、备份及确认。

## 实际复现入口与证据

以下为已执行命令的代表；子进程cwd为app，记录器强制本run临时DB、图片和公开notes/bank，禁私有基线与外部模型。历史输出禁止覆盖，复验须新run_id及新label，并同步更换所有输出/恢复路径。

```powershell
app/.venv/Scripts/python.exe -B app/scripts/record_2a.py app/artifacts/2a-implementation/20261130T075531140058Z-70767964 backend-final -- .venv/Scripts/python.exe -B -m pytest -q --basetemp=artifacts/2a-implementation/20261130T075531140058Z-70767964/rounds/backend-final/tmp --junitxml=artifacts/2a-implementation/20261130T075531140058Z-70767964/rounds/backend-final/junit.xml
app/.venv/Scripts/python.exe -B app/scripts/record_2a.py app/artifacts/2a-implementation/20261130T075531140058Z-70767964 ui-all-02 -- C:/Windows/System32/cmd.exe /d /c npm --prefix frontend test
app/.venv/Scripts/python.exe -B app/scripts/record_2a.py app/artifacts/2a-implementation/20261130T075531140058Z-70767964 ui-build-02 -- C:/Windows/System32/cmd.exe /d /c npm --prefix frontend run build
app/.venv/Scripts/python.exe -B app/scripts/record_2a.py app/artifacts/2a-implementation/20261130T075531140058Z-70767964 ui-chrome-04 -- node tests/knowledge-browser.cjs artifacts/2a-implementation/20261130T075531140058Z-70767964/rounds/ui-chrome-04/chrome
```

真实用户标签见 [独立结果](2a-human-review-results-v1.json)，原回复及审核包摘要在RUN/human-review；未自动写入业务库。全部工程审核为明确模拟。完整原始输入、JSON、DB/ZIP、JUnit、日志、截图、逐次耗时和失败都保留；公开资料与虚构私有场景分开，不保存真实私有简历或模型原输出。

本次代码/测试/配置映射SHA256：`4a68d4337d1dc1adb885f97f19149d85349534fba370535301a934f3b2f89bec`，规范为test-comparison.json中排序文件→SHA映射的UTF-8紧凑JSON，排除docs/artifacts及测试数据fixture以避免循环。该映射在最终全量前后及当前一致。C4保持`2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0`；完整输入版本见input-manifest.json。

最后保存source-final-v2及保全审计，manifest.json覆盖原始证据，独立checksums.sha256再覆盖manifest正文；封存验算写run外，不改旧归档。清单正文与独立SHA在最终交付回复中给出。

可据证据写入简历：**“实现基于来源快照和人工审核的版本化知识关系，支持公私隔离、事务发布与回滚，并通过生命周期、备份恢复及真实浏览器闭环验证一致性。”** 不能声称整体关系准确率、学习/记忆/求职收益或性能提升；三条人工接受及测试数量增长不能推导这些收益。

剩余边界为上述7项未验证样本、严格受支持schema范围及无真实收益测量。本次工程完成后停止，提交统筹验收；不自行宣告验收通过，不开始2B。

## D-016 六项集中修复追加（2026-12-01）

**ACC-2A-001～006修复已提交，待统筹总复验**。首次统筹验收及全部原失败材料保持；本轮新run为`20261201T0844583558390Z-acc2a-fix`。六项根因、8个应用/测试文件、兼容策略、实际命令、全部中间失败及前后对照见 [独立修复记录](2a-acc-fixes.md) 和 [结构化证据](2a-acc-fixes-evidence.json)。

修改前已冻结工作区和公开输入，原8后端红例及3种Chrome错误展示在新目录复现；修复后原脚本8/0/0、持久定向33/0/0、最终全量后端662/0/7、前端104/0/0、类型/构建exit0。正常Chrome50/0/0、修复Chrome8/0/0分别报告；200UID参考SHA、记忆/日期/C3一致，43旧表及迁移前备份、JSON/ZIP、恢复确认和fixed回退演练正常。两份封存旧0010归档只读复制后，知识事实不变且恢复/回退正常。最终清单及独立封存覆盖所有原始轮次，不覆盖旧输出。

无schema、依赖、评分或学习策略改动，0001～0010及C4等冻结输入保持；原15候选、16生命周期及三条真人接受声明不变，不自动发布。7项跳过不计通过，真实记忆/负担/性能/成本收益未测量，不把新增测试数写成收益。完成后停止等待统筹总复验，不自行关闭ACC或开始2B。
