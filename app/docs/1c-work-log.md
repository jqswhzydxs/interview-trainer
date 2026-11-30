# 1C 完整实施记录

2026-11-29，用户于 D-010 后确认 P1C-01～07 并授权连续 A～D。正式库不操作，正式使用继续 fixed。当前：**完整 1C 已实施，待统筹验收**；方案审核项已响应，待统筹复验。实施方不宣告统筹验收通过、不关闭审核项、不进入第二阶段。

使用 writing-plans/TDD；工作区已有用户修改，原目录上增量编辑，不重置、不创建丢失这些修改的替代 checkout，不自动提交所有脏文件。原始证据根：`app/artifacts/1c/20261129T081848645892Z-916510dd/`。

指标：公开断言结果（分别 passed/failed/skipped）；相同200UID状态/到期日差异；事实/备份/迁移行数与摘要差异。性能和真实记忆收益未测量。环境/既有文件副本/旧归档SHA已在 source-before、environment-before、old-artifacts-before 记录。首个测试进程启动因Windows相对可执行路径解析失败，保留空原始输出；修正记录器使用绝对解释器后，以新label重跑，不计作测试失败或通过。

## 内部计划和接口归属

- [x] 修订和内部复核：提案第11节覆盖三项PLAN、恢复与mastery最小保护；原审核保留。
- [x] A：models/0009/learning mastery + typed backup/C3/ZIP恢复；先回归再实现。
- [x] B：review.online 的 snapshot/compute/read_state/rate；API GET单题/ratings；旧动作同事务。
- [x] C：review.policy 的 preview/confirm，queue；事务外回放、短事务CAS、完整历史收据。
- [x] D：类型/store/RatingPanel/ReviewPolicy/Workspace/Plan/History，组件和隔离E2E。
- [x] 联合：旧兼容、全量后端、前端、200题一致、迁移备份/恢复/回退；数据清单每轮更新；归档和最终逐项审计。

以上勾选表示内部实施与验证完成，统筹验收仍待进行。

回退目标始终是理解新协议和事件的兼容fixed服务，保留新事实和旧证据，不退旧二进制持续写。

## 逐项审核响应和可用产物

| 项目 | 实现与证明 | 状态 |
| --- | --- | --- |
| PLAN-1C-001 | 单题只读 DTO 返回事实摘要、policy revision、观察日期、当日有效 event_id；无历史、未来计划、全部撤销、刷新改分/撤销均覆盖；读取不写学习事实 | 已响应，待统筹复验 |
| PLAN-1C-002 | typed 命令和严格自足 switch receipt；完整配置闭包，payload+receipt 哈希，JSON 跨库不依赖源 preview、不切换目标策略；同 ID/键语义冲突拒绝 | 已响应，待统筹复验 |
| PLAN-1C-003 | 每次 ZIP 新 pending ID，启动/请求持久门禁，后台预热/恢复停写；确认验证与重建原子提交，失败/重启/重复恢复均覆盖，源确认不可继承 | 已响应，待统筹复验 |
| P1C-01～06 | JSON v3/ZIP v2、新读旧/旧拒新；当日真实反馈及同日更正；fixed/FSRS 写入口互斥；fixed undo 撤销对应全部原因；恢复明确确认 | 已按用户选择实施，待统筹验收 |
| P1C-07 / CONFLICT-1C-001 | owner+revision 与不可变 guard 旁表；clear→weak、再次 weak 不被旧 undo 覆盖；评分不改 mastery；旧归属未知时保守，JSON 不授权源 owner | 已响应，待统筹复验 |
| 一致性与缓存 | 显式读快照、事务外队列/切换回放、短写 CAS；同键损坏缓存拒绝，GET 忽略缓存，显式重建可恢复；事实/命令/C3/单题状态同事务 | 已响应，待统筹复验 |

A 产物为新增 0009/ORM、registry、mastery 保护、C3、v3 和 ZIP 恢复；B 为读取/写命令和旧动作兼容；C 为完整队列、预览/备份/CAS 与 fixed 回退；D 为真实 App/Workspace 接线、四级面板、历史/计划/策略/恢复确认。首个可发布评分构建同时具备备份与恢复；没有单独发布中间构建。

## 实际验证及前后比较

run_id：`20261129T081848645892Z-916510dd`。每次调用另以 `<run_id>/<label>` 标识，日志、JUnit、inventory 不复用 label、不覆盖旧结果。全部原始运行（含失败）见 [runs-index.json](../artifacts/1c/20261129T081848645892Z-916510dd/runs-index.json)，命令、开始时间、秒数、退出码与临时连接逐条在 `logs/<label>.json`，原 stdout/stderr 同名保存。每轮结束生成独立 inventory；输入/代码实施前另有 source-before 副本和摘要，环境与包清单在 environment-before/after，交付文件摘要见 [结构化证据](1c-evidence.json)。

| 口径 | 实施前 | 实施后 | 解释 |
| --- | --- | --- | --- |
| 全量后端，passed / failed / skipped | 397 / 0 / 6 | **471 / 0 / 6** | 403 个原用例全部保留，397 个共同通过、6 个共同跳过；新增数量不作为业务收益 |
| 全量前端 Vitest | 本轮未留同口径旧前端全量；旧证据不冒充本轮基线 | **85 / 0 / 0**，11 文件 | 固定/FSRS、刷新更正、409、重试、恢复确认、分页和原简历/同步组件 |
| 冻结公共样本参考，200 UID | 已验收 1B 解释器与同两份原始 fixture；本轮重新计算 | 200/200 记忆状态、到期日及 C3 成功天数一致；差异 0 | 合成事件功能一致性；全部逐题值保留在 reference-200-raw，非真实记忆效果 |
| 迁移与备份数据保全 | 临时 0008 的旧表逐表行数/逻辑摘要、0007 历史快照 | 0009 旧表不变；旧演练 43 表不变；JSON/ZIP/rebuild/fixed 回退保留事实 | 含完整性、外键、迁移前备份及拒绝危险降级 |
| 真实 Chrome 端到端 | 旧界面无本次闭环；无同口径旧 E2E 指标 | 正常评分/切换 7 检查通过；恢复确认 7 检查通过 | 使用本机已安装 Chrome 158.0.8127.37，未安装浏览器或依赖 |
| 每日负担、峰值、逾期分布改善 | 未测量 | 未测量 | 队列/预览展示和参考一致性不证明负担降低 |
| 性能、真实记忆、求职收益 | 未测量 | 未测量 | 测试耗时仅记录执行成本；两轮全量样本数不同，不作性能对照 |

全量后端的 6 个 skipped 为 `test_catalog` 的五项私有1250题基线和 `test_sync.test_full_registered_notes_copy_and_complete_spring_answer`；明确 `RUN_PRIVATE_BASELINE_TESTS=0`，未当作通过。完整名称与理由在 [test-comparison.json](../artifacts/1c/20261129T081848645892Z-916510dd/test-comparison.json)。公开题库 API/浏览器使用 examples 的3题；200题仅公开合成参考回放；不是私人学习数据。

最终成功命令（工作目录 `D:/桌面/interview-trainer`；记录器子进程 cwd 为 `app`；以下均已实际执行）：

```powershell
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label backend-final -- .venv/Scripts/python.exe -m pytest -q --junitxml=artifacts/1c/20261129T081848645892Z-916510dd/backend-final.xml
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label frontend-final -- C:/Windows/System32/cmd.exe /d /c npm --prefix frontend test
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label build-final -- C:/Windows/System32/cmd.exe /d /c npm --prefix frontend run build
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label reference-200 -- .venv/Scripts/python.exe -m pytest tests/test_review_public_reference.py -q --basetemp=artifacts/1c/20261129T081848645892Z-916510dd/reference-200-raw --junitxml=artifacts/1c/20261129T081848645892Z-916510dd/reference-200.xml
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label migration-final -- .venv/Scripts/python.exe scripts/verify_review_integration.py --output-dir artifacts/1c/20261129T081848645892Z-916510dd/migration-final
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label legacy-final -- .venv/Scripts/python.exe scripts/verify_learning_events.py --output artifacts/1c/20261129T081848645892Z-916510dd/legacy-final.json
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label browser-final -- C:/Windows/System32/cmd.exe /d /c node tests/review-browser.cjs artifacts/1c/20261129T081848645892Z-916510dd/browser-final
app/.venv/Scripts/python.exe app/scripts/record_1c.py run --root app/artifacts/1c/20261129T081848645892Z-916510dd --label browser-restore -- C:/Windows/System32/cmd.exe /d /c node tests/review-browser.cjs artifacts/1c/20261129T081848645892Z-916510dd/browser-restore artifacts/1c/20261129T081848645892Z-916510dd/migration-final/source.zip
```

这些是历史命令，复跑须使用新的 run 根/label/目录；不能直接复用上述已封存目的地。后端 pytest 最终耗时140.01秒、前端7.54秒仅为该次套件执行值，无预热/重复性能实验，不能计算提升。

全量后端结束后仅为200题参考测试增加原始期望/实际值落盘，原断言保持，单项重跑1 passed/0 failed/0 skipped；业务代码此后未修改。文档和封存清单在验证后补齐，不以重复全量掩盖已有结果。

## 失败、修正及内部复核

全部失败原文保留，没有以最后一次成功替换失败：

| label/过程 | 当次结果 | 修正与后续证明 |
| --- | --- | --- |
| foundation-red、foundation-metadata-red | 0/26/0；27/2/0 | 新表/注册/所有权边界未实现及 metadata 缺口；foundation-green 29/0/0 |
| backup-red | 0/5/0 | v3、来源策略与目标摘要、闭包边界；backup-restore-green 13/0/0，backup-final-boundaries 9/0/0 |
| red-online | 0/6/0 | 新状态/评分 API 缺失及后来手动 weak 被覆盖；online-green-2 6/0/0 |
| online-green-1 | 1/5/0 | 返回已提交 ORM 预览行引发 DetachedInstanceError，改为提交前保存普通摘要值 |
| foundation-compat、backend-candidate-1 | 70/5/0；453/4/6 | 旧默认导出假定 v2/新 guard 夹具关联；更新新 head 的 v3 预期，保留真正 v2 严格验证并新增原始 v2 fixture 兼容 |
| online-expanded-1 | 21/1/0 | 参考断言错误地拿不含 C3 的 legacy count 比较；改以 accepted fixed-shadow 解释器比较，记忆/日期本已一致 |
| due-navigation-red | 0/1/0 | 首次 Again 被旧 fixed due 过滤漏掉；catalog/导航使用一致快照算 FSRS 到期池，green 1/0/0 |
| cache-rebuild-red | 0/1/0 | 缺显式丢弃重建入口；增加 discard_cache，恢复确认使用该入口，后端最终通过 |
| backend-candidate-2 | 460/2/6 | 原图片测试未传 v3 target_digest、重复 v1 导入误报旧增量统计；补目标摘要并按当前目标重新计算重复预览，candidate-3 463/0/6 |
| frontend-red/tests/panels-red | 缺模块收集失败；6 项失败；1 项失败且1个收集失败 | 新 store/控件/分页接入；全量最终85/0/0（收集失败未算作通过） |
| frontend-build-1 | exit2 | 新 target_digest 未入前端类型，补类型后 build2/3/final 均 exit0 |
| frontend-candidate-1 记录器 | 测试 exit0、85通过；其后输出编码错误 | 原始测试结果已保存，修正记录器 UTF-8；frontend-final 再跑85/0/0 |
| browser-e2e-1、2 | 失败 | 缺 Playwright 浏览器，改用已装 Chrome，无安装；随后发现 watch 新数组导致反复读取，改为监听两个原始值，e2e3/final 通过 |
| legacy-drill、2 | 失败 | 原审计未区分本次恢复 marker；仅排除该新目的地授权元数据并断言 pending，保留43表事实比较；随后恢复同 ID 冲突原报错契约，legacy-final 通过 |
| review-boundaries-red | 0/6/0 | 独立静态复核发现 pending GET 写链路与评分跨午夜双时钟；分别补门禁和复用首次 at/day，green 35/0/0；最终全量471/0/6 |

另有首轮相对解释器无法启动，未执行测试；不可写成测试失败数。两次迁移演练均成功，第二次修正了演练自身的重建比较与临时 IMAGE_ROOT 隔离；最终 migration-final 使用精确状态前后比较。独立只读复核对最后两项 P2 再读后确认修复，未发现新增 P1/P2；该结论是内部检查，不替代统筹验收。

交付检查中 Git 默认 whitespace 规则将 Windows CRLF 的行尾 CR 报为 trailing whitespace（exit2，原输出保留 git-whitespace-default）；仅对该次命令显式设置 `core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol` 后 `git diff --check` exit0（git-whitespace-windows），未修改全局配置或改写既有文件行尾。

## 迁移、兼容及回退证据

[migration-final/report.json](../artifacts/1c/20261129T081848645892Z-916510dd/migration-final/report.json) 保存0008→0009所有旧表逐表摘要、空辅助表降级再升、JSON v3跨库完整闭包且不激活、重建前后精确状态一致、ZIP v2新目录恢复/两次应用重启 pending/明确确认、含新事实降级拒绝及兼容fixed回退事件相同。`before-0009.json` 与 `after-0009.json` 可直接逐表核验；唯一迁移前 SQLite 快照与 SHA 在 report.backups，integrity=ok、foreign_keys=[]。最终 ZIP SHA256：`dfdca2b14a63557ee42603a2f398aade1f4b2d88e4f389d8ee4b8c8e3f88daab`。

[legacy-final.json](../artifacts/1c/20261129T081848645892Z-916510dd/legacy-final.json) 是现有 verify_learning_events 的新 head 回归，43张旧表一致、5个事件、JSON实际版本3、ZIP目标仅多本次 restore marker。0007前备份恢复、无新事实降级重升、含新事实拒绝和 ACC-1A-001 双库汇合/撤销兼容均保留。真正旧 v2 fixture 的无损读取由新增 test_real_1a_v2_archive_remains_readable_and_lossless_at_new_head 证明，旧 v2 validator 未放宽。

正式迁移和恢复未执行。将来正式使用仍需停写、明确绝对路径、先备份校验；恢复只到新目录并重新明确确认。0009已有新辅助状态时不能直接删表降级；通过当前兼容服务预览切fixed，保留全部新事实/收据，不调用旧二进制持续写。旧无所有权记录不能可靠恢复 prior mastery，这是明确的保守兼容限制。

## 修改清单、保留核验和证据封存

精确清单以 source-before 对当前文件比较生成，含每文件实施前/后 SHA256，见 [preservation-audit.json](../artifacts/1c/20261129T081848645892Z-916510dd/preservation-audit.json)；不是把全部 git 脏文件当作本次修改。主要组：

- 后端：新增 review registry/facts/mastery/online/policy/restore/event_backup_v3、backup/v3 和0009；调整 review models/API/service/events/replay、backup API/service、catalog/learning API/service、main、完整 ZIP。
- 前端：App、API client、review store/types、RatingPanel/ReviewPolicyPanel/RestoreConfirmation、QuestionCard/StudyWorkspace、队列/历史/数据页及必要公共类型。
- 验证：新增 foundation/online/backup_v3/restore_gate/200参考测试、前端 store/组件/分页测试、review-browser、verify_review_integration、record_1c；精确更新既有 backup/images/events 测试与旧演练协议预期。
- 文档：提案追加、实施记录、结构化证据、架构/行为/事件说明与 PLANS 最新提交状态。

已核验39个受保护文件（包括冻结0001～0008、C4/1B核心、依赖文件、原1A/1B与D-010审核证据）和9,958个既有归档文件摘要保持不变，包清单不变；后续交付前再次核验。所有原有文件仍在，用户原改动未重置。`source-before` 是本地保留的工作区基线，不作为公开报告发布；公开摘要与新运行仅包含公开合成数据，模型/Prompt/Token/费用均不适用，本轮没有模型调用。

最后以 `manifest.json` 列出证据文件 SHA256，再写独立 `checksums.sha256` 覆盖 manifest 正文，避免循环哈希。最终源文件版本另封存 source-final；交付后不重写此 run。根清单摘要在最终交付回复中提供。内含旧失败与当前通过的全部值，不仅保留最佳结果。

证据支持的简历表述：**“实现基于不可变学习事件的四级反馈、可解释复习队列和显式策略切换，建立版本化 JSON/ZIP 备份与恢复门禁，并以200个公开合成题目验证在线状态和离线回放一致性。”** 当前不能声称提高真实保持率、降低真实学习负担、提升面试/求职结果或取得性能改善；也不能把配置目标0.9当作实测保持率。


## D-011 首次验收后的八项修复提交（2026-11-30 追加）

本页以上为原实施提交历史，原字节保留。D-011 首次统筹验收暂不通过及 ACC-1C-001～008 原文保留。用户授权集中修复，当前为 **修复已提交，待统筹总复验**；不自行关闭 ACC。

新 run_id `20261129T235012413097Z-d27e312e`；修复前实际基线后端470/0/7、前端85/0/0，修复后505/0/7、88/0/0。真实浏览器复用相同输入，导入和双向切换的页面/API/学习池一致，200 UID 与冻结参考无差异；迁移、JSON/ZIP、恢复确认和兼容fixed回退演练通过。详细八项原因/修改文件、原始红绿、命令、7项跳过原因、前后截图和兼容限制见 [修复实施记录](1c-fix-work-log.md)、[结构化证据](1c-fix-evidence.json)。

本页此前“空新增辅助表可降级”的表述须加前提：**仅 legacy profile** 且满足所有原门禁。已注册非legacy配置即使无评分也拒绝0009→0008，保留不可变配置并用同版兼容服务切fixed。修复前错误降级的公开副本恢复演练另有记录，未操作正式库。冻结C4/依赖/0001～0008不变，13,287个旧归档文件摘要相同。等待统筹总复验，不启动后续阶段。
