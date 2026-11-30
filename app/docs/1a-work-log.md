# 1A 执行记录

计划：根目录 PLANS.md 的 1A；授权：2026-11-28 用户明确要求实施本单元。

- 仅执行固定间隔事件日志、迁移备份与 JSON v2；不安装依赖、不操作正式数据库、不开放后续单元。
- 基线：用户已有前端、AGENTS、架构及简历文档修改均保留。当前 main 工作区执行，用户要求保留现有修改，使用临时数据库隔离验证，不迁移或重置其工作区。
- 接口核对：动作、v1 合并和回填均产生日级事实；撤销只追加引用；checkins/review_schedules 可重建，掌握状态保持独立。
- 迁移前备份应在 Alembic 开始 schema 写入之前完成，采用唯一文件名及 integrity_check；旧 0001–0007 不改写。
- 状态：仅 1A 实施完成，提交统筹验收；不自行将统筹状态改为通过，不启动 1B。

## 实施结果与范围

- 基准代码：`f65b8bf32b1822f904cc766fb3ce808a2bebd411`；当前工作区交付，精确实现文件 SHA256、环境版本与独立 run_id 保存于 [结构化演练证据](1a-evidence.json)。数据库 head：0008；配置：legacy-fixed-v1。
- 新增冻结 0008、不可变事件/配置/请求记录、同题同日撤销关系、固定投影重建、可恢复分批回填和完成门禁。事实与旧每日投影、掌握变化和调度在现有写事务内提交。追加序号仅为本地游标。
- 新增 JSON v2 无损事件传输，保留 v1 并集语义与完整 ZIP。独立事实同日合并后，旧日级撤销逐个追加引用；题目退役后的已保存幂等请求仍能重试。
- 在线迁移前唯一 SQLite 快照及完整性检查；备份失败阻止迁移，显式 DDL 事务保证中途失败可重试；schema 与应用层回填分开。
- 架构旧 Agent 路线按 C1 修订；用户已有前端公共组件说明保留。未修改用户前端、AGENTS、简历文档或原 0001–0007；未安装依赖，未读写正式数据库。

## 实际测试（2026-11-28，Asia/Singapore）

全部命令工作目录 `app/`，使用已有 `.venv`；未启用私有 baseline。退出码均为 0。下面是实际参数化运行结果，不是函数定义数。

| 时点/命令 | passed | failed | skipped | 结果 |
| --- | ---: | ---: | ---: | --- |
| 实现前：`python -m pytest tests/test_review.py tests/test_learning_backup.py tests/test_public_bootstrap.py -q -rs` | 16 | 0 | 0 | 3.46s，先建立公开旧行为基线，保留 300 组 JS 逐字段对照 |
| 最终公开：`python -m pytest tests/test_learning_events.py tests/test_learning_event_migrations.py tests/test_review.py tests/test_learning_backup.py tests/test_public_bootstrap.py -q -rs --tb=short` | 35 | 0 | 0 | 6.45s，包含并发、回填、回放、备份、回滚与修复回归 |
| 最终全量：`python -m pytest -q -rs --tb=short` | 215 | 0 | 6 | 82.30s，含同步、图片、AI 导入和简历既有回归 |

每轮有 1 条已有 Starlette TestClient/httpx 弃用警告；未为消除警告安装或更换依赖。6 项跳过为 test_catalog 的 5 项私有旧题库测试及 test_sync 的 1 项私有全量测试，原因是未提供被忽略的 1250 题个人 baseline。复习与学习备份关键测试现使用公开 fixture，未跳过。

实现前先扩展公开题库 fixture。首次测试工具中的单独主文件复制漏掉 WAL 页面，已改用 SQLite backup API；公开题库增加合成共享目录，使旧随机轮次断言可执行。生产行为尚未修改时基线即为上述 16 通过。

## 迁移前后、往返与回滚证据

复现命令（只创建临时库，不默认选择正式库）：

```powershell
.\.venv\Scripts\python.exe scripts/verify_learning_events.py --output docs/1a-evidence.json
```

实际输出：`unchanged_tables=43, events=5, checks=passed`。结构化报告含所有 43 张旧表迁移前后行数与逻辑哈希，逐表完全相同；含 Python 3.14.8、SQLite 3.50.4、SQLAlchemy 2.0.58、Alembic 1.20.1、Pytest 9.2.0 等环境版本。报告验证 FSRS 未安装。

| 演练项 | 实际结果 |
| --- | --- |
| 空库至 head，带历史 0007→0008 | 通过；旧身份、来源、学习等 43 张旧表不变，外键检查空列表，integrity_check=ok |
| 两行旧记录映射 | 3 条日精度事实；成功与忘记并存；occurred_at/旧时区/历史版本为空，无伪造 rating |
| 回填重复执行与分批中断 | 完成后新增 0；batch_size=1 中断保留首批、当前批次回滚、写入被门禁拒绝，恢复新增余下 2 条 |
| 旧固定回放与派生重建 | 逐字段一致；掌握标记独立保留，全部撤销后的空调度亦可重建 |
| JSON v2 往返 | 事件、配置、撤销、时间精度、请求结果和学习状态相同；v1 重复/增量并集通过 |
| 完整 ZIP 新目录恢复 | 全部表逻辑行与哈希相同，事件及撤销保留；图片相关既有回归通过 |
| 迁移前快照恢复到新目录 | 43 张旧表与迁移前相同；原库及后来事实保持保全 |
| 仅旧回填库 0008→0007→0008 | 通过；旧事实哈希不变，可重新回填 |
| 有新事件/请求/导入旧来源事件时降级 | 拒绝删除事件表，事务回滚，事实保留；功能回退重建固定投影通过 |

## 并发与失败路径

- 30 个同键并发请求仅产生一份事实；无键并发继续维持同日唯一。不同合法动作串行后均保留；同键不同题目/动作返回 409，无操作请求缓存不会因稍后状态变化而生效。
- 提交前故障同时回滚事件、请求记录、每日投影与调度，原请求键可安全重试。
- 备份失败时 revision 保持 0007 且没有学习事件表；恢复备份能力后正常升级。DDL 中途注入失败后无残留新表，可再次升级。
- 真实同步流程验证改名、题目退役、题库回滚和重新发布均不修改已有事件，孤立题目保留复习记录。
- v2 拒绝配置哈希不匹配、非法评分、载荷冲突、撤销关系错误、请求与事实不一致、投影不一致。旧快照预览考虑本地后来撤销，重复导入不恢复这些事实。

各新增/修复行为先记录失败测试再实现，RED→GREEN 日志存于本地 `app/tests-*-red.log`（忽略的测试产物）；最终结果存于 `app/tests-1a-final.log` 与 `app/tests-final.log`。没有把预期失败日志当作最终通过结果。

## 审查与未实施部分

独立只读审查及三项重要问题的修复证明见 [审查记录](1a-review.md)。延后小项：ORM 约束声明与冻结 DDL 中时间精度/rating NULL 检查尚未逐项对齐；数据库实际已通过冻结 DDL 强制这些约束。0007 的既有可变 ORM 风险继续保留为维护项。

本次没有修改前端交互，未运行浏览器或前端测试；备份新版本通过原有不限定版本的上传/下载路径及后端公开路由测试验证。未验证正式库迁移、未宣称真实记忆收益、未开启 FSRS 或后续单元。统筹下一步只核对本次代码差异、35 项公开结果、215/6 全量结果、迁移/备份证据与回退边界。


## ACC-1A-001 修复提交（最新状态：待统筹复验）

2026-11-28（Asia/Singapore），仅按用户本次指令修复首次验收阻塞项；未改变 C1–C5，未进入 1B。上文 35/215 为首次实施结果，下表为本次实际结果。首次验收全文和原 `1a-evidence.json` 保留，修复证据单独归档。

### 问题与最小修复

同一 v1 在两个空 0008 库初始化、或旧库降级重升，会产生相同历史 UUID 和不同 recorded_at。旧全字段比较因此拒绝整份 v2，包括合法增量。先补回归得到 **18 passed / 3 failed / 0 skipped**，三个失败均为相同事件 ID 的事实载荷冲突。

生产修改仅在 `backend/review/event_backup.py`：增加历史事件比较规则 `legacy-local-recorded-at-v1`。仅当两侧都是已知 legacy-import/legacy-backfill、旧成功/忘记、day 精度且发生时间/时区/评分/请求键/撤销目标为空时，允许 recorded_at 不同；其他字段继续严格相同。API、撤销及未知来源保留全字段比较。保留目标事件原值，不修改事件 ID、UTC 时间或撤销引用。重复历史无新增事件，新增量仍同事务合并，语义冲突仍拒绝整份归档。

无需 schema 变更或数据迁移，0001–0008 和迁移入口均未修改。既有 0008 数据及既有 v2 格式直接由修复后的读取服务兼容；未提供重写不可变事实的脚本。新事件首次导入保留归档原字段，重复历史保持本地已存时间。移除修复不需要数据降级，但会恢复旧读取器已知的安全拒绝问题；含新事实的库仍必须保留事件表。

### 本次修改文件清单

- `app/backend/review/event_backup.py`：历史语义比较；唯一生产逻辑变更。
- `app/tests/test_learning_event_identity.py`：21 项公开回归，独立临时库及不同记录时钟。
- `app/scripts/verify_learning_events.py`：扩展跨库/降级重升汇合演练，附入实际 JUnit 统计和代码哈希。
- `app/docs/learning-events.md`：历史身份、记录时间、既有 0008/v2 兼容及回退契约。
- `app/docs/1a-work-log.md`：本追加记录。
- `app/docs/1a-acceptance.md`：保留首次验收全文，追加本次修复提交。
- `PLANS.md`：仅同步为待统筹复验，原决策和后续准入不变。
- `app/docs/1a-acc-001-evidence.json`：本次独立演练、实际测试统计与代码 SHA256。

### 实际命令与结果

工作目录 `app/`，使用已有 `.venv`。数据库通过迁移辅助函数或测试 fixture 明确指向独立临时目录；不连接默认正式库。`artifacts/acc-1a-001/` 为本次测试产物目录。

| 运行 | passed | failed | skipped | 耗时与退出码 |
| --- | ---: | ---: | ---: | --- |
| 修复前新增回归 RED | 18 | 3 | 0 | 3.64s，退出码 1；三个问题场景均按预期失败 |
| 修复后新增回归 GREEN | 21 | 0 | 0 | 3.25s，退出码 0 |
| 公开关键集及新增回归 | 56 | 0 | 0 | 9.76s，退出码 0 |
| 全量后端（含备份、同步、图片、迁移路径） | 236 | 0 | 6 | 86.34s，退出码 0 |

各轮有 1 条既有 Starlette TestClient/httpx 弃用警告；不安装依赖处理此警告。6 项跳过为 `test_catalog.py` 的 5 项和 `test_sync.py` 的 1 项私有 1250 题 baseline 测试，未将其计作通过。公开关键测试全部实际执行。

```powershell
# 修复前执行；修复后使用 green-db / green.xml / green.log 再执行相同回归
.\.venv\Scripts\python.exe -B -m pytest tests/test_learning_event_identity.py -q -rs --tb=short -p no:cacheprovider --basetemp artifacts/acc-1a-001/red-db --junitxml artifacts/acc-1a-001/red.xml
.\.venv\Scripts\python.exe -B -m pytest tests/test_learning_event_identity.py -q -rs --tb=short -p no:cacheprovider --basetemp artifacts/acc-1a-001/green-db --junitxml artifacts/acc-1a-001/green.xml
.\.venv\Scripts\python.exe -B -m pytest tests/test_learning_events.py tests/test_learning_event_migrations.py tests/test_learning_event_identity.py tests/test_review.py tests/test_learning_backup.py tests/test_public_bootstrap.py -q -rs --tb=short -p no:cacheprovider --basetemp artifacts/acc-1a-001/public-db --junitxml artifacts/acc-1a-001/public.xml
.\.venv\Scripts\python.exe -B -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp artifacts/acc-1a-001/full-db --junitxml artifacts/acc-1a-001/full.xml
.\.venv\Scripts\python.exe -B scripts/verify_learning_events.py --output docs/1a-acc-001-evidence.json --test-results artifacts/acc-1a-001/red.xml --test-results artifacts/acc-1a-001/green.xml --test-results artifacts/acc-1a-001/public.xml --test-results artifacts/acc-1a-001/full.xml
```

实际 shell 将各轮输出重定向到同目录 `.log` 并保留原退出码；JSON 的 test_runs 读取上述 JUnit 实测统计，包含 XML SHA256。RED 的 3 个失败是问题复现证据；最终公开和全量失败均为 0。

### 修复与迁移/回滚证明

- 两个空 0008 库：相同 v1 产生相同 3 个历史 ID，模拟记录时间分别为 2026-11-26T01:00:00Z 和 2026-11-27T02:00:00Z。v2 汇合成功，新增历史事件为 0；目标原时间保留，成功次数和计划逐字段不变。
- 带增量/撤销归档：保留 3 个目标旧事实，新增 1 个成功和 1 个指向原历史 ID 的撤销，事件共 5 个；请求记录和撤销引用完整，重复汇合幂等。真实语义冲突拒绝整份归档且不写入合法增量的一部分。
- 仅旧回填库：0007→0008→导出 v2→0007→0008→导入原 v2 成功；两个回填时钟不同，事件 ID 不变，目标重新回填的记录时间保留。
- 原演练继续通过：43 张旧表迁移前后行数/哈希相同，事件重建、JSON v2、完整 ZIP、新目录恢复迁移前快照、仅历史库降级重升均通过；含新事实时仍拒绝破坏性降级。
- 所有演练库 integrity_check=ok、foreign_key_check 为空。结构化证据包含本次 run_id、环境、19 个代码/测试文件 SHA256 及实际 JUnit 结果；FSRS 未安装。
- 补充 14 类同 ID 语义字段冲突断言；API 事件、撤销、未知日精度来源的仅记录时间冲突仍拒绝。评分/配置/时间格式及其余备份验证由公开关键集继续覆盖。

未修改正式数据库、用户前端、AGENTS、架构/行为基线或迁移文件；未安装依赖。首次验收记录和非阻塞维护项继续保留。本次仅提交修复证明，等待统筹复验决定是否关闭 ACC-1A-001，不自行宣告验收通过。
