# 2A 首次统筹验收

日期：2026-12-01（Asia/Singapore）。决策：D-016。结论：**2A暂不通过；登记ACC-2A-001～006，集中修复后总复验。2B保持关闭。**

验收依据为根AGENTS第4、8、10节、PLANS第6节/D-015、冻结r2提案及生命周期v1；对象为 [实施记录](2a-work-log.md)、[提交证据](2a-evidence.json)和当前代码。统筹独立全量复跑、三路只读审查、正常演练及补充反例均使用新的公开/合成隔离目录。本轮不修改应用、仓库测试、依赖或迁移，不操作正式库，不执行修复、不暂存或提交Git。

## 1. 已确认结果

| 独立验证 | passed | failed | skipped | 说明 |
| --- | --- | --- | --- | --- |
| 全量后端 | 629 | 0 | 7 | 与提交方一致；7项为6私有基线及缺旧174行样本 |
| 全量前端 | 102 | 0 | 0 | 13个测试文件 |
| 原正常Chrome闭环 | 50 | 0 | 0 | 真实Chrome、公开合成库，审核动作均为test_simulation |
| 补充后端契约反例 | 0 | 8 | 0 | 原7项+真实sync发布1项，均为业务断言失败，无setup/collection错误；不并入629统计 |

随后将当前反例脚本作为固定输入独立重跑，`rounds/counterexamples-final/junit.xml`再次得到0 passed/8 failed/0 errors/0 skipped；该轮源脚本与原始输出一同保留，历史轮次不相加。

类型检查及生产构建通过。独立迁移/JSON/ZIP/跨重启pending确认/fixed回退演练通过，学习事件演练43张旧表摘要不变。200 UID逐题参考文件SHA与原交付完全一致：`9445e35d63f7757380c5a1bad5a5487fa317c35abc3fd47e10d9140b8a8f01d4`；记忆状态、到期日和C3断言通过。另用真实Chrome复现3种错误展示，对应ACC-2A-005/006，不能加进正常50项成为“通过53项”。

10,873个manifest索引文件和独立清单10,874项全部匹配；当前473源文件、71个保护源、21,001个旧归档及已装依赖匹配。代码映射SHA保持`4a68d4337d1dc1adb885f97f19149d85349534fba370535301a934f3b2f89bec`。上述结果说明既有测试与主要闭环成立，不能覆盖下面已实际复现的边界缺陷。

三条独立语义标签HR-C01/P01/R01的审核包、两份原回复及摘要内部一致，支持“本机用户对三项给出接受声明”。这不是外部身份认证，不是原15条全被接受，也不表示业务库具体修订已自动审核或发布；不推算总体准确率。真实记忆、负担和性能收益仍未测量。

## 2. 必须集中修复的六项P2

### ACC-2A-001：答案更新后旧版本来源仍被认为当前有效

位置：[provenance._catalog](../backend/knowledge/provenance.py:21)、[observe](../backend/knowledge/provenance.py:145)。查询全部QuestionSource而未按Question当前version_id筛选；同步发布追加新版本来源并保留旧行，旧行仍可能是current_source。

**实际复现**：通过真实sync扫描和事务发布，只改合成Java题答案、保留题名及UID。旧知识covers仍在当前可用图；新capture默认选择较小ID的旧答案，却标注当前question_version。另两个独立最小反例分别验证旧边未失效和新capture选错来源。

影响：已经过期的依据继续授权知识关系，新审核还可能读到旧答案。此为正常更新路径，不依赖损坏数据库。

修复验收：从实际当前版本/合法当前来源取证与判断；答案改动后旧依据SOURCE_STALE并排除当前图，不能重新接受为当前依据；新capture来自当前版本；精确题库回滚恢复可解释；旧来源和审核历史保留。覆盖“题名不变、答案改变、旧新来源共存”的真实sync闭环，不只改题名。

证据：新run的`rounds/live-sync-counterexample/tmp/test_real_sync_answer_publish_0/observed.json`及`rounds/counterexamples/`。8个后端红例中的3个对应此项（含真实sync）。

### ACC-2A-002：伪造来源定位仍可接受并标记current

位置：[capture](../backend/knowledge/provenance.py:34)、[validate_source](../backend/knowledge/provenance.py:106)、[observe](../backend/knowledge/provenance.py:152)。客户端提交的展开快照只校验自算摘要，current_fingerprint未绑定全部权威来源定位/版本字段。

**实际复现**：复制合法catalog来源，改成不存在的文件、999～1000行、虚构source_id/question_version及另一合法长度文档hash，仅重算snapshot_hash。候选创建、模拟接受、发布均成功，来源仍被observe判current。

影响：正文可真实但出处被伪造，破坏稳定来源、原文定位和版本的可信性。此为结构化输入校验问题，不假设外部多用户攻击。

修复验收：展开来源不能以客户端自算hash获得权威身份；必须核对实际可信来源/版本/归属/片段及定位关系。合法历史引用与精确重定位仍能保留解释，不能通过关闭所有展开来源或删除旧证据修复。补字段逐项篡改的拒绝/失效断言。

### ACC-2A-003：关系类型改变能绕过审核及三处备份语义校验

位置：[_revision_hash](../backend/knowledge/service.py:98)、[validate_snapshot的Relation校验](../backend/knowledge/service.py:517)。摘要未绑定Relation行上的类型；语义校验只确认修改后的类型本身合法。

**实际复现**：在独立损坏副本将已审/已发布的related_to改成prerequisite，恢复原不可变触发器，保持真实schema/FK完全合法且不改任何已存hash。导出、损坏归档恢复、恢复后确认三入口均接受。操作方式与交付自身已有的损坏事实测试一致；不是通过正常应用API篡改事实。

影响：一条已审“相关”关系可变为未审“先修”，而审核和发布闭包仍被认为完整。方向等关系固有语义也应纳入同一闭包核对。

修复验收：确认审核/修订/发布闭包确实绑定关系类型、端点和方向等固有语义；三个入口都拒绝该反例，保持pending/不发布。说明对既有0010事实与ZIP的兼容策略，不改旧证据、不靠重算旧摘要掩盖不一致。可复用已有不可变收据/事实关联，具体实现选择留给实施方，不在验收阶段修改协议。

### ACC-2A-004：知识命令占用恢复确认键，破坏首次结果重取

位置：[knowledge._command](../backend/knowledge/service.py:59)、[restore.confirm](../backend/review/restore.py:67)。知识命令未保留已确认恢复的confirmed_request_key，恢复重试又先检查知识收据冲突。

**实际复现**：正常ZIP恢复→键K确认成功→用K创建知识候选成功→原恢复确认重试被“恢复确认键与既有知识操作收据冲突”拒绝。

修复验收：既有恢复确认结果可稳定重取，后续知识命令不能夺取该键；同时保留先有知识命令再恢复确认的真实冲突拒绝、同键不同载荷拒绝及原学习请求/命令边界。不要只调换校验顺序而允许两种不同操作共占同键。

### ACC-2A-005：关系审核/历史名称取当前候选，偏离绑定端点修订

位置：[KnowledgePage.name](../frontend/src/pages/KnowledgePage.vue:30)、[审核标题](../frontend/src/pages/KnowledgePage.vue:260)、[已发布关系标题](../frontend/src/pages/KnowledgePage.vue:302)，以及私有图未提供旧公共基础版本端点内容的返回链。

**真实Chrome复现两条路径**：私有边绑定公共OLD_TERM_V1，公共发布NEW_TERM_V2后，旧私有关系标题显示NEW_TERM_V2；另一条关系修订绑定V2，但端点存在未审核的V3候选时，“精确修订”审核标题显示UNREVIEWED_TERM_V3。

影响：ID/hash虽绑定旧修订，用户看到的语义却来自另一修订，无法准确核对所接受的关系。公共基础过期被标不可用并不能修正错误的历史含义展示。

修复验收：API/页面按该关系实际绑定的endpoint_revisions和public_base返回/展示当时端点的名称、领域、别名等必要信息；当前候选/当前公共版本差异可以另列，不替换绑定语义。覆盖公共改名/停用、私有旧基础、未审新端点及历史查询，并在真实浏览器断言具体文字和版本。

证据：`rounds/ui-counterexamples/proof/01-private-wrong-version.png`、`02-review-wrong-revision.png`及seed/observed.json。

### ACC-2A-006：最终发布/回滚预览缺实际前后差异

位置：[preview.changes](../backend/knowledge/service.py:449)、[页面预览](../frontend/src/pages/KnowledgePage.vue:276)、[withdraw投影跳过](../backend/knowledge/service.py:335)。changes仅提供成员/新增身份计数，没有旧/新修订及动作差异，撤回边又从预览graph/impacts消失。

**真实Chrome/API复现**：已有关系追加withdraw并审核，最终预览仍只显示relations=1/new_relations=0；可用图为空，完整预览中也没有被撤回关系的稳定ID。确认前无法直接核对实际撤回了谁。现有编辑表单局部差异不能替代最终发布/回滚差异。

修复验收：最终预览明确列出新增、修订、停用/合并、撤回、移除及回滚差异，绑定稳定ID、旧/新revision及必要端点/来源说明；授权范围内显示受影响关系。API与DOM一致，预览摘要绑定这些差异，变化后仍按CAS拒绝。补同ID修订、撤回和回滚移除的真实内容断言，不只验证预览出现或确认框可勾选。

证据：`rounds/ui-counterexamples/proof/03-withdrawal-missing-diff.png`、`03-preview.html`及observed.json。

## 3. 修复及总复验边界

六项都位于已授权完整2A范围。下一步在原范围集中修复，保留各项原反例并增加有效回归，再提交统一复验；不需要重选P2A-01～06、重新冻结C4或启动2B。若修复涉及既有0010事实/归档兼容，应交代明确策略，不能静默改变旧事实、历史审核或封存。

复验须证明上述反例转绿、正常闭环保持、全量及一期参考不回退，并核对旧证据/冻结输入/依赖。真实语义标签继续单独保留，不重造、不自动发布。实施方不能自行关闭ACC；统筹在统一复验后判断。

本轮保留D-012一期验收、D-015推荐选择及全部已确认授权。已完成知识模块主体、人工审核、版本和页面等工程建设，但这些来源/审核/备份/预览边界未达到AGENTS可信和可解释标准，故不开放2B。

## 4. 原始证据

独立run_id：`20261201T081459734100Z-coord-ea8ae06e`。新目录为`app/artifacts/2a-implementation/<run_id>/`，与原交付独立。完整stdout/stderr、命令/环境/退出码、JUnit、公开DB/ZIP、真实浏览器截图、8条红例及3种错误展示观测全部保留；详见 [结构化验收证据](2a-acceptance-evidence.json)。无应用代码修改、无依赖安装、无正式库访问、无外部模型调用。
