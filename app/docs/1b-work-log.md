# 1B 实施记录

最新修复提交（2026-11-29，Asia/Singapore）：**修复已提交，待统筹复验**。本次仅处理 D-008 的 ACC-1B-001/002，不关闭 ACC、不宣告统筹通过，不进入 1C。下文首次提交时的状态、命令和结果保留，最新修复详情在末尾追加章节及 [修复证据](1b-fix-evidence.json)。

状态：**待统筹验收**；本记录不宣告统筹通过。2026-11-29 Asia/Singapore 用户冻结 C4 并仅授权 1B，追加 D-007，保留 D-006 及提案阶段记录。

冻结配置：fsrs==6.3.3、默认 21 维、retention=0.9、空步骤、fuzz=false、1..36500 日、新加坡日零点锚点。完整 SHA256 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0` 已按提案 JSON 核对。

实施前证据：`app/artifacts/1b/20261128T164100441338Z-1b/`，已保存 248 个既有工作区文件哈希、Git 状态、Python 3.14.8/依赖环境、配置和数据缺口清单。公开关键集 `before-public-2/results.xml`：56 passed / 0 failed / 0 skipped，临时 DATABASE_URL 明确指定。`before-public` 记录捕获器相对可执行路径启动失败（测试未启动），修正捕获器后以新目录重试，旧目录未覆盖。

执行顺序：失败回归 → 精确安装/导入 → 端口/适配/回放 → 公共配对输入与固定输出先封存 → FSRS 候选/重复计时 → 兼容与全量测试 → 回滚/证据完整性 → 待统筹验收。

范围判断：用户指定当前目录且 1A/用户修改尚未提交，继续原位增量工作并以实施前逐文件哈希保护既有修改；不建立缺失这些修改的独立 checkout。离线逻辑独立于业务 replay，避免写实验配置破坏严格 v2。无业务迁移、无新 API/UI、无后台服务。

## 实现与接入

- `scheduler.py` 定义自身 Feedback/状态及调度端口，固定兼容适配调用原 `domain.summarize`；仅 `fsrs_adapter.py` 导入 SDK。库类型不出适配层；精确版本/运行检查、显式 ID/时间/状态、空步骤和关闭 fuzz，首次四级得到 1/1/2/8 天，实际参考输出已归档。
- `offline_profiles.py` 和 `fsrs_profile_v1.json` 保存不可变离线配置与完整哈希，版本变化产生独立 ID/状态；测试中的 0.95 仅用于版本隔离，不改变已冻结 0.9。`offline_calendar.py` 使用 tzdata 2026.6 包内规则，不依赖操作系统时区。
- `offline_replay.py` 校验明确的 v1/v2 文件与独立评分集，先截断到固定时刻、再核对撤销和单日唯一；无有效评分沿用固定计划，首次有效评分冷启动。有效前缀不变才增量，否则重放该题；旧事实从不预热。撤销目标日与撤销发生时刻分别表达，日内真实时间不被调度锚点覆盖。
- `offline_report.py` / `replay_learning.py` 先 freeze 固定影子输出，再 compare。C3 已有成功前提、独立事实并集、共同 UID 分母和首次 Again 无固定计划的覆盖项都有测试。业务表/备份 Schema 未改，原事件不可变和冲突校验未削弱。
- 原始文件 SHA256、截止快照哈希、有效事件序列哈希分开保存。输出原子发布且拒绝覆盖；代码/基线/配置改变则拒绝发布。输入预检失败也有独立 attempt 目录；失败状态、traceback、命令及摘要清单保留，不能误标 complete。

## 实际测试与失败记录

所有命令的完整 argv、工作目录、UTC 起止、退出码、显式临时 DATABASE_URL、原始 stdout/stderr 和逐轮数据清单位于上述 run 根的对应子目录。各子目录以本 run_id 加目录名唯一定位，不重用旧结果。工作区提交 `f65b8bf32b1822f904cc766fb3ce808a2bebd411` 不能代表用户未提交的实现，因此另存逐文件哈希。

| 运行 | passed | failed | skipped | 证据及边界 |
| --- | ---: | ---: | ---: | --- |
| 实施前公开关键集 | 56 | 0 | 0 | `before-public-2/results.xml` |
| 首轮端口/回放 | 45 | 0 | 0 | `green-core/results.xml` |
| CLI/夹具与后续边界 | 50、55、65、66（逐轮） | 0 | 0 | `green-cli`、`green-fixture`、`green-runtime-calendar`、`green-review`；这些是重叠运行，不能相加作为独立通过数 |
| 首次全量后端 | 302 | 0 | 6 | `full-backend/results.xml`；包含当时 66 项 1B 和 56 项公开关键集，均无跳过 |
| 最终全量后端 | **304** | **0** | **6** | `final-full-backend/results.xml`；最终 68 项 1B 和 56 项公开关键集均通过、无跳过；补齐完整样本增量/配置升级及失败计时归档验证后再跑 |
| 私有基线跳过 | — | — | **6** | catalog 5 项、sync 1 项依赖未启用的私有题库 baseline；不能当成通过，不用正式库补跑 |

TDD 原始失败保留：`red-core`（缺模块 2 个 collection errors）、`red-cli`（缺报告模块 1 个 collection error）、`red-profile-id`（1 failed）、`red-fixture`（2 failed / 21 passed）、`red-runtime-calendar`（2 failed / 55 passed）、`red-review`（3 failed）、`red-future-legacy`（1 failed）。随后修复后相关集和最终全量均执行通过，旧失败未覆盖。首个捕获器启动失败不属于测试通过/失败数。另有初期文档/证据校验命令的编码/脚本语法错误，已修正后核验，不计作应用测试或测量。

只读全变更审查发现并修复三项：截止后撤销影响过去、预检失败缺少归档/失败误标 complete、业务快照混入未来事件。新增三项失败回归后转绿；未来旧事实空投影的哈希问题也先复现再修复，最终全量覆盖。未留下未处置的重要审查项。

最终补充的两项验证使用完整公开样本，证明增量与全量一致、0.95 隔离实验不改变冻结 0.9 的原状态；另注入一次计时失败，确认四次原始测量（含失败）全部保留且拒绝成功发布。旧轮日志与首次全量结果不覆盖。现有 FastAPI/Starlette TestClient 弃用告警保留，不因此安装或升级其他依赖。

安装实际命令采用 `pip install --only-binary=:all: --require-hashes -r artifacts/1b/20261128T164100441338Z-1b/fsrs-install.lock.txt --report .../install/pip-report.json`。报告保留发行物来源与摘要，安装的是 fsrs 6.3.3 通用 wheel，`typing_extensions` 已有版本未重装；不能声称重新验证了全部已安装包字节。`pip-check` 无依赖冲突。环境前后比较只有新增 fsrs 6.3.3，其余既有版本完全保留，无 optimizer 等新组件。

## 同数据前后比较

固定截止：`2026-12-31T15:59:59Z`，本地日 2026-12-31；窗口 2027-01-01..01-30。公开数据集 `fsrs-public-paired-v1` 全为合成，无私有原文、无真实评分或未来作答模拟。L 组 100 题/200 条旧日精度事实；R 组 100 题/800 条评分与 40 条撤销，有效评分 760（Again 180、Hard 200、Good 180、Easy 200）。Q 交集 200，单侧/双方无计划/拒绝均为空，未转换 100；完整 UID 与 SHA256 在报告中。

先后实际执行：`fixture-build` → `paired-freeze` → `paired-compare` → 全量测试结束 → `paired-compare-idle`。`paired-baseline/manifest.json` 在首次主样本候选计算前封存，所有候选均引用同一固定结果。首次计时与后台全量测试重叠，原始 24 值保留但不作最终性能结论；交付采用全量结束后独立运行的 `paired-candidate-idle/report.json`。同机/单进程、无随机生成、fuzz=false，2 次预热+10 次计时，交替算法顺序、每次重建状态；计时含有效事件选择、撤销、调度和业务哈希，排除进程启动/文件解析/报告写盘。

| 指标 | 单位 | 样本量/分母 | 固定对照 | FSRS 候选 | 候选−固定 | 证据与适用范围 |
| --- | --- | --- | --- | --- | --- | --- |
| 回放正确性 | 通过断言项 | 最终 68 项 1B 用例 | 相关断言通过 | 相关断言通过 | 不适用：新增能力此前不存在 | 最终 JUnit；不能据测试数量算业务提升 |
| 每日到期量 | 题/日 | 相同 Q=200、30 日 | 逐日 CSV | 逐日 CSV | 逐日 CSV | `paired-candidate-idle/daily.csv`；下一次计划，不是完成量 |
| 30 日峰值 | 题/日 | Q=200、30 日 | 20 | 20 | 0 | 同报告，未观察到峰值改善 |
| 截止点逾期量 | 题 | Q=200 | 105 | 105 | 0 | 逾期桶两侧均为 1–7 日 0、8–30 日 7、≥31 日 98；不是遗忘率 |
| 回放中位耗时 | ms/次 | 每侧 10 次，另各 2 次预热；200 题/1040 原始事实，其中 960 条有效事实 | 14.5143 | 78.5935 | +64.0792 | `timings.csv/jsonl` 保留全部值；该样本 FSRS 更慢，不声称性能优化 |
| 真实记忆效果 | 尚待后续真实指标 | 无真实四级随访 | 未测量 | 未测量 | 未测量 | 离线结果不能提供保持率收益证据 |

有效事实计数 960=200 旧事实+760 有效评分；原始 1040=200 旧事实+800 评分+40 撤销。计时处理完整截止快照（包含撤销）后才求有效集合，不把原始观察事件总数减少称为算法收益。完整 20 个计时值和预热/失败信息在 CSV，范围固定侧 14.0488..15.8185 ms、候选侧 72.6164..89.6805 ms，不根据少量运行声称 P95。L 组始终固定兼容，分层数据单列；无评分的题目没有凭空获得 FSRS 效果。

## 迁移兼容、回滚与数据保全

`legacy-drill/evidence.json` 是本次实际运行未修改的 `scripts/verify_learning_events.py` 的结果：43 张旧事实表升级前后行数/逻辑哈希一致，事件重建、幂等回填、JSON v2、完整 ZIP 往返、空库/历史库和 ACC-1A-001 双库汇合、降级重升再导入/冲突拒绝演练通过。该脚本内部使用临时数据库，输入由公开合成代码定义；其自动临时目录已按原脚本清理，保留的是详细 JSON、原始进程日志和源代码哈希，不声称仍保有其临时 DB/ZIP。相关测试的临时数据库在本 run 的 `tmp` 路径留存。

1B 没有 schema 变化，无需也没有对业务库执行 upgrade/downgrade。`rollback/reference-and-rollback.json` 记录实际功能回退：禁止 FSRS 计算和 DB 访问仍重建出相同固定结果；已归档候选状态的一个临时副本经哈希核对后删除，再从冻结输入于独立 `paired-rebuilt` 目录重建，业务哈希与原候选完全相同；三个输入前后文件摘要一致。删除的只是 `temp/rebuildable-state-copy.json`，归档原件、业务事实和旧证据全部保留。失败发布、过期配置和重试新目录另有公开回归。

交付前重新检查来源/数量/版本/哈希、输入/基线/候选/原始日志与报告缺口；结果在 [结构化证据](1b-evidence.json) 和 run 根 `delivery-audit-v2.json`、`checksums.sha256`。先前 `delivery-audit.json` 及 `summaries/1b-evidence-v1.json` 保留，最终摘要更新不覆盖旧原始运行证据。输入全部为公开虚构 UID，题库/题目版本未知（null），不冒充当前正式题库快照。原始运行证据位于被忽略的本地 artifacts，未冒充已提交远端的公开附件；公开文档仅留脱敏摘要。既有 1A 验收与证据未改，用户其他代码/前端修改未覆盖。

## 修改清单与复现

新增业务文件：`backend/review/{scheduler,offline_profiles,offline_calendar,fsrs_adapter,offline_replay,offline_report}.py`、`fsrs_profile_v1.json`。新增离线脚本：`scripts/build_fsrs_fixture.py`、`scripts/replay_learning.py`。新增测试：`tests/test_fsrs_scheduler.py`、`test_learning_replay.py`、`test_learning_offline_cli.py` 和 `tests/fixtures/{public-1a-v2,fsrs-public-paired-v1}.json`。依赖文件仅追加精确 fsrs pin；文档追加授权、接入和证据，未修改既有业务模块、迁移和前端。

以下是已执行命令的简写，工作目录 `app/`，`R=artifacts/1b/20261128T164100441338Z-1b`。真实 argv 及明确临时数据库连接见各子目录 `command.json`；将来复跑必须使用新目录，不覆盖 R：

```text
.venv/Scripts/python.exe -B -m pytest tests/test_learning_events.py tests/test_learning_event_migrations.py tests/test_learning_event_identity.py tests/test_review.py tests/test_learning_backup.py tests/test_public_bootstrap.py -q -rs --tb=short -p no:cacheprovider --basetemp R/before-public-2/tmp --junitxml R/before-public-2/results.xml
.venv/Scripts/python.exe -B -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp R/final-full-backend/tmp --junitxml R/final-full-backend/results.xml
.venv/Scripts/python.exe -B scripts/verify_learning_events.py --output R/legacy-drill/evidence.json --test-results R/before-public-2/results.xml --test-results R/green-review/results.xml
.venv/Scripts/python.exe -B scripts/replay_learning.py freeze --legacy-backup tests/fixtures/public-1a-v2.json --rating-dataset tests/fixtures/fsrs-public-paired-v1.json --fixed-profile legacy-fixed-v1 --shadow-mapping fixed-rating-shadow-v1 --as-of 2026-12-31T15:59:59Z --window-start 2027-01-01 --window-days 30 --output R/paired-baseline
.venv/Scripts/python.exe -B scripts/replay_learning.py compare --baseline R/paired-baseline/manifest.json --config R/inputs/approved-profile.json --warmup 2 --repeats 10 --order alternating --output R/paired-candidate-idle
.venv/Scripts/python.exe -B artifacts/1b/20261128T164100441338Z-1b/reference_rollback.py
```

可用于简历的事实表述：**“实现隔离于在线固定策略的 FSRS 日级适配与确定性回放，在 200 题公开合成样本上完成固定影子对照、撤销重建及证据归档，并保留旧备份兼容。”** 不能写“上线自适应复习”“提高保持率”“降低遗忘率”“降低负担/耗时”；本轮并无真实记忆收益证据，样本峰值未改善且候选回放耗时更高。提交统筹验收后停止，1C 及后续未启动。

## ACC-1B-001/002 修复提交（2026-11-29）

状态：**修复已提交，待统筹复验**。D-008 行及 [首次验收](1b-acceptance.md)、[首次验收证据](1b-acceptance-evidence.json) 均未改写；原提交与统筹归档原位保留。C4 配置 SHA256 仍为 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0`。没有安装或升级依赖、增加迁移、改在线固定策略/业务备份/评分 API/UI。

新证据根：`app/artifacts/1b-fixes/20261129T042153174775Z-54b930d7/`。起始保存 266 个工作区文件摘要、环境与配置清单，独立核对并记录旧提交/统筹归档 637 个文件及清单摘要；仅对指定公开输入做复制，未运行或改写旧复现脚本。各命令使用本 run_id 下新的唯一子目录，失败、重复比较及重建均不覆盖旧结果。每轮原始 stdout/stderr、JUnit、实际 argv/临时 DATABASE_URL、起止/退出码与数据清单保留，完整摘要在 [修复结构化证据](1b-fix-evidence.json)。

### 原因、修复和兼容策略

1. **ACC-1B-001**：原 replay 只在追加评分时调用 adapter.review；零新增直接复用缓存，且 replay 没有 incremental 的外层配置校验、注入 adapter 也未经核对。现在两个入口共用 replay 的验证：外层格式/版本/配置/截止、每题状态字段、UID/profile、phase/step、有限且合法的记忆数值、日零点/间隔/到期日、最后评分日及有效前缀均先验证。适配器的 profile 和实际参数/retention/步骤/fuzz/上限也必须与请求一致，固定侧拒绝注入 FSRS adapter。不匹配明确 ValueError；合法前缀变化（撤销、迟到或旧事实变化）按原设计重放该题，合法前缀仅处理新增评分。校验不再依赖存在下一次评分，因此零新增也不能绕过。
2. **ACC-1B-002**：原 seal 排除 manifest，比较前无法发现单独改窗口/截止/run ID。现在离线基线格式为 **`learning-offline-baseline/version=2`**，manifest.files 只列六个必要文件；完整正文写完后，独立 checksums.sha256 再覆盖这六个文件及 manifest.json，清单不包含自身，避免循环。验证同时核对格式/必要字段、精确文件集、摘要、截止/本地日/窗口、环境/输入清单/固定参考的一致性；compare 入口及发布前都执行验证。缺封存、正文单改、结构缺失或过期输入均不发布，失败原因/traceback/原始副本留在新 attempt/failed 目录。

旧离线 v1 明确拒绝，不能静默补封存或就地改版本号；用同一份原始公开输入在新目录重新 freeze。业务 JSON v1/v2、四级输入格式 v1 和派生状态格式 v1 未变，合法旧状态经完整校验仍可复用。改变统计口径须创建另一个明确、完整封存的新基线。SHA256 提供相对于保留清单的内容一致性，不提供清单与全部内容被一起重写后的身份认证；本次未引入签名或服务。

### 修复前后测试与对照

| 验证 | 修复前/原始证据 | 修复后/本轮证据 | 分母与限制 |
| --- | --- | --- | --- |
| 原四类配置/内层复用缺陷 | 统筹 4 次 unexpected-success | 本轮 verification 中 4 类均明确拒绝 | 公开合成、禁止 SQLite；0.95 只用于独立版本隔离 |
| 新失败回归红轮 | 27 passed / 64 failed / 0 skipped / 0 errors | 原始结果保留于 `red/results.xml`，不改写成成功 | 红轮 91 项，之后旧格式测试拆为 2 个分支并加新窗口正例，新集为 93 项 |
| 共同同名断言 | 27 passed / 63 failed | 90 passed / 0 failed | 对共同 90 项逐项配对；原旧格式 1 项由上述两个分支覆盖，不把新增用例数当成业务提升 |
| ACC-001 定向及已有调度/回放 | — | 134 passed / 0 failed / 0 skipped | `green-001/results.xml` |
| ACC-002 定向及正常 CLI | — | 25 passed / 0 failed / 0 skipped | `green-002/results.xml`，为补完两个兼容分支前的运行；后由公开/全量覆盖最终 17 项封存测试 |
| 最终公开关键集 | 既有 124 项先前由统筹通过，两个缺陷未被其覆盖 | **217 passed / 0 failed / 0 skipped** | 原 68 项 1B + 56 项 1A 公开回归 + 本次 93 项；`public-regressions/results.xml` |
| 最终全量后端 | 原交付 304 passed / 0 failed / 6 skipped（历史） | **397 passed / 0 failed / 6 skipped / 0 errors** | `full-backend/results.xml`；6 项仍为私有 baseline（catalog 5、sync 1），不当作通过 |
| 200 题逐题状态/到期日 | 原业务哈希 `ddfe6961d8f26f3a4b01d8ece6efe4dbb5591ee28bc00ac2794ccb71cf36ca99` | 修复后、零新增、完整增量及重建均一致 | 同一公开数据、同截止、同 C4；`verification/report.json` |
| 单独修改窗口/截止/run ID | 原统筹仅改窗口后成功发布 1 日结果 | 新副本三类 verify/compare 均拒绝，未发布成功目录 | 原 manifest 与新副本、失败日志均保留；旧格式也明确拒绝 |
| 真实记忆效果/性能优化 | 无真实随访；此次不设性能改善目标 | **未测量** | 主样本 compare 为功能验证，warmup=0/repeats=1，全部计时原值保留，不据少量值或与全量并行时的耗时声称收益 |

样本仍为 200 全局虚构 UID、200 条旧日事实、800 条合成评分、40 条撤销、760 条有效评分；没有私有原文、真实评分或按计划完成的模拟。固定截止 `2026-12-31T15:59:59Z`，窗口 2027-01-01..01-30；共同集合仍为 200，未转换 100。代码/数据/配置版本、来源/数量/哈希/缺失项在前置清单、每轮 data-inventory 与最终交付审计中分别记录。保留 FastAPI/Starlette 原有弃用告警，不为此安装额外依赖。

### 实际命令与证据路径

工作目录 `app/`，令 `R=artifacts/1b-fixes/20261129T042153174775Z-54b930d7`。以下是已执行命令简写；完整可核对 argv 和显式临时数据库连接在各子目录 command.json。复跑必须使用新输出目录：

```text
.venv/Scripts/python.exe -B -m pytest tests/test_learning_reuse_boundaries.py tests/test_learning_baseline_seal.py -q -rs --tb=short -p no:cacheprovider --basetemp R/red/tmp --junitxml R/red/results.xml
.venv/Scripts/python.exe -B -m pytest tests/test_learning_reuse_boundaries.py tests/test_learning_baseline_seal.py tests/test_fsrs_scheduler.py tests/test_learning_replay.py tests/test_learning_offline_cli.py tests/test_learning_events.py tests/test_learning_event_migrations.py tests/test_learning_event_identity.py tests/test_review.py tests/test_learning_backup.py tests/test_public_bootstrap.py -q -rs --tb=short -p no:cacheprovider --basetemp R/public-regressions/tmp --junitxml R/public-regressions/results.xml
.venv/Scripts/python.exe -B -m pytest -q -rs --tb=short -p no:cacheprovider --basetemp R/full-backend/tmp --junitxml R/full-backend/results.xml
.venv/Scripts/python.exe -B scripts/replay_learning.py freeze --legacy-backup R/inputs/public-1a-v2.json --rating-dataset R/inputs/fsrs-public-paired-v1.json --as-of 2026-12-31T15:59:59Z --window-start 2027-01-01 --window-days 30 --output R/sealed-baseline
.venv/Scripts/python.exe -B scripts/replay_learning.py compare --baseline R/sealed-baseline/manifest.json --config R/inputs/approved-profile.json --warmup 0 --repeats 1 --output R/candidate
.venv/Scripts/python.exe -B artifacts/1b-fixes/20261129T042153174775Z-54b930d7/verify_fixes.py
```

`verification/report.json` 保存原四类拒绝、完整样本增量/零新增/重建相等、旧格式拒绝，以及三个篡改副本的拒绝证据；`sealed-baseline/checksums.sha256` 独立覆盖 manifest，根 `checksums.sha256` 封存本轮证据。所有旧证据逐文件摘要复核，未清理唯一输入或失败产物。原 1A 演练不冒充本次重新执行；本次相关兼容证据为实际执行的公开 56 项及全量后端。

修改清单：修改 `backend/review/offline_replay.py`、`fsrs_adapter.py`、`offline_report.py`；新增 `tests/test_learning_reuse_boundaries.py`、`test_learning_baseline_seal.py`；仅追加/更新本实施记录、architecture.md、PLANS 当前提交状态，并新增 `docs/1b-fix-evidence.json`。稳定业务模块、依赖、迁移、前端及旧验收证据不变。

可用于简历的事实：**“补齐离线调度缓存的配置/状态边界与基线元数据封存校验，使用公开合成样本验证异常拒绝、正常增量及重建一致性。”** 目前不能声称统筹已通过、ACC 已关闭、FSRS 已上线或负担/记忆/性能提升。旧离线 v1 的明确拒绝、6 项私有测试跳过及既有 0007/ORM 维护项仍需如实说明；超出本次两项修复的后续工作不启动。
