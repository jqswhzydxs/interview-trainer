# 1B FSRS 精确配置提案

用户确认追加（2026-11-29，Asia/Singapore）：第 3.2 节完整配置及 SHA256 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0` 已冻结，仅授权实施 1B。实现必须采用统筹修订的 C3 影子规则、共同 UID 分母及截止点；此前候选/未运行表述保留为提案阶段历史，实际结果见 [1B 实施记录](1b-work-log.md)。1C 仍未授权。

日期：2026-11-29，Asia/Singapore。状态：**统筹技术审核完成，等待用户确认；C4 尚未冻结，未获准安装或实施。** 详见 [审核记录](1b-fsrs-review.md)。

依据：[AGENTS.md](../../AGENTS.md)、[PLANS.md 的 1B 与 C1–C5](../../PLANS.md)、[架构](architecture.md)、[行为基线](behavior.md)、[学习事件契约](learning-events.md)、[1A 验收记录第 6 节](1a-acceptance.md)。D-004 已通过 1A 并关闭 ACC-1A-001；允许配置提案，不等于允许 1B 实现。本文件不修改该决策或 C1–C5。

## 1. 集中推荐与审核事项

下表是本次推荐方案。数值、步长和应用层日期策略均待用户确认，不能将“推荐”解释成“已批准”。

| 项目 | 推荐值/方案 | 依据与主要风险 |
| --- | --- | --- |
| Python 实现 | Open Spaced Repetition 官方 `py-fsrs`，发行包 `fsrs==6.3.3` | 2026-11-13 发布；固定精确版本，不跟随 main 或浮动升级 |
| 模型与默认权重 | FSRS-6，完整 21 维默认向量，见第 3 节 | 不拟合个人参数；模型版本与 Python 包版本分别记录 |
| 保持率 | **0.9 候选，未批准** | 与该包默认值一致，便于建立基线；不是已测得的个人最优值或真实记忆率 |
| fuzz | `enable_fuzzing=false` | 配合显式时间、状态和稳定顺序保证回放；仅固定随机种子不足以替代关闭 fuzz |
| 学习/重学步长 | `learning_steps=()`、`relearning_steps=()`，序列化为秒数组 `[]`、`[]` | 关闭额外短步长，直接使用库计算的整日间隔；首次 Again 也进入 Review 状态，不设置独立重学阶段 |
| 间隔上下限 | 库的 1 天下限、`maximum_interval=36500` 天上限 | 保留库默认上限，避免无依据增加另一个截断参数；长间隔风险先在离线报告列明 |
| 日级时间 | Asia/Singapore 本地日零点映射 UTC，显式传入库；真实发生时间另存不改 | 避免相邻日期但不足 24 小时被按同日计算；这是项目的日级适配规则，不是库默认行为 |
| 旧历史 | C2 方案 A：不推断四级评分、不预热；首个有效真实评分冷启动 | 无评分的题目继续沿用固定计划，不能据旧布尔历史估计 FSRS 记忆收益 |
| 1B 产物位置 | 配置清单、评分样本、派生状态和报告放在离线文件；不向业务配置/事件表写实验数据 | 当前 v2 备份只认识固定配置和旧事件，直接插入 FSRS 配置会破坏自导出回读 |
| 在线行为 | 仍为 `legacy-fixed-v1`，旧四种 action 不变 | 1B 不开放四级评分 API/UI，不提供在线策略切换，不替用户改计划 |
| 必要数据库迁移 | 推荐范围内 **0 个** | 与 PLANS“如需持久化再新增 0009”一致；若要求入业务库持久化，另审迁移与备份协议后再实施 |

集中待决定项：是否选择 6.3.3 及下述运行版本；是否批准 0.9；是否批准空学习/重学步骤及 Again 状态含义；是否批准日零点锚点和严格日期规则；是否批准仅离线文件的 1B 范围。数值冻结和实施授权应分别记录。文档审核不能代替本机兼容验证。

## 2. 官方调研与 Python 3.14.8 证据等级

### 2.1 实现、版本及供应链信息

推荐官方 [open-spaced-repetition/py-fsrs](https://github.com/open-spaced-repetition/py-fsrs)，包名 `fsrs`。查询时 PyPI 和官方发布页均列出 6.3.3；[PyPI 精确版本页](https://pypi.org/project/fsrs/6.3.3/) 的发布日期为 2026-11-13，[v6.3.3 发布说明](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.3.3) 说明该版修复 fuzz 区间约束。选择该稳定补丁版本，不因本配置关闭 fuzz 而回退补丁。此前 [v6.3.2](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.3.2) 已修正同日 Hard 稳定度下限。

[标签引用](https://api.github.com/repos/open-spaced-repetition/py-fsrs/git/ref/tags/v6.3.3) 对应提交 `e40a5a74799a12c9b15e01559a9b2c9f6be7a648`。后续将提交与包版本同时入清单；不能仅记录“FSRS 6”。[v6.0.0 说明](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.0.0) 将模型升级为 FSRS-6、参数数量改为 21；模型代际与包的 6.3.3 补丁号含义不同。

| 信息 | 官方资料与本次结论 |
| --- | --- |
| 许可证 | [v6.3.3 LICENSE](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/LICENSE)：MIT，版权方 Open Spaced Repetition；发布时保留相关许可声明 |
| Python 要求 | [v6.3.3 pyproject.toml](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/pyproject.toml) 和 [PyPI JSON](https://pypi.org/pypi/fsrs/6.3.3/json)：`Requires-Python >=3.10` |
| 必选直接运行依赖 | 同上：仅 `typing-extensions`，上游没有给版本界限；本项目候选锁为已有 `typing_extensions==4.16.0` |
| 该依赖的声明 | [typing-extensions 4.16.0 元数据](https://pypi.org/pypi/typing-extensions/4.16.0/json)：Python >=3.9，分类包含 3.14，直接运行依赖为空；仍不是本项目集成测试结果 |
| 可选依赖 | `optimizer` extra 包含 torch、numpy、pandas、tqdm；不选择 optimizer/dev extra，不安装这些组件 |
| 构建依赖 | sdist 构建声明 setuptools>=61.0.0、wheel；推荐使用发布的通用 wheel，不为本任务引入源码构建 |
| 上游 3.14 证据 | [精确标签的 CI 配置](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/.github/workflows/test.yml) 将 3.14 列入 ubuntu-latest 的基础测试矩阵；[v6.2.0 说明](https://github.com/open-spaced-repetition/py-fsrs/releases/tag/v6.2.0) 也记录过 3.14 RC 测试工作 |

以下为 [PyPI 精确版本元数据](https://pypi.org/pypi/fsrs/6.3.3/json) **声明的**发行物摘要。本次没有下载发行物、解包或复算其摘要；不是本机供应链核验结果。

| 发行物 | SHA256 |
| --- | --- |
| `fsrs-6.3.3-py3-none-any.whl` | `0e06323c564fdb429bf65f8d0d3d5ace05b19e005ac080f015dc8631ad3901e2` |
| `fsrs-6.3.3.tar.gz` | `916ef5c7de96508c9077e1888b9786ef33babb3f59ac3108926cebfcaadccff6` |
| `typing_extensions-4.16.0-py3-none-any.whl` | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8`，来源为该依赖的上述 PyPI 元数据 |

### 2.2 不能混淆的三种证据

| 等级 | 本次取得的内容 | 可以作出的判断 |
| --- | --- | --- |
| 官方声明 | Python 下限、通用 wheel 标签、依赖、CI 的 3.14 配置 | 3.14.8 没有被版本声明排除；上游有 3.14 测试意图 |
| 源码静态判断 | [调度器](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/fsrs/scheduler.py) 的普通 Python 计算；[包入口](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/fsrs/__init__.py) 延迟加载 Optimizer | 基础调度路径可避开优化器的重型依赖，具备兼容候选条件 |
| 本机实际验证 | **未安装 fsrs，未执行导入、计算、测试或 pip 检查**；Python 3.14.8 与现有锁版本来自用户给定环境、1A 记录及锁文件 | **尚未验证 Windows/Python 3.14.8 兼容**；不能写“已兼容”或“已通过” |

没有核验上游某次 CI 运行的成功结论，也没有证明其使用 3.14.8 或 Windows。获批后的首道门是项目虚拟环境中的安装、导入、固定向量计算和完整相关回归；失败时提交证据，不擅自换 Python 或升级现有依赖。

## 3. 完整候选配置及版本标识

### 3.1 参数与日级步骤

以下 21 个数按 `w[0]…w[20]` 顺序取自 [v6.3.3 DEFAULT_PARAMETERS](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/fsrs/scheduler.py#L29-L51)，末项展开其 `FSRS_DEFAULT_DECAY` 常量；不改写为旧 19 维权重，不做个人训练。

```text
[0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194,
 0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629,
 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542]
```

0.9 只作为建议起点，与 [官方使用说明](https://pypi.org/project/fsrs/6.3.3/#usage) 的默认值一致，便于归因。它是模型调度目标，不保证真实回忆达到 90%。未来可在同一明确评分数据集上独立比较 0.85/0.95 的模型计划负担，每个值生成独立配置；没有数据前不选“个人最优保持率”。

学习/重学的可行取舍如下。推荐 A，B/C 为审核取舍说明，未选用。

| 方案 | 精确步骤 | 结果与取舍 |
| --- | --- | --- |
| **A：推荐** | `learning_steps=()`；`relearning_steps=()` | 关闭两个额外步骤序列，首次评分及遗忘直接走整日间隔，最少的应用层修补；Again 不进入独立 Relearning 状态，业务薄弱标记仍独立 |
| B：单个日步长 | 两者均 `(timedelta(days=1),)` | 库在首步 Hard 分支可能乘 1.5，得到 36 小时；需要另定舍入和阶段语义，不能仅凭参数写“1 天”就声称完全日级 |
| C：保留库默认 | 学习 1/10 分钟，重学 10 分钟 | 与 C3 日级单有效反馈不匹配，不带入本项目 |

空步骤是 [官方说明支持的配置](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/README.md#custom-parameters)。上面的状态与 1.5 倍分支解释来自精确版本源码静态检查，未作运行验证。方案 A 仍使用默认完整权重；没有删除同日模型参数或通过改权重禁用短期公式。

### 3.2 可计算哈希的配置正文

下面 JSON 是完整候选 `config`，不是插入 `scheduler_profiles` 的数据，也不是已批准配置。步骤统一用整数秒表示，空数组转换为库的空元组；未知字段、布尔冒充数字、非有限数或错误向量长度应在未来适配入口拒绝。

```json
{
  "profile_schema": "fsrs-offline-profile-v1",
  "algorithm_family": "FSRS-6",
  "implementation": {
    "distribution": "fsrs",
    "version": "6.3.3",
    "source_commit": "e40a5a74799a12c9b15e01559a9b2c9f6be7a648",
    "wheel_sha256": "0e06323c564fdb429bf65f8d0d3d5ace05b19e005ac080f015dc8631ad3901e2"
  },
  "adapter_version": "fsrs-day-v1",
  "parameters": [0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542],
  "desired_retention": 0.9,
  "learning_steps_seconds": [],
  "relearning_steps_seconds": [],
  "maximum_interval_days": 36500,
  "enable_fuzzing": false,
  "time_policy": {
    "timezone": "Asia/Singapore",
    "library_timezone": "UTC",
    "effective_review": "local-day-start-to-utc-v1",
    "interval_rounding": "py-fsrs-round-clamp-v6.3.3",
    "due_day": "exact-local-midnight-v1",
    "mixed_timezone": "reject"
  },
  "event_policy": {
    "ratings_per_day": 1,
    "rating_mapping": {"1": "Again", "2": "Hard", "3": "Good", "4": "Easy"},
    "replay_order": "local_day,event_id-after-retractions-v1",
    "same_day_conflict": "reject",
    "legacy_history": "cold-start-on-first-explicit-rating-v1",
    "legacy_warmup": false
  },
  "state_schema_version": 1,
  "runtime_spec": {
    "python": "3.14.8",
    "typing_extensions": "4.16.0",
    "tzdata": "2026.6",
    "float_precision": "binary64"
  }
}
```

正文哈希规则与项目现有 `review/scheduler_profiles.py::config_hash` 的排序/分隔规则相容：UTF-8、键排序、无多余空格、`ensure_ascii=False`，严格拒绝 NaN/Infinity；在指定 Python 版本下序列化数值。哈希只覆盖上面 JSON 对象，不含外层 ID、哈希自身、审批状态或报告执行时间。原 `legacy-fixed-v1` 配置与哈希一字不改。

- 候选完整 SHA256：`2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0`。
- 候选配置 ID：`fsrs6-py633-sg-day-r090-v1-2d73a6e1f5c6`；短后缀用于阅读，完整哈希用于冲突核对。
- 算法族 `FSRS-6`、包版本 `6.3.3`、适配器 `fsrs-day-v1`、状态 schema `1` 分别记录。任何影响计算的权重、保持率、步骤、日期解释、实现或运行基准变更都生成新配置与完整回放，不原位更新。
- 上述哈希仅用标准库按文档正文计算，**不是运行 FSRS 的验证结果**。正式冻结前仍需逐字审核正文；修改任一选项都重算 ID/哈希。

## 4. 时间、舍入与确定性契约

本节为推荐的应用规则，需随 C4 一并审核。库要求 UTC；源码以整数 `.days` 计算已过时间，见 [review_card 与 retrievability](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/fsrs/scheduler.py#L196-L251)。仅做真实时间的时区转换仍可能把跨午夜的两个反馈当作同日。

1. **事实时间**：保留 `occurred_at` 的真实 UTC 时刻、原 `local_day`、当时 `timezone`。评分必须有真实评分来源与明确时间；拒绝 naive datetime、非法日期和时区/日期不一致，不给旧历史补时刻。
2. **调度时间**：对可用四级评分，将 `local_day 00:00:00 Asia/Singapore` 转为 `datetime.timezone.utc`，作为派生 `effective_review_at` 显式传给库。实际发生时间只用于事实与截止过滤，绝不被锚点覆盖；库生成的 ReviewLog 也只是派生计算记录。
3. **例子**：2026-11-29 23:59 与 11-30 00:01 两个新加坡反馈，相应计算锚点为 11-28 16:00Z 与 11-29 16:00Z，差一整天；事实仍保留真实相隔两分钟。该日级近似应在报告明示。
4. **间隔舍入**：采用该库 `_next_interval` 的 Python `round`（半值到偶数），然后限制到 `[1,36500]` 天，不额外使用 ceil、floor 或二次改写。空步骤、关闭 fuzz 后，库输出应是 UTC 锚点加整数天。应用把 due 转为新加坡日期，验证落在当地零点且至少晚一日；非整日结果视为配置/实现不匹配，失败退出，不静默舍入。
5. **到期判定**：离线日队列使用 `due_day <= as_of_local_day`，当天零点起属于到期；不按真实作答时刻再等待 24 小时。保存原库 due UTC 与业务 due_day，显示层只格式化，不重新算日期。
6. **时区版本**：候选仅覆盖 Asia/Singapore；使用锁定 `tzdata==2026.6` 包内规则作为解析来源，避免自动选择不同 OS 时区库。已有 `LEARNING_TIMEZONE` 若不同，在线固定服务仍照旧；离线任务须显式选择另一个经审核的配置或拒绝，不能改环境变量或重解释旧日期。DST 地区不在本候选的验证承诺内。

确定性还需要显式传入所有库状态与时间。[Card 源码](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/fsrs/card.py) 的默认 ID/due 会读取时钟；适配器拟使用 `int(SHA256(question_uid 的 UTF-8).hexdigest(),16)` 作为内部整数 ID，显式传入 due、last_review、state、step、stability、difficulty。内部整数不替代稳定字符串 UID，也不进入 API。新卡使用当前评分的调度锚点作为初始 due，记忆状态为空。禁止计算路径依赖 `now()`、默认 ID 或默认 fuzz；诊断 retrievability 也传固定截止时刻。

在同一已锁环境中，重复回放应产生相同业务状态与日期；跨环境浮点比较采用预先声明的 `rel_tol=1e-12/abs_tol=1e-12`，日期和事件选择必须完全相同。容差仅用于测试，不把记忆状态舍入后继续迭代。报告的 run_id、生成时间不参加确定性业务结果哈希。

## 5. 历史策略、事件顺序与适配器边界

### 5.1 C2/C3 不变

- 旧成功、旧忘记、查看和掌握标记都不映射成 Again/Hard/Good/Easy，不调用 FSRS 预热。
- 没有有效真实评分的题目继续由 `legacy-fixed-v1` 解释原记录、使用原到期日。1B 不写业务卡状态或改在线计划。
- 首个未撤销的真实四级评分才创建空 FSRS 状态并应用该评分；撤销首次评分后，从剩余有效评分重新找冷启动点。若全部撤销，返回未转换状态并按剩余独立旧事实恢复固定计划，不能保留空壳 FSRS 记忆。
- 一题一天一个有效四级反馈，改分先撤销再追加；首次 Again 的旧布尔模型不可表达限制仍按 C3 在对照/回退报告标出，不伪造一个成功日期。

范围继续遵守 C5：只调度全局稳定 UID；私有简历副本通过来源关联参与原题复习，不建立私有副本 FSRS 身份，也不新增耗时、自信度或提示次数字段。

1A 目前没有真实四级评分入口。1B 的四级用例使用**明确标记的公开合成评分集**；以后有真实、明确授权的评分样本才作为观察数据。没有真实评分的旧库在该冷启动策略下不会凭空产生 FSRS 差异，必须如实报告“未转换/缺评分”，不能偷偷把旧 checkin 当 Good。

### 5.2 纯业务输入输出

| 边界 | 拟定内容 |
| --- | --- |
| 端口输入 | 稳定 question_uid；自有状态 DTO 或空值；评分整数 1..4；真实发生时间/本地日/时区；不可变配置 ID/完整哈希；适配器派生的 UTC 锚点 |
| 端口输出 | 自有枚举的 phase/step、stability、difficulty、last_effective_review_at、due_at_utc、due_day、配置/实现版本；错误为业务错误分类 |
| 回放包络 | 事件 ID/类型/撤销目标、快照游标、题库或题目版本（未知为空）、数据集来源/版本/哈希、固定截止时刻、代码版本 |
| 唯一 SDK 边界 | `fsrs_adapter.py` 内构造/读取 Card、Rating、State、ReviewLog；不把库对象、枚举、序列化 Card JSON 作为核心模型或 API Schema |

`legacy` 适配器继续调用既有 `summarize`。FSRS 输出不填入旧 `ReviewSchedule.stage/count` 假装同义；成功日期数从事实的兼容规则计算，记忆状态与业务标记独立。配置本身也使用自有结构，不能把 `Scheduler.to_dict()` 当成全部版本治理信息。

### 5.3 快照、撤销与增量

1. 固定输入文件/事件快照、`as_of_utc`、配置和题库快照。真实事件按发生时刻过滤截止点；旧日精度历史按原日期过滤，不推测日内顺序。晚于截止点的撤销不影响过去报告。
2. 在快照内核对 ID/引用及有效撤销，先求有效事实集合，再选四级评分。目标缺失、跨题/跨日、不支持的重复撤销继续按 1A/C3 拒绝；不尝试撤销库状态中的某个字段。
3. 有效评分按 `(local_day,event_id)` 排序；同日有两条不同有效评分则报冲突，不按追加序号或 recorded_at 任取一条。排序的 ID 是确定性兜底，不替代每日唯一规则。
4. 数据库 `sequence` 只作快照游标，不作跨库身份或评分发生顺序。晚导入更早评分、撤销或改分需要从该题冷启动重放；仅严格追加且不改变有效前缀时才增量应用。
5. 保留原始归档 SHA256 和另一个业务有效事件序列哈希；业务哈希不含本地 sequence/报告时间，对 1A 已明确的重复旧事实沿用 ACC-1A-001 语义比较。真实评分、API 和撤销不能泛化使用 recorded_at 放宽规则。
6. 状态以 `(question_uid, config_hash, state_schema_version, input_snapshot_hash, as_of)` 隔离，记录最后应用事件和输入游标。每个 run_id 使用新目录，先写临时文件，验证后原子发布，已发布结果不覆盖；重试核对原输入哈希。若未来允许发布入库，须另审事件游标/配置/题库版本的并发核对；过期回放不得覆盖新状态。

## 6. JSON v2 的现实限制与兼容方案

本次静态核对得到以下现状，不能据 0008 中预留 rating 类型就认为备份链路已支持 FSRS：

| 现有位置 | 当前限制 | 直接扩展的后果 |
| --- | --- | --- |
| `event_backup.validate` | profiles 必须**精确等于**只有 legacy-fixed-v1 的列表，并校验其固定内容/哈希 | 新增一条 FSRS profile 后，当前导出器会导出全部配置，当前读取器却拒绝自己的备份 |
| `EventData` | profile_id 固定 Literal；类型只允许旧成功、旧忘记和撤销；rating 必须为空 | 真实评分无法通过 v2 校验 |
| `transport_records` / `review.replay.records_from_events` | 前者按旧标记组装，后者明确拒绝 rating | 只放宽 Schema 会遗漏/误投影评分，重建也不能安全执行 |
| 请求与引用校验 | 只认识旧四种动作和旧撤销关系；事务内做载荷冲突检查 | 不能只增加配置注册、放开未知字段或绕过验证 |

**推荐 1B 避开业务协议变更**：在代码中的独立离线配置清单和报告中保存 FSRS 配置/完整哈希，派生状态保存在 run 目录；不向业务 `scheduler_profiles`、`learning_events`、`review_requests` 或 `checkins/review_schedules` 写入实验内容。离线 CLI 默认消费明确提供的 1A v2 备份文件和单独的合成评分数据集，不默认连数据库，不把合成数据通过 `/backup/import` 灌入业务库。实验文件有独立格式标识，不伪装成 v2 学习备份。

这样已有 v1/v2 的读写和 ACC-1A-001 兼容规则保持原样，完整 ZIP 仍保全业务事实；离线产物与输入数据单独归档，并能从输入重新生成。1B 不需要为了“持久化实验配置”提前做 0009。

**1C 前的协议门槛（仅识别，不在 1B 实施）**：如要在业务库注册 FSRS 配置并产生 rating，应成套设计按配置版本校验的 registry、按事件类型的严格 Schema、C3 兼容投影、请求/撤销、导出和原子导入。旧 legacy 配置内容/哈希不变，新读取器必须继续完整读取现有 v1/v2；未知配置/真实载荷冲突仍拒绝。若维持 v2 外形并扩展已注册类型，明确能力版本与最低读取器；若需要改变结构，另审格式升级，不能静默放宽。**旧的 1A 二进制不能被承诺读取带 FSRS 事实的新归档。** 回退目标须是理解事件和新协议的固定策略服务；有损旧格式导出若以后提供，必须列出 C3 首次 Again 等损失并另获批准。

## 7. 1B 验证方案与成功标准（全部未执行）

固定候选配置和时钟，先做公开 fixture 与参考值，再实现适配；不得依赖私有 baseline 才运行关键断言。1B 获批后记录每轮命令、运行环境、代码/输入/配置哈希、passed/failed/skipped，跳过不计作通过。

| 验证类别 | 用例与成功标准 |
| --- | --- |
| 参考计算 | 用精确版本库的直接调用作参考，显式传入相同参数、状态与 UTC 锚点；比较记忆状态、阶段和 due。另用独立公式/人工日期断言，避免只在测试里再次调用适配器生成期望值 |
| 四级与冷启动 | 1/2/3/4，空状态，未知/越界评分、布尔评分、非法浮点参数；确认无旧事件预热；初次 Again 不产生旧成功 |
| 可审核的初始预期 | 按该版本源码公式、空步骤、0.9 推导：首次 Again/Hard/Good/Easy 间隔分别为 1/1/2/8 天，均为 Review；这是**未运行的公式预期**，获批后须由参考调用核对 |
| 首次/提前/到期/逾期 | 固定策略结果继续对照旧基线；FSRS 提前评分可改变状态/到期日，不能套用旧“提前练习不推进”断言。按实际有效评分日重新计算，不能从旧 due 累加；覆盖长逾期与上限 |
| 日期与时区 | 23:59→00:01、UTC/新加坡跨日、年末、2028 闰日、同日冲突；真实 UTC 不改，算法锚点差整日；混合时区、无时区、未来/逆序与超范围日期给出明确错误，不溢出后写半份状态 |
| 默认步骤隔离 | 断言显式空元组与 fuzz=false；不能把上游默认分钟步骤测试的结果当本配置参考。非整日返回值作为错误暴露 |
| 确定性 | 固定快照/配置/截止点重复、不同进程与输入排列后结果相同；显式 ID/due，计算不读当前时钟或随机源；浮点按第 4 节约定 |
| 增量=全量 | 每个有效前缀逐步应用与全量重放一致；追加、更早的迟到评分、改分/撤销分开覆盖，不能跨越前缀改变继续增量 |
| 撤销与冷启动移动 | 撤销末条、中间条、首条、全部评分；冷启动点随有效评分重选；独立旧成功/忘记/掌握不被删除；重建不能恢复已撤销评分 |
| ID/孤立历史 | 改名、退役、题库回滚和再次发布不改事实 ID；孤立题目离线可计算但不能伪装成当前可打开题 |
| 配置升级 | 两个配置和报告并存，参数/包/日期策略变化不改旧状态；拒绝同 ID 不同配置哈希。相同包用不同保持率也重放，不复用另一个配置的卡状态 |
| 失败与恢复 | 非法输入、依赖/版本错误、计算异常、文件写入失败、进程中断；已发布报告保留，失败 run 可重试，不改业务表。派生文件删除后从固定输入重建 |
| 备份不受影响 | 1B 前后业务库全表逻辑哈希一致；含离线实验配置时业务导出仍只含 legacy 配置，v1/v2 与 ZIP 往返仍通过；复跑双库相同旧历史汇合、降级重升和真实冲突原子拒绝 |

上游 [test_basic.py](https://github.com/open-spaced-repetition/py-fsrs/blob/v6.3.3/tests/test_basic.py) 是参考材料，其部分用例使用默认分钟步长或当前时钟，必须按本候选条件建立自己的参考夹具，不能直接转抄其间隔序列作为日级黄金值。阶段库状态和业务“掌握/薄弱”不应混成一个断言。

报告必须分清：

1. **功能正确性**：参考数值、事件兼容、重建和确定性等测试结果。
2. **观察数据的计划负担**：在同一固定观察集/截止点下计算 due_day、每日到期分布、逾期分布和未转换覆盖数。旧历史没有真实评分时明确无 FSRS 转换；原实际练习次数是事实，不会因换算法变小。
3. **模拟结果**：若另做“总在到期日复习”等模拟，评分序列或回忆生成规则、时间跨度、终止条件/随机种子独立标明；合成评分和模拟次数不写成真实历史或收益。
4. **真实记忆效果**：需要后续真实评分和随访/对照证据，目前没有，不能声称提高保持率、降低复习次数的百分比。

混合评分对照若需要固定策略投影，只能在离线报告内按已确认 C3 生成临时兼容标记，不写回业务表。首次 Again 对固定策略无法表达的条目单列，不能强行让两种策略完全等价。

## 8. 预计模块、迁移与回滚

| 预计文件/模块 | 将来获批后的职责 |
| --- | --- |
| `review/scheduler.py`（新） | 自有 DTO、状态/评分校验和适配端口，固定与 FSRS 分开实现 |
| `review/fsrs_adapter.py`（新） | 唯一库依赖，显式参数/时间/ID、状态转换和错误分类 |
| `review/scheduler_profiles.py` 或独立 `review/configs/` | 保留 legacy 配置；离线配置清单及哈希，不向业务表注册 FSRS |
| `review/replay.py` | 增加纯离线选择/重放边界，不改变现有固定业务重建入口；必要时离线逻辑独立成模块以减少误用 |
| `scripts/replay_learning.py`（新） | 必须显式提供输入、配置和截止点，默认读取 JSON 文件；产出独立 manifest、状态与报告，无生产库写入选项 |
| `tests/test_fsrs_scheduler.py`、`test_learning_replay.py` 与公开评分 fixture（新） | 上述参考、边界、回放、撤销、版本/失败和只读隔离验证 |
| `backend/requirements.txt`、`requirements.lock.txt` | 精确追加 fsrs==6.3.3；保留已有 typing_extensions==4.16.0 及其他锁版本；记录发行物摘要 |
| 文档/证据 | 同步离线 CLI 使用、输入格式、配置、报告样本和实际测试数据，不把本提案写成实现完成 |

推荐没有业务 schema 迁移，不修改 0001–0008。若审核改为业务库持久化，PLANS 的 `0009_scheduler_states.py` 仅为候选：先审配置归属及 v2 协议，再用冻结 DDL 新增按配置和事件快照隔离的派生状态，不能原位改 `review_schedules` 或历史事件；迁移前唯一备份、旧表哈希、空库/历史库、失败重试和回退演练仍必须具备。此备选不能混入默认 1B 范围。

推荐回滚是关闭离线 FSRS CLI/不再调用适配器，在线固定服务一直可用；保留输入、配置和已发布报告，失败/过期的派生状态可重建。移除库调用不删除事件或 legacy 配置，不对正式库降级。依赖回退使用上一完整锁定环境，不能在未知依赖关系下随意卸载已有 typing_extensions。若未来允许新迁移，先在临时库证明其受控降级，不以删除新事实为回滚办法。

## 9. 获批后的依赖锁定与命令（本次一条也未执行）

执行前须同时具备 C4 精确配置冻结记录和明确的 1B 实施授权；只在 `D:\桌面\interview-trainer\app` 的已有虚拟环境操作。保持现有整份锁文件，追加精确 fsrs pin，不用 `pip freeze` 覆盖用户原锁、不使用 `--upgrade`。检查项目解释器仍为 3.14.8，当前 typing_extensions/tzdata 与候选一致；不一致先报告，不自动改环境。

下面的临时小锁包含 fsrs 及其全部必选依赖，使用 PyPI 声明的 wheel 摘要。全项目仍由原主锁管理；该小锁用于本次新增安装的哈希门禁，不能被当成全项目依赖列表。具体参数依据 [pip 安装文档](https://pip.pypa.io/en/stable/cli/pip_install/)。

```powershell
# 将来获批后在 app/ 执行；本轮不执行、不创建这些文件
.\.venv\Scripts\python.exe -V
.\.venv\Scripts\python.exe -c "from importlib.metadata import version; print(version('typing_extensions')); print(version('tzdata'))"
New-Item -ItemType Directory -Path artifacts/1b-install -Force | Out-Null
@'
fsrs==6.3.3 --hash=sha256:0e06323c564fdb429bf65f8d0d3d5ace05b19e005ac080f015dc8631ad3901e2
typing-extensions==4.16.0 --hash=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
'@ | Set-Content -LiteralPath artifacts/1b-install/fsrs-install.lock.txt -Encoding ascii
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r artifacts/1b-install/fsrs-install.lock.txt --report artifacts/1b-install/install-report.json
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "from importlib.metadata import version; from fsrs import Scheduler, Card, Rating; print(version('fsrs'))"
```

保留安装报告、完整主锁 diff 和实际发行物摘要；安装/导入成功只是门禁之一，还须运行明确时钟的参考计算。在现有环境已经有依赖时，pip 可能不重新获取其 wheel；要声称整套发行物已复核，需要在明确隔离的验证环境完成相应下载/安装核验并保留报告，不能从“要求哈希”字样推断已验证所有已安装文件。

下面是**未来文件实现后**的验证命令模板；本次未创建测试/CLI 或执行这些命令。所有迁移测试内部必须显式设置临时 DATABASE_URL，禁止在默认环境直接运行 Alembic 或启动脚本。

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests/test_fsrs_scheduler.py tests/test_learning_replay.py -q -rs --tb=short -p no:cacheprovider --basetemp artifacts/1b-verify/pytest --junitxml artifacts/1b-verify/results.xml
.\.venv\Scripts\python.exe -B -m pytest tests/test_learning_events.py tests/test_learning_event_migrations.py tests/test_learning_event_identity.py tests/test_review.py tests/test_learning_backup.py tests/test_public_bootstrap.py -q -rs --tb=short -p no:cacheprovider
.\.venv\Scripts\python.exe -B scripts/verify_learning_events.py --output artifacts/1b-verify/legacy-evidence.json
.\.venv\Scripts\python.exe -B -m pytest -q -rs --tb=short -p no:cacheprovider
# 下方 CLI/参数为拟定接口；实现获批后需与实际 --help 核对
.\.venv\Scripts\python.exe -B scripts/replay_learning.py --legacy-backup artifacts/1b-verify/public-v2.json --rating-dataset tests/fixtures/fsrs_daily_v1.json --config artifacts/1b-verify/approved-profile.json --as-of 2026-12-31T15:59:59Z --output artifacts/1b-verify/replay
```

## 10. 测量计划与证据归档

本节落实 [PLANS.md 第 3.4 节](../../PLANS.md)，只规定将来获准后的测量方法，不增加本次执行授权。先冻结基线和输入，再在同一口径下运行候选；本轮不为文档补跑测试、性能测量或模拟。

### 10.1 当前证据及其边界

| 材料 | 本次保留内容 | 证据等级与限制 |
| --- | --- | --- |
| 官方资料 | 查询日期 **2026-11-29，Asia/Singapore**；第 2 节的官方仓库、精确标签、发布记录、PyPI/依赖元数据及 CI 配置链接；候选 `fsrs==6.3.3`、源码提交和 PyPI 声明的发行物摘要 | 官方声明：许可证、Python 范围、依赖和发布信息；CI 文件包含 3.14 不等于本次查看了成功运行，更不是 Windows 3.14.8 集成验证 |
| 精确源码 | 第 3–6 节逐项关联 v6.3.3 源码和当前项目校验入口 | 源码判断：空步骤、整日间隔、UTC 要求和 v2 协议限制；未执行 FSRS，不能写成运行通过 |
| 参数与配置 | 第 3.1 节完整 21 维向量、第 3.2 节完整候选 JSON、配置 ID 和 SHA256 `2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0` | 本机实际执行的仅为文档 JSON 的标准库规范化/哈希计算；另经只读文档复核得到相同哈希。此结果只证明正文与标识一致，不证明算法、依赖或适配兼容 |
| 1B 测试/实验 | **未运行** FSRS 导入、参考计算、Pytest、离线回放和性能实验；passed / failed / skipped **均为“未运行”** | 没有本轮 1B 测试原始结果、运行日志或实验输入可供归档，不能填 0 或借用 1A 的数量作为本轮结果 |
| 已有 1A 工程证据 | [1A 验收记录](1a-acceptance.md)、[原实施证据](1a-evidence.json)、[ACC-1A-001 修复证据](1a-acc-001-evidence.json)；已有本地 `app/artifacts/acc-1a-001/` 保持原位 | 属于 1A 正确性、迁移和备份证据；只引用公开脱敏摘要，不复制其中私有输入，不充当 1B 的性能或记忆效果基线 |

本轮未创建实验 run_id 或声称已有 `app/artifacts/1b/` 实验归档，没有需要在归档后清理的本轮测试临时产物。既有工具查询未保存为原始响应文件，不补造“原始日志”；当前可核对的研究记录是本提案中的日期、精确来源和参数。后续查询若另存官方响应，应记录获取时刻、URL、响应文件 SHA256 和证据等级；重新查询属于新记录，不覆盖本次说明。

### 10.2 比较前冻结什么

将来获准实施后，先将以下清单和固定策略结果写入独立 baseline run，完成哈希封存，再计算 FSRS。候选运行只能引用该 baseline run；修改事件、标注、顺序、时区、截止点或统计规则就生成新数据集版本和新配对，不能接续旧分母计算提升率。

1. **代码与固定配置**：保存 Git commit、工作区 dirty 状态、相关文件逐一 SHA256（仅 commit 不足以代表当前修改），固定 `legacy-fixed-v1` 的原配置/哈希、运行环境与参考断言。保留既有固定计划的行级结果，不改固定规则以配合候选。
2. **公开样本分层**：拟建 `fsrs-public-paired-v1`，L 组计划 100 个全局 UID、200 条旧日精度事实，检验未转换题目逐字段兼容；R 组计划另外 100 个 UID、800 条明确标记的合成四级反馈（原始各等级 200 条），另含 40 条合法撤销，目标互不重复，撤销后有效评分 760 条。同题评分分属不同本地日；旧历史不生成评分。上述均为**待构造的样本目标，当前实际样本量“未测量”**，正式冻结时以校验后的 manifest 为准，记录总数、有效数、撤销数、各评分数和题目数。第 7 节非法输入/失败用例另列，不混入有效样本分母。
3. **配对含义**：L 组两边均沿用固定计划，应完全相同；其一致不能冒充 FSRS 收益。R 组同一份评分输入供 FSRS 与离线 `fixed-rating-shadow-v1` 对照。该映射只落实已确认 C3：先按截止点与有效撤销选择事实，再按本地日形成虚拟每日投影；Hard/Good/Easy 投影为 checked，Again 仅在此前已有有效成功时投影为 forgotten，否则不造旧成功或忘记标记。与独立旧成功/忘记取并集，撤销评分不删除独立旧事实，不更改手动掌握标记，再调用原固定规则。实施时须以公开夹具审查并冻结映射版本/哈希，**只生成虚拟计算输入，不写业务事件/统计，不从旧记录反推评分**；首次 Again 或撤销全部此前成功造成的固定侧无计划条目单列。若未能按 C3 无歧义构造配对，只报告参考正确性和两组各自结果，标明“缺少可比较基线”，不计算效果差值；任何偏离 C3 的映射须另获批准。
4. **快照与截止**：示例固定 `as_of_utc=2026-12-31T15:59:59Z`（新加坡 12 月 31 日末秒），观察窗口 H 为 2027-01-01 至 01-30，共 30 个本地日。样本需按此日期专门构造并冻结；真实评分和撤销按精确截止过滤，旧事实按原本地日过滤。保存原始文件哈希、规范化有效事件哈希、明确输入顺序、题库版本或公开 UID 清单。未来新增真实数据必须另建明确授权的数据集，不能混作当前合成样本。
5. **执行条件**：同一机器、Python/依赖锁、配置、时区数据、单进程并发 1、输入顺序及缓存条件；fuzz 关闭，样本生成器若使用随机数固定种子 42，保存生成器版本和实际种子。无随机操作也记录“无”，不能只写“默认”。配置变化用新配置 ID/哈希，不覆盖原结果。

### 10.3 三组主要指标与复现口径

令 `Q_fixed`、`Q_fsrs` 分别为同一冻结输入、同一截止点下两侧具有可计算计划的有效 UID 集合，配对比较仅使用共同集合 `Q=Q_fixed∩Q_fsrs`；`due(q,T)` 为在 T 完成回放后的下次到期日。分别报告 L、R 和总体，并保存共同 UID 清单及哈希、仅固定侧有计划、仅 FSRS 侧有计划、两侧均无计划及拒绝条目；未转换数量另列。不得在两侧各用自己的分母计算差值，交集外题目不从覆盖报告消失。共同集合为空时只报告各自结果，配对差值为“不适用”；无到期日不填 0 天或假定已到期。

| 指标组 | 定义、单位及分母 | 比较/验收口径 |
| --- | --- | --- |
| 回放正确性 | 日期、阶段、事件选择、固定兼容字段等的预定断言通过数/实际适用断言数；单位：项、比例。另报增量与全量一致的题目数/适用 UID 数，候选与参考状态的浮点误差 | 固定输出须符合旧公开参考；FSRS 须符合固定时钟的精确库参考及独立公式/日期断言。日期/选择完全相等，浮点遵守第 4 节容差；应拒绝输入必须确实失败。skipped 不进入通过数，单列原因。两算法的到期日不同本身不是错误，不要求跨算法状态相等 |
| 计划负担与逾期 | **每日到期量** `N(d)=count{q∈Q: due(q,T)=d}`，单位题/日，保存 H 内全部 30 日（确实无到期才记 0）；每题只计其冻结快照的下一次到期。**峰值负担** `max N(d)`，单位题/日，分母/范围为同一 Q 和 30 日。**逾期分布**在 T 的本地日计算 `delay=max(0,T_day-due)`；仅 `due<T_day` 计逾期，分为 1–7、8–30、≥31 日，保存各桶题数、占可计算计划 Q 的比例及实际延迟值；到期当日另计，未到期另计 | 比较同一冻结输入的下一次计划分布，列绝对差与适用范围；H 外到期也单列，不能把移出窗口称为负担消失。每天未做题的累计待办若另算，使用 `count{due≤d}` 并单独命名，不能与 N(d) 混淆。这里没有补入未来作答，不能称为未来总复习次数或真实完成量 |
| 回放耗时 | 同一有效事件数量 E、UID 数 U 的单次全量回放墙钟毫秒；使用单调高精度时钟，记录开始/结束及 ms。固定输入已解析并校验、模块已导入后，从事件选择/撤销重放开始，到得到全部自有状态结束；包含相同结果哈希计算，排除进程启动、测试收集、安装、迁移和报告写盘。CLI 端到端耗时另报 | 每算法预热 2 次、测量 10 次，预热值、全部 10 次值、执行顺序及失败都保留；配对顺序按固定/FSRS、FSRS/固定交替。每次清空派生状态，输入可复用同一只读内存快照；记录文件缓存/预热条件。报原始值、中位数和范围，样本很小不宣称稳定 P95；失败样本保留耗时但不并入成功耗时统计，并列成功次数/计划次数 |

计时不在合成事实中新增业务耗时字段。未安装运行前，以上指标值全部是“未测量”。有效历史事件总数是事实，在前后比较中不因算法变少；如另行模拟“每到期即作答”，应使用独立 `simulation-*` run，冻结反馈生成假设、种子、窗口与配置，将模拟次数单列，不能与上述快照直方图或真实作答合并。本提案不授权该模拟。

下列是**未来拟定的复现接口**，文件、参数和样本均尚未实现；审核后先与实际 `--help` 核对。运行目录必须新建且已存在即失败。第 9 节的安装与验证路径也应替换为该次独立 run 下的 `install/`、`tests/`，不能直接复用示例 `1b-install/1b-verify` 路径覆盖旧结果。

```powershell
# 未来获准后，在 app/；本轮不执行
$runId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ') + '-' + [guid]::NewGuid().ToString('N').Substring(0,8)
$runRoot = Join-Path 'D:\桌面\interview-trainer\app\artifacts\1b' $runId
New-Item -ItemType Directory -Path $runRoot -ErrorAction Stop | Out-Null
# freeze 命令先保存固定参考、输入清单、配置和截止点；成功封存后才能 compare
.\.venv\Scripts\python.exe -B scripts/replay_learning.py freeze --legacy-backup tests/fixtures/public-1a-v2.json --rating-dataset tests/fixtures/fsrs-public-paired-v1.json --fixed-profile legacy-fixed-v1 --shadow-mapping fixed-rating-shadow-v1 --as-of 2026-12-31T15:59:59Z --window-start 2027-01-01 --window-days 30 --output "$runRoot\baseline"
# 下列 baseline 为刚封存的同一组文件；候选目录也不得覆盖
.\.venv\Scripts\python.exe -B scripts/replay_learning.py compare --baseline "$runRoot\baseline\manifest.json" --config "$runRoot\inputs\approved-profile.json" --warmup 2 --repeats 10 --order alternating --output "$runRoot\candidate"
.\.venv\Scripts\python.exe -B -m pytest tests/test_fsrs_scheduler.py tests/test_learning_replay.py -q -rs --tb=short -p no:cacheprovider --basetemp "$runRoot\tests\tmp" --junitxml "$runRoot\tests\results.xml" *> "$runRoot\tests\pytest.log"
```

实施时须先将已审核配置复制到 `inputs/`、创建各输出父目录，逐条记录原命令、工作目录、退出码和原始 stdout/stderr；任一 freeze/参考/输入校验失败立即停止候选比较。上述重定向示例的测试退出码同样要保存，不能仅据存在日志判断通过。拟定 CLI 自身应保存结构化命令与退出状态，不依赖人工抄录结果。

### 10.4 每次运行的归档契约

证据根为 **`D:\桌面\interview-trainer\app\artifacts\1b\<run_id>\`**；这是将来的位置约定，当前没有实验目录可链接。每次执行使用带 UTC 时刻及唯一后缀的新 run_id；baseline、候选及重试都记录各自 ID/父 run ID，封存后不覆写。重试或不同配置建新 run，引用原基线，不能清空失败目录再重跑。

| 文件/目录（拟定） | 必留内容 |
| --- | --- |
| `manifest.json`、`inputs/manifest.json` | run/parent/baseline ID、状态、起止 UTC、代码 commit 与 dirty 文件哈希、数据集版本和逐文件 SHA256、事件/UID/评分来源数量、输入顺序、过滤/排除数量、截止点、窗口、配置全文/ID/哈希、算法/适配器/状态版本、对照映射版本 |
| `environment.json`、`commands.jsonl` | OS/架构/CPU、Python 版本和解释器路径、完整依赖锁哈希及实际版本、时区数据、并发/缓存/随机设置；每条命令、工作目录、退出码、墙钟起止/耗时和失败原因。不得收集整个环境变量或凭据 |
| `inputs/`、`baseline/`、`candidate/` | 公开合成输入、已审核配置、固定参考逐题状态与断言、候选逐题状态、快照哈希；可公开的来源清单/查询日期及官方响应摘要如已保存也保留。私有原文不复制到公开输入包 |
| `tests/`、`logs/` | 原始 stdout/stderr、JUnit XML、每测试用例状态/跳过原因；分别汇总 passed、failed、skipped，另列 collection/error/未运行；部分失败、超时与中断仍封存，不能写成“全部通过” |
| `measurements/`、`report.json` | 每日 CSV、逾期明细/分桶、计时原始 CSV（算法、重复序号、是否预热、ms、状态）、全部失败和脱敏反例、前后对照表；报告声明真实/合成/模拟占比和限制 |
| `checksums.sha256`、`archive-status.json` | 对已完成的输入、原始输出、日志、报告逐一校验，记录封存与缺失项。校验清单不包含自身；状态文件后写，不产生循环哈希；失败归档也列清单 |

先完成归档并逐文件核对内容/摘要和必要输入可读性，再清理已核对的临时副本，记录被清理路径与对应证据文件。不清理旧 run、原始事实或唯一输入；未归档成功就保留临时产物并报告缺口。较小脱敏摘要可在后续实施记录引用具体 run 路径和哈希；本地 `artifacts` 目录被忽略不等于已提交或公开可获取，交付需说明保留位置。私有数据、凭据和敏感原文不得进入公开文档、普通日志或公开证据包；需要授权的私有样本按批准边界另存，公开报告只含脱敏聚合及不可逆标识。

### 10.5 当前前后对照与简历边界

下表是交付模板的本轮真实状态，**不是运行报告**。“未测量”不等于 0；若将来无法可靠恢复优化前代码/输入，填写“缺少基线，仅有优化后测量”，不操作正式库补造历史基线。新适配器原来不存在的能力项写“不适用”，不能计算所谓增长率。

| 指标 | 单位 | 样本量/分母 | 固定基线 | FSRS 候选 | 差值/相对变化 | 证据位置与适用范围 |
| --- | --- | --- | --- | --- | --- | --- |
| 回放正确性 | 断言项、适用通过比例 | 未测量；第 7 节用例及待冻结 L/R 样本 | 未测量 | 未测量 | 未测量 | 第 7、10.2–10.4 节仅为方案；1A 旧结果不是本轮配对基线 |
| 每日到期量/峰值 | 题/日 | 未测量；计划同一 Q、30 本地日 | 未测量 | 未测量 | 未测量 | 无实际 run；将来仅代表下一次计划分布 |
| 逾期分布 | 题、占 Q 比例、日 | 未测量；同一截止点与 Q | 未测量 | 未测量 | 未测量 | 无实际 run；不是遗忘率 |
| 全量回放耗时 | ms/次 | 未测量；计划每算法 2 次预热、10 次计时，记录 E/U | 未测量 | 未测量 | 未测量 | 无实际 run；启动/安装时间不得作为回放性能 |
| 真实记忆效果 | 后续真实反馈指标，尚待定义 | 未测量；当前无真实四级随访样本 | 未测量 | 未测量 | 未测量 | 本轮和上述合成离线比较均不能提供该证据 |

有可比值且基线分母非零时才计算相对变化，绝对差写“候选−基线”；比例的绝对差用百分点，不能混写为相对百分比。失败、无收益和负向结果同样提交。passed 数量或新增测试数只说明工程验证范围，不作业务质量提升比例。

当前证据支持的事实表述为：**“完成 FSRS 精确版本与日级配置提案，识别既有备份协议的接入边界，并制定固定策略对照、确定性回放与证据归档方案。”** 依据即本提案及其官方引用；这是一项方案工作。将来完成后只能按实际 run 改写为“在公开合成样本 U 题/E 事件上完成回放与备份兼容验证”等可回溯事实，数值均须引用实际证据。

目前不可声称：已接入/上线 FSRS、已验证本机兼容、已降低复习负担或延迟、已提高保持率/降低遗忘率、已获得个人最优参数；不能把计划负担、模拟作答次数、测试数量增长写成真实记忆收益。C4 继续未冻结，任何安装、实验和实现仍须单独获得实施授权。

## 11. 风险、仍待决定事项与停止位置

| 待审核项 | 建议与未完成证据 |
| --- | --- |
| C4 精确实现/运行版本 | 推荐 fsrs 6.3.3、完整向量、现有 Python/依赖基准；本机安装与参考计算未执行，兼容仍待实证 |
| C4 保持率 | 推荐候选 0.9，暂无个人最优依据；不得将其标成已批准 |
| C4 日级学习/重学 | 推荐空步骤、最小 1 日；需接受 Again 直接处于 Review 的库状态含义，不能与业务薄弱标记混淆 |
| 日期解释 | 推荐日零点锚点、整数日精确规则、新加坡包内时区数据；这是应用语义选择，需明确批准。未来非新加坡时区另建配置 |
| 1B 实施范围 | 推荐离线文件、零业务迁移、零业务配置写入；若改成入库，先补迁移及备份协议审核，不直接执行 |
| 新数据与效果边界 | 当前只有旧布尔历史，无真实四级基线；先证明合成/参考功能正确性，真实记忆效果留待后续观察 |
| 既有维护项 | ORM 与冻结 DDL 的声明差异、0007 图片 ORM 风险继续按 D-004 保留；本提案不顺带重写 |

本次提案提交时的实际工作仅为只读资料/代码查询、候选 JSON 的标准库哈希计算和本文件编写。没有安装或导入运行 FSRS，没有运行 Pytest、应用启动或迁移脚本，没有操作正式数据库，没有修改应用代码、迁移、依赖文件、PLANS 或验收结论。C4 仍待审核冻结，1B 实现和 1C 入口均未开始。提案交统筹审核后停止。

统筹审核追加（2026-11-29，Asia/Singapore）：统一第 9/10 节示例截止时刻为 `2026-12-31T15:59:59Z`，明确影子映射严格沿用 C3，以及配对比较的共同 UID 集合和排除项口径；未修改第 3.2 节配置正文、候选 ID 或哈希。审核结论和当前阶段状态见 [1B 统筹审核记录](1b-fsrs-review.md) 与 PLANS 的 D-006，提案提交时的未运行声明保留。
