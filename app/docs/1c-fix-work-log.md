# D-011 八项阻塞修复提交（2026-11-30）

状态：**修复已提交，待统筹总复验**。仅响应 ACC-1C-001～008，不自行关闭 ACC，也不新增统筹验收通过结论。[D-011 首次验收](1c-acceptance.md)、其结构化证据、原实施记录和全部旧归档原样保留。本次以修复开始时已有修改的工作区为基线，不以 Git HEAD 代替用户工作区。

独立 run_id：`20261129T235012413097Z-d27e312e`，下文 `RUN` 为 `app/artifacts/1c/20261129T235012413097Z-d27e312e/`。开始日期按 UTC 为 11 月 29 日、Asia/Singapore 为 11 月 30 日。所有数据库、图片、ZIP 恢复及异常注入均在 RUN 或测试独立临时目录；只用公开虚构样本，不操作正式数据库。未安装、升级依赖；C1～C5、冻结 C4 和 0001～0008 均不变。

## 逐项原因、补丁与证据

| 检查点 | 原因与最小修复 | 修改文件 | 修复前与修复后证明 | 兼容/回退影响 |
| --- | --- | --- | --- | --- |
| ACC-1C-001 | `rebuild` 的历史循环变量覆盖观察日；改为 `record_day`，入口只捕获一次默认观察日，再向各题投影传递相同日 | `backend/review/replay.py` | `backend-minimal-red`；`acc001-default-clock-red`；全量最终新增 8 例覆盖显式/默认、跨题非日期顺序、单题/空历史/跨午夜。另 `committed-before`→`committed-after` 在提交后用独立 SQLite 连接读取持久计划四字段 | 不改 fixed 算法。重建修复派生计划，事实/独立掌握状态不改 |
| ACC-1C-002 | 将任何既存空行都当成需保护的修改，阻断仅查看空状态；预览/合并共享 `fillable_status`：空状态且无 owner 行或 revision=0、owner 为空才允许填充 | `backend/backup/v3.py` | `backend-minimal-red`→`acc001-002-005-green`；新增 v1/v2/v3 × 仅查看/手动 clear/非空/本地 forget owner 12 例；源 owner 不授权 undo 的既有回归继续通过 | 有证据的手动 clear、既有非空及本地 owner 均保护；JSON 不继承源本地 undo 权限。旧库无法证明的空状态沿用可填充旧规则，不推断历史所有权 |
| ACC-1C-003 | 导入只更新 catalog/旧 `review.data`，未联动新状态；catalog 统一调用 review 刷新，重新取 due/planned/history 和已加载单题，404 失效；数据页使用 learning 的 catalog 重载链 | `frontend/src/stores/catalog.ts`、`stores/review.ts`、`pages/DataManagementPage.vue` | `frontend-refresh-red` 3 失败→green 3 通过；同链题库变更/移除测试。真实 Chrome `browser-red-4`→`browser-green`，业务上传 v1/v3，API/页面/历史/单题同步，无整页重载 | 保留已有筛选、布局和偏好；非 404 错误继续暴露，不将坏状态当成功；未更改导入协议 |
| ACC-1C-004 | 切换只刷新队列，仍由旧 learning.pool 过滤；确认成功后使用现有 `learning.load()` 协调池、当前位置与计划 | `frontend/src/stores/review.ts` | store 正反切换及空↔非空；Chrome fixed→FSRS→fixed，页面/池 0→1→0，位置一致；事件数组逐项相同，筛选保留，无循环请求 | 不新增评分，不改变切换 CAS/收据或默认 fixed；无 UI 新功能 |
| ACC-1C-005 | 0009 降级原门禁漏掉仅注册但未使用的非 legacy profile，导致 0008 reader 拒绝自身 v2 | `backend/migrations/versions/0009_review_policy_states.py` | 新增“仅注册 C4 也拒绝”及“纯 legacy JSON 自读/实际导入、ZIP v1 恢复”回归；`migration-final`、`profile-recovery/report.json` | 仅修正本次 0009 降级准入，不改 0001～0008、不删除不可变 profile。已注册 C4 使用同版功能回退 fixed；纯 legacy 且满足原其余门禁仍可安全降级 |
| ACC-1C-006 | 只判断 request_key 是否存在于任意命令，switch 的空 event_ids 也可被借用；记录各命令精确 event_ids，要求事件由正确旧请求或该命令拥有 | `backend/review/event_backup_v3.py` | `acc006-red-all-boundaries` 四项全部失败→最终四项通过；分别归档自身/预览/联合校验/实际合并拒绝，目标全库逻辑摘要不变。既有旧 undo 多原因和 replace 两事实回归继续通过 | switch 始终无学习事件；旧请求题目/动作/事实类型原校验保留，replace 第二事实 request_key 为空仍合法；不弱化同 ID 冲突 |
| ACC-1C-007 | 新评分的严格撤销时间约束错误套用到旧 legacy；仅 rating 目标要求严格 instant、不得早于目标，legacy 按旧 v2 契约读取 | `backend/review/event_backup_v3.py` | `backend-minimal-red`→最终回归；旧校时回拨、day 撤销及 day 目标的合法 v2 导入后 v3 逐字段无损再读；新 rating 提前/day 撤销继续拒绝 | 不改时间、精度、撤销关系，不扩大 ACC-1A-001 recorded_at 比较例外；旧 validator 文件原样保留 |
| ACC-1C-008 | 恢复仅核对学习关系，漏全库外键；新旧 ZIP 在发布前，以及恢复确认的写事务内，都检查 integrity_check 与 foreign_key_check | `backend/images/full_backup.py`、`backend/review/restore.py` | `acc008-frozen-red/reproduction.json`：原代码对两个真实坏 FK ZIP 均发布且确认。最终新增 ZIP v1/v2 × 发布前损坏/发布后再损坏四例全部通过，恢复失败无目标目录，确认失败仍 pending | 覆盖 question_sources→source_documents 等非学习表；pending、路径/链接/容量/哈希等原门禁不变。未知/坏库保守拒绝，不自动“修复”事实 |

表内相对源码路径以 `app/` 为根。测试文件另为 `tests/test_1c_acceptance_fixes.py`（新增 35 例）、`tests/test_review_foundation.py`（纠正危险降级预期）、`frontend/src/stores/review-refresh.test.ts`（新增 3 例）、`tests/review-fix-browser.cjs`（真实 Chrome）。没有顺带重构稳定模块。

## 固定样本与前后对照

开始前已封存 source-before、environment-before、公共 fixtures/examples 摘要和旧归档清单；每轮前后独立 inventory 含代码版本。旧原始复现只读参考；本轮红/绿在新目录，不覆盖统筹原复现。输入清单在 [data-inputs.json](../artifacts/1c/20261129T235012413097Z-d27e312e/data-inputs.json)，完整逐题/页面比较在 [functional-comparison.json](../artifacts/1c/20261129T235012413097Z-d27e312e/functional-comparison.json)。

| 指标、单位与样本 | 修复前 | 修复后 | 解释 |
| --- | --- | --- | --- |
| 后端全量，passed / failed / skipped | 470 / 0 / 7 | **505 / 0 / 7** | 本轮相同环境；共同 476 个测试 ID 结果不变。原危险降级测试改名并纠正样本，另新增 35 例；数量增加不代表业务提升 |
| 前端全量，passed / failed / skipped | 85 / 0 / 0 | **88 / 0 / 0** | 单元 API 边界使用 mock，真实接线另由 Chrome 验证 |
| 提交后持久 fixed 计划，3 条事实、观察日 2026-11-29 | q-late 的 count/next_date/stage/last_date 为 `[0,null,0,null]` | `[2,"2026-11-28",1,"2026-11-26"]`，与事实回放四字段相同 | 前后事实 SHA 相同；独立连接读取，非只验证 online.compute |
| JSON v1 导入后，到期 API / 页面条数 | 1 / 0，提醒 0、计划 0 | 1 / 1，提醒 1、计划 1 | 公开 3 题题库，相同初始数据库/文件，非空搜索“什么”，无整页重载 |
| JSON v3 导入后，已加载单题成功天数/有效评分天数、页面评分历史条数 | 1 / 0、0；API 已为 2 / 1、1 | 2 / 1、1，与 API 一致 | 真实业务上传/预览/确认，未手工写 store |
| fixed→FSRS 到期 API / 页面 / pool 条数 | 1 / 0 / 0 | 1 / 1 / 1 | 旧 fixed 空池→FSRS 有题；位置随池更新 |
| FSRS→fixed 到期 API / 页面 / pool 条数 | 0 / 0 / 0 | 0 / 0 / 0 | 反向回空池，current=null；正反不多写评分，筛选保留 |
| Chrome 修复场景断言，passed / failed / skipped | 14 / 7 / 0 | **21 / 0 / 0** | 不是 21 个 Pytest；与后端/Vitest 分开计数 |
| 200 UID 记忆状态/到期日/C3 一致性，差异题数 | 冻结 1B 解释器及同两份公开 fixture 作参考 | **200/200 一致，差异 0** | 截止 `2026-12-31T15:59:59Z`；全量本轮实际重算，逐题原值保留 |
| 负担、峰值、逾期改善、性能、真实记忆效果、成本 | 未测量 | 未测量 | 本轮只验证兼容与一致性，无效果实验；执行秒数不能证明性能改善 |

浏览器并未冻结系统时钟：两轮实际观察日均为 Singapore 2026-11-30，种子评分固定为 `2026-11-20T04:00:00Z`，前后复用完全相同的初始 DB 与 JSON，SHA 在比较清单。默认午夜边界另外通过固定时钟单元测试证明。

前后截图与 API/DOM 快照（同目录有 requests.json、input-manifest.json）：

- 导入：[前](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-red-4/import/after-v1.png) / [后](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-green/import/after-v1.png)；评分历史：[前](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-red-4/import/after-v3-history.png) / [后](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-green/import/after-v3-history.png)。
- 策略切换：[前 FSRS](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-red-4/switch/after-fsrs.png) / [后 FSRS](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-green/switch/after-fsrs.png) / [后 fixed](../artifacts/1c/20261129T235012413097Z-d27e312e/browser-green/switch/after-fixed.png)。

## 全部实际结果与失败留存

完整实际命令、时间、环境、退出码、每轮代码清单及失败测试名见 [runs-index.json](../artifacts/1c/20261129T235012413097Z-d27e312e/runs-index.json)；原始文件一律为 `RUN/rounds/<label>/{command.json,stdout.txt,stderr.txt,inventory-before.json,inventory-after.json,junit.xml}`（无 JUnit 的脚本不伪造 JUnit）。每次 label 独立，已归档结果不可直接复用目的地。

| 轮次 | passed / failed / skipped 或退出码 | 说明 |
| --- | --- | --- |
| baseline-backend / baseline-frontend / baseline-build | 470/0/7；85/0/0；exit0 | 本次修改前实际运行 |
| backend-minimal-red | 11/18/0 | 原八项中后端复现；其中纯 legacy 降级夹具直接追加后忘记重建 Checkin，该项是夹具问题，不冒充产品缺陷 |
| acc001-002-005-green | 26/0/0（32 deselected） | 最小补丁与降级/空状态重点 |
| acc006-red-all-boundaries | 0/4/0（30 deselected） | 四个验证/事务边界原代码均错误放行 |
| frontend-refresh-red → green | 0/3/0 → 3/0/0 | 共享刷新、题库移除、切换池 |
| backend-minimal-green → green-2 | 81/2/0 → 83/0/0 | 两项 FK ZIP 失败来自夹具未关闭 SQLite 连接、WAL 字节未进入 ZIP；修正为明确 close 后通过，不算产品二次缺陷 |
| acc008-frozen-red | exit1，两个 ZIP 均被旧实现发布/确认 | 使用已修正坏 FK ZIP 在冻结原实现重现，保留真实外键错误和发布/确认结果 |
| acc001-default-clock-red | 0/1/0（34 deselected） | 后续增加默认观察日跨午夜只捕获一次；补丁后包含在最终全量 |
| browser-red | harness error，未执行业务断言 | 冻结副本 importer 缺上级 frequency_rules.py；补齐冻结原文件副本，无应用修复效果主张 |
| browser-red-2 / -3 / -4 | 各 14/7/0，exit1 | 保留所有原始失败；-4 固定非空筛选、记录完整输入，为主要前后对照 |
| browser-green | 21/0/0，exit0 | 复用 -4 初始 DB/JSON 的真实 Chrome 验证 |
| committed-before → after | exit1 → exit0 | 相同三条事实、同观察日、独立连接提交后读持久四字段 |
| backend-final | **505/0/7** | 新增关键 35 例均通过，没有靠 skipped 交付 |
| frontend-candidate | **88/0/0** | 全量 12 文件；之后应用/测试代码未变 |
| typecheck / build-candidate / whitespace-final | 均 exit0 | TypeScript、生产构建及 Windows CRLF 适配的 diff 检查 |
| migration-final / legacy-final / profile-recovery | 均 exit0 | 迁移/JSON/ZIP/恢复/回退与受损旧降级副本兼容 |
| chrome-normal / chrome-restore | 各 7 检查通过，exit0 | 既有正常评分/更正/撤销/切换和恢复 pending→明确确认闭环 |

`deselected` 是定向选择未执行项，不算 passed 或 skipped。后端 7 skipped 分别为：`test_catalog` 五项私有 1250 题基线、`test_sync.test_full_registered_notes_copy_and_complete_spring_answer` 一项私有基线，以及 `test_ai_import.test_algorithm_table_acceptance_sample_and_shared_identity` 缺少公开旧 174 行算法表样本。逐个完整名称/原因见 [test-comparison.json](../artifacts/1c/20261129T235012413097Z-d27e312e/test-comparison.json)。未使用私有样本补造结果。既有 Starlette/httpx 弃用 warning 原样留存，本次不升级依赖处理。

Python 3.14.8，fsrs 6.3.3；Node v24.18.0，本机 Chrome 158.0.8127.37，环境与包清单前后相同。没有预热或重复性能实验，各轮耗时和全部单次执行值保留；Pytest 内部用时 148.99→172.47 秒、Vitest 7.54→7.32 秒仅是不同测试规模的执行记录，不能作为性能对照。

## 已执行命令和复现入口

工作目录为仓库根；记录器将子进程 cwd 固定到 `app`，强制 DATABASE_URL、IMAGE_ROOT、NOTES_ROOT、BANK_SNAPSHOT 为隔离路径，禁用私有基线。以下为历史真实命令，不可原地覆盖重跑；复验需新建 run_id 并替换所有输出目录及 label。其余红/绿命令完整保存在 runs-index 与每轮 command.json。

```powershell
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py backend-final -- .venv/Scripts/python.exe -B -m pytest -q --basetemp=artifacts/1c/20261129T235012413097Z-d27e312e/rounds/backend-final/tmp --junitxml=artifacts/1c/20261129T235012413097Z-d27e312e/rounds/backend-final/junit.xml
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py frontend-candidate -- C:/Windows/System32/cmd.exe /d /c npm --prefix frontend test
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py typecheck -- C:/Windows/System32/cmd.exe /d /c node frontend/node_modules/vue-tsc/bin/vue-tsc.js --noEmit -p frontend/tsconfig.json
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py build-candidate -- C:/Windows/System32/cmd.exe /d /c npm --prefix frontend run build
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py migration-final -- .venv/Scripts/python.exe -B scripts/verify_review_integration.py --output-dir artifacts/1c/20261129T235012413097Z-d27e312e/migration-final
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py legacy-final -- .venv/Scripts/python.exe -B scripts/verify_learning_events.py --output artifacts/1c/20261129T235012413097Z-d27e312e/legacy-final.json
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py browser-green -- C:/Windows/System32/cmd.exe /d /c node tests/review-fix-browser.cjs artifacts/1c/20261129T235012413097Z-d27e312e/browser-green after artifacts/1c/20261129T235012413097Z-d27e312e artifacts/1c/20261129T235012413097Z-d27e312e/browser-red-4
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py chrome-normal -- C:/Windows/System32/cmd.exe /d /c node tests/review-browser.cjs artifacts/1c/20261129T235012413097Z-d27e312e/chrome-normal
app/.venv/Scripts/python.exe app/artifacts/1c/20261129T235012413097Z-d27e312e/run_fix.py chrome-restore -- C:/Windows/System32/cmd.exe /d /c node tests/review-browser.cjs artifacts/1c/20261129T235012413097Z-d27e312e/chrome-restore artifacts/1c/20261129T235012413097Z-d27e312e/migration-final/source.zip
```

## 迁移、备份、回退及兼容限制

[migration-final/report.json](../artifacts/1c/20261129T235012413097Z-d27e312e/migration-final/report.json) 保存 0008→0009 旧表逐表哈希相同、纯 legacy 降级再升级、JSON v3 闭包/跨库不激活、C3 与逐题状态精确重建、新目录 ZIP v2/pending 跨两次启动/确认、新事实拒绝降级以及兼容 fixed 回退保留事件。所有迁移前独立备份 SHA、integrity 和 FK 结果均在该报告。最终 ZIP SHA256：`dfd1f2525a403aa00935bedcee9716a6844bfd17d1844b28716d5013fb38b999`。

[legacy-final.json](../artifacts/1c/20261129T235012413097Z-d27e312e/legacy-final.json) 保留 43 张旧表一致、5 事件、迁移前快照恢复、JSON/ZIP、旧回填安全降级重升、含新事实拒绝和 ACC-1A-001 双库汇合/撤销。新增 v1/v2/v3 导入回归与全量旧公共兼容回归实际通过，不放宽旧 v2 类型/配置或同 ID 语义冲突。

**0009 降级须额外满足“只有 legacy profile”**，即便新增辅助表为空，非 legacy 配置已登记也必须拒绝。此前实施记录中仅说“空辅助表可降级”不充分，本段明确纠正，原文作为首次提交历史保留。不可删除配置来通过门禁，默认功能回退始终是理解新协议的同版 fixed。

对修复前已经落入“0008+非 legacy profile”的数据库，不能用旧 reader 继续写，也不能删 profile。安全恢复办法是停写、保留原 SQLite/图片及完整文件副本，在**新的副本**升级 0009 后用兼容服务保持 fixed，验证 JSON 自读/实际导入、ZIP 恢复及明确确认；不要求先用坏 reader 导出 v2。[profile-recovery/report.json](../artifacts/1c/20261129T235012413097Z-d27e312e/profile-recovery/report.json) 在本轮公开故障副本演练，原文件 SHA 不变、profile 正文不变，恢复后 fixed，JSON/ZIP 闭环通过。没有对正式库实施此流程。

旧无所有权的空状态不能区分“曾手动 clear”与“仅查看”；不伪造历史版本，沿用旧可填空规则。已由0009记录的真实 clear 和本地 owner 则严格保护。旧时间回拨允许范围仅旧 legacy 撤销，新增 rating 约束不变。恢复外键错误拒绝而不篡改事实，修复损坏数据须另行明确处理，pending 期间不开放写入。

## 归档、保留核验与剩余事项

精确修改文件及每文件前后 SHA256 见 [preservation-audit-final.json](../artifacts/1c/20261129T235012413097Z-d27e312e/preservation-audit-final.json)；共 9 个业务/前端文件、4 个测试文件、7 个文档/计划文件。对 source-before 的 287 个受保护源文件及 **13,287 个既有归档文件**逐一核对相同，包含 D-011 原文/证据、1A/1B 已验收记录、旧提交归档、依赖锁和冻结迁移。所有既有文档仅追加，本次没有覆盖历史段落；正式库未接入。

本轮应用/测试代码版本 SHA256 为 `cefce982440d1163995e4c4391755c69722d064007be348ab83f7ce0ad32f056`（按 compile_evidence.py 中排序代码文件摘要映射规范 JSON；排除文档、样本和归档以免循环）。C4 SHA256 保持 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0`。每轮代码、数据、配置、环境、命令、随机设置、秒数及失败在清单中可追溯；无模型/Prompt 调用，字段为不适用，不冒充真实用量或成本。

最终 [delivery-index.json](../artifacts/1c/20261129T235012413097Z-d27e312e/delivery-index.json) 连接所有摘要；[manifest.json](../artifacts/1c/20261129T235012413097Z-d27e312e/manifest.json) 覆盖原始结果、输入、DB/ZIP、截图、代码快照和报告；独立 [checksums.sha256](../artifacts/1c/20261129T235012413097Z-d27e312e/checksums.sha256) 再覆盖 manifest 正文，避免循环哈希。封存后只读验算报告置于 run 目录外的同名 `-seal-verification.json`。内部只读复核未发现补丁新增 P1/P2，摘要在 RUN/internal-review.md；这不代替统筹复验。

剩余事项：等待统筹总复验；7 个明确 skipped 的私有/缺失历史样本不宣称已验证；真实记忆、每日负担改善及性能收益未测量；原 0007 可变 ORM 风险作为既有非阻塞维护项保留。本次不改既定配置、不进入第二阶段。

证据支持的简历表述：**修复追加式学习事件系统的调度重建、跨版本导入和恢复校验边界，通过公开合成样本、200 UID 逐题参考及真实 Chrome 业务闭环验证数据与页面一致性，并保留可复验的迁移和回退证据。** 当前不能声称统筹已验收、真实记忆/求职收益提升、负担下降、性能提升比例，或将测试数量增长当业务效果。
