# 原文图片：使用、数据和迁移

## 在页面使用

已有题库和简历专属题不需要重新分析。展开答案或来源原文即可看到原文对应位置的图片。点击图片或聚焦后按 Enter 放大，点击关闭、背景或 Esc 关闭；Tab 保持在预览关闭按钮上。长答案使用浏览器懒加载，图片按正文宽度等比缩放。

“数据管理 → 原文图片管理 → 补录已有图片”可重复执行。统计按**来源与引用**计数，同一物理图片可以属于多个文档、题目和简历，因此引用数大于图片文件数。可下载每一项缺失/失败原因。原始 Markdown、答案、来源快照和原图不被改写或删除。原图缺失、远程引用、格式不支持时显示紧凑文字提示；恢复图片后再次补录即可。

“数据管理 → AI 识别与审核 → 导入 Markdown 与图片 ZIP”用于公共题库；“简历相关 → 上传简历题 → 导入 Markdown 与图片 ZIP”用于专属题目笔记。单独 Markdown 上传入口保留，但没有随文图片时会提示。ZIP 上传本身不要求配置模型；识别仍使用现有后端模型配置和审核发布规则。

ZIP 应保留目录，例如：

```text
资料.zip
  章节 空格/问题.md
  图片/示意图.png
  第二份文档.md
```

问题.md 内写 `![示意](../图片/示意图.png)`。多 Markdown 包必须在下拉框明确选择一份；其余文档可再逐份选择。ZIP 和已识别草稿写入数据库，刷新、重启后可继续；取消审核保留有归属的来源和图片，不自动删除共享资源。原始 ZIP 本身也在完整备份中。

支持 CommonMark 图片、引用式图片（包括定义在题目片段之外）、HTML `img`。本地路径按**所属原始 Markdown 的目录**解析，支持中文、空格、百分号 URL 编码和包内 `../` 相对路径。禁止越过笔记根目录或 ZIP 根目录，不通过同名搜索猜测图片。相同名字的不同目录保持独立；相同字节可共享资源，但每个来源有独立引用关联。

仅接受经完整内容验证的 PNG、JPEG、GIF、WebP。SVG、其他格式、损坏文件会保留引用并报告。远程 http/https、data URL 等均不自动下载或加载；请先由自己获取图片并放进 ZIP。ZIP 限制 50 MiB、500 项、单图片 20 MiB、Markdown 2,000,000 字节、解压总量 100 MiB；拒绝绝对路径、盘符、目录穿越、反斜线包路径、符号链接、加密和非支持文件。单图片最多 4000 万像素。

## 数据布局与接口

`0007` Alembic 迁移先使用 SQLite backup API 生成并校验迁移前数据库副本，再新增四张表。已有表不变。

| 表 | 内容 |
| --- | --- |
| image_resources | `img-<SHA256>` 稳定 ID、相对存储键、检测 MIME、原始字节大小、宽高、内容哈希、owner_key；未落盘字节保留在事务 outbox 中可恢复 |
| image_contexts | 来源类型、来源 ID、文档/题目/简历归属、原路径、引用式定义、内容哈希 |
| image_references | 某一来源的原始图片引用、资源 ID 或缺失/未支持状态及原因 |
| image_packages | 原始 ZIP、文档清单、每份文档的导入任务关联，可恢复未确认导入 |

默认图片目录为数据库所在目录的 `images/`，例如 `app/data/images/`，独立于 `frontend/dist/`。`IMAGE_ROOT` 可以指定其他数据卷；相对值仍以数据库目录为基准。存储键是 `哈希前两位/完整哈希.格式`，不保存依赖某台电脑的图片绝对地址。

浏览器通过 `GET /api/images/resolve?scope=来源类型:ID` 获取后端确认的图片映射，通过 `GET /api/images/img-<SHA256>` 读取字节。接口不接受磁盘读取路径，不公开笔记目录。图片响应带实际 MIME、nosniff、私有缓存和 ETag。MarkdownContent 保留 DOMPurify，HTML 图片先转成无请求能力的节点，再按确认映射创建图片；只允许格式严格匹配的应用资源 URL。CSP 保留并将 img-src 限为同源。

`storage.py` 是磁盘文件适配器，只有它拼接存储路径和原子写文件；`service.py` 管理资源与关联，`provenance.py` 验证归属和快照正文；`markdown.py` 解析语法，`packages.py` 验证包，`api.py` 提供统一入口。历史版本选择其发布时已存在的导入，不能用未来导入的同正文图片替换旧快照。编辑预览可以使用同文档已导入的图片；不接受任意磁盘路径作为客户端查询参数。

补录先提交资源和关联及待写字节，再原子落盘。磁盘失败时字节仍可由图片接口读取，后续补录重试。已托管文件丢失/损坏时，补录会检查哈希并从仍存在的原图恢复；没有原图则报告缺失。原图和共享资源均不自动清理。若以后实现清理，必须先核对活跃题目、历史来源、独立简历快照、未确认/取消草稿和备份保留策略，不能只看当前题库。

## 备份与恢复

优先用“数据管理 → 下载完整备份（数据库与图片 ZIP）”。它使用一致的 SQLite 快照，包含所有题目、简历、目录、修改、进度、打卡、模型在库配置、草稿、原始 ZIP、图片及关联；每项有哈希清单。`.env` 中的密钥不在包里，应另行妥善保存。

学习 JSON 继续兼容旧版本 1。图片合计不超过 20 MiB 时自动附带资源字节和关联；超过时只导出学习记录，`imageBackup` 字段明确注明，应另存完整 ZIP。显式 `/api/backup/export?include_images=true` 最大支持 300 MiB 图片，大数据请用 ZIP。JSON 导入合并学习记录，保留已有编辑；只有来源的 ID、文档/题目归属和内容匹配时才绑定图片，未匹配资源有统计。**JSON 不是跨服务器恢复全部题库的替代品。**

在 `app` 目录运行：

```powershell
# 可选：命令行补录，输出完整失败原因
.\.venv\Scripts\python.exe -m backend.images backfill --report data/images-backfill-report.json

# 完整备份（文件名必须尚不存在）
.\.venv\Scripts\python.exe -m backend.images backup data/backups/my-complete-backup.zip

# 停止准备切换的服务；恢复到一个尚不存在的新目录，绝不覆盖当前 data
.\.venv\Scripts\python.exe -m backend.images restore data/backups/my-complete-backup.zip D:/study-restored
```

恢复会校验 ZIP 清单、数据库完整性、图片表、每个图片的大小与哈希；全部通过才把临时数据目录提交为目标新目录。恢复过程限制 50,002 项和 2 GiB 解压总量，当前实际数据在限制内。`.env` 设为：

```dotenv
DATABASE_URL=sqlite:///D:/study-restored/study.db
IMAGE_ROOT=D:/study-restored/images
LEARNING_TIMEZONE=Asia/Singapore
```

Linux 服务器可对应设 `DATABASE_URL=sqlite:////srv/study-data/study.db` 和 `IMAGE_ROOT=/srv/study-data/images`。迁移后先执行 `python -m alembic upgrade head`，再启动 `uvicorn backend.main:app`；已经恢复的数据库不需要重新导入或分析。`start.ps1` 是当前本地笔记工作流，会运行原有 importer；没有原笔记的服务器应直接启动后端。保留原目录与备份，核对后再切换配置。

`NOTES_ROOT` 只在本地笔记同步和补录仍未导入的图片时使用；已托管图片、ZIP 图片不依赖它。服务器若不做本地笔记同步，不必复制整份原笔记。不要覆盖整个 data 目录来发布程序更新。

## 以后接入多人和对象存储

本次仍是单用户，owner_key 固定 local，没有声称具备用户权限。上线前须在身份依赖和全部题库/简历/导入/备份入口增加登录与用户隔离，并在 `images/api.py` 的 resolve、资源读取、包读取和补录入口验证当前用户拥有对应关联。资源 ID 可保持；不能仅凭猜到哈希授予读取。`image_contexts`/`image_packages` 的 owner_key 已预留，后续迁移要把主业务表也绑定用户，去重约束改为用户范围或通过引用授权共享字节。

对象存储替换 `LocalImageStorage.put/read` 适配器及配置，保持 storage_key、图片 ID 和 API 路径；资源入口负责权限、流式读取或受控短期签名。完整备份仍通过适配器读取字节；恢复先恢复数据库/本地字节，再按相同键上传对象存储。部署还需在 `backend/main.py` 配置允许的域名、同源代理/CORS、TLS 和持久数据卷；当前默认仅允许 localhost。无需本次扩展成多人系统。

依赖依据：[CommonMark 解析与 token](https://markdown-it-py.readthedocs.io/en/latest/using.html)、[Pillow 图片验证与像素限制](https://pillow.readthedocs.io/en/stable/reference/Image.html)。
