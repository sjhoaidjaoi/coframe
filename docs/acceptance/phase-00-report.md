# CoFrame Phase 00 验收报告

> **V1.1 历史后注（2026-11-30）**：本报告保留初次验收时的真实 `BLOCKED` 状态和后来发现的两项表述错误，不抹除历史。V1.1 已核实正式通知与附件1—8；Android 在手机端展示时是强制要求；MySQL 客户端并不等于服务端版本；PATH 未找到也不等于确认未安装。当前整改状态以[Phase 00.1 整改报告](phase-00-revision-01-report.md)为准。

> **正式阶段状态**：项目负责人已于 2026-11-30 发送 Phase 01 正式开发指令，Phase 00/V1.1 设计基线正式验收通过。该结论只确认设计基线，不表示核心算法、真实实验或产品功能已经完成。

## 1. 阶段基本信息

| 项 | 内容 |
| --- | --- |
| 项目 | 同幕 CoFrame |
| 当前阶段 | Phase 00：需求冻结与工程设计 |
| 本阶段目标 | 建立赛事、竞品、研究、需求、架构、数据库、数据契约、四项算法、评测、安全和风险的正式研发基线 |
| 实际完成范围 | 文档、设计级图/SQL/JSON、协作文档、忽略规则、文档自检脚本 |
| 未进入范围 | 正式 Android/FastAPI/算法代码、业务表、迁移、CI、LICENSE、远程仓库 |

本报告是自动/人工自检记录，不是项目负责人的正式验收结论。

## 2. Task 00.1—00.12 完成情况

| 任务 | 实际完成 | 状态/限制 |
| --- | --- | --- |
| 00.1 赛事研究 | 核实第二十届主题、`AI+影像` 官方题面、赛程、团队、匿名和作品流程 | 部分完成；完整附件和 AI/原创/开源细则 `NOT_VERIFIED` |
| 00.2 竞品/论文/开源研究 | 7 类产品、9 篇学术来源、10 个开源仓库/基础工具；Crossref 与 GitHub 元数据核实 | 完成 Phase 00 设计所需检索；无产品逆向/复现 |
| 00.3 四项算法预研 | CoAlign、EventGraph、StoryOpt、DeltaEdit 独立文档；数学、伪代码、复杂度、失败与实验 | 完成设计；全部 `NOT_IMPLEMENTED` |
| 00.4 总体架构 | Android、FastAPI、Worker、算法、适配器、存储、13 张 Mermaid 图 | 完成设计级基线 |
| 00.5 MySQL 设计 | 逻辑表、字段、主外键、索引、事务、版本、任务、撤回、备份/迁移 | 完成逻辑设计；未建库/迁移 |
| 00.6 数据契约 | 20 个核心契约、时间/置信度/时间线语义、兼容规则 | 完成文档级契约；未生成类型 |
| 00.7 媒体流程 | 输入/降级格式、FFprobe、代理、画幅、渲染、取消、校验、Media3 差异 | 完成设计；FFmpeg 环境未安装 |
| 00.8 技术选型 | 官方/包元数据候选版本、环境检查、许可证初筛、待验证项 | 部分完成；完整组合未构建 |
| 00.9 数据与评测 | 数据覆盖、真实时间参考、划分、指标、基线、消融、敏感性、复现 | 完成方案；无实验数据 |
| 00.10 隐私安全许可 | 授权/撤回、外部模型、威胁、删除、许可/FFmpeg/SBOM、公平评审 | 完成设计；法律结论未定 |
| 00.11 风险管理 | 32 项风险、概率/影响/缓解/降级/验证/验收/状态 | 完成登记；关键风险仍未关闭 |
| 00.12 研发路线 | Phase 00—14 逐阶段前置、范围、禁止、交付、测试、手动验收、通过 | 完成；未进入 Phase 01 |

## 3. 文件变更记录

### 新建文件

| 文件/目录 | 主要职责 |
| --- | --- |
| `README.md` | 项目理念、范围、算法、技术、路线、当前未实现说明 |
| `AGENTS.md` | 后续 Codex 长期工程、架构、算法、安全、阶段纪律 |
| `.gitignore` | secrets、媒体、模型、构建物、日志和评测数据忽略 |
| `docs/00-project-charter.md` | 定位、用户、范围三层冻结与成功标准 |
| `docs/01-competition-research.md` | 赛事原文核实、映射和未核实清单 |
| `docs/02-competitor-research.md` | 竞品、论文、开源、创新性边界 |
| `docs/03-requirements.md` | M01—M10 完整需求、质量/安全/性能与 Won't |
| `docs/04-system-architecture.md` | 组件、依赖、时序、任务状态和部署 |
| `docs/05-database-design.md` | MySQL 表/字段/索引/并发/撤回/备份 |
| `docs/06-data-contracts.md` | 20 个 canonical 契约与时间/置信语义 |
| `docs/07-media-pipeline.md` | FFmpeg、代理、渲染、预览一致性与安全 |
| `docs/08-technology-selection.md` | 环境、候选版本、兼容与许可风险 |
| `docs/09-privacy-and-licensing.md` | 授权、删除、威胁、开源/第三方审查 |
| `docs/10-risk-register.md` | 32 项可执行验证的风险 |
| `docs/11-development-roadmap.md` | Phase 00—14 阶段合同 |
| `docs/12-testing-strategy.md` | 静态/单元/契约/集成/真机/算法/E2E 测试 |
| `docs/13-dataset-and-benchmark.md` | 数据标注、划分、指标、消融、用户验证 |
| `docs/14-requirements-traceability.md` | 115 个需求到设计/测试/验收的追踪 |
| `docs/algorithms/*.md` | 四项独立算法设计 |
| `docs/adr/*.md` | 四项架构决策及重评估条件 |
| `docs/references/*.md` | 来源使用规则与核验书目 |
| `scripts/check_phase00_docs.ps1` | 文件、链接、ID、章节、图表和阶段边界自检 |
| `docs/acceptance/phase-00-report.md` | 本报告 |

修改文件：检查脚本在初次执行后修复了 Windows PowerShell 5.1 的 UTF-8 读取和路径兼容问题，并修正算法章节匹配；这是 Phase 00 工具修正。

删除文件：无。

是否越过阶段边界：否。根目录不存在 `android/`、`backend/`、`algorithms/`、`evaluation/`、`contracts/`、`infra/` 正式工程目录；Phase 00 的算法内容仅位于 `docs/algorithms/`。

## 4. 实际项目目录树

```text
coframe/
├── .gitignore
├── AGENTS.md
├── README.md
├── docs/
│   ├── 00-project-charter.md
│   ├── 01-competition-research.md
│   ├── 02-competitor-research.md
│   ├── 03-requirements.md
│   ├── 04-system-architecture.md
│   ├── 05-database-design.md
│   ├── 06-data-contracts.md
│   ├── 07-media-pipeline.md
│   ├── 08-technology-selection.md
│   ├── 09-privacy-and-licensing.md
│   ├── 10-risk-register.md
│   ├── 11-development-roadmap.md
│   ├── 12-testing-strategy.md
│   ├── 13-dataset-and-benchmark.md
│   ├── 14-requirements-traceability.md
│   ├── acceptance/
│   │   └── phase-00-report.md
│   ├── adr/
│   │   ├── 001-system-architecture.md
│   │   ├── 002-mysql-and-storage.md
│   │   ├── 003-media-rendering.md
│   │   └── 004-model-adapters.md
│   ├── algorithms/
│   │   ├── 01-coalign-design.md
│   │   ├── 02-eventgraph-design.md
│   │   ├── 03-storyopt-design.md
│   │   └── 04-deltaedit-design.md
│   └── references/
│       ├── README.md
│       └── bibliography.md
└── scripts/
    └── check_phase00_docs.ps1
```

该树由实际 `tree /F /A` 输出整理；未列出未创建目录。

## 5. 官方赛事核实结果

### 已核实

- 第二十届主题：“软件定义世界，创新引领未来”。
- 官方题面：“AI + 影像——移动摄影记录生活，随身剪辑辅助创作”。
- 真实场景、可运行原型、输入→AI 处理→用户调整→结果呈现完整流程。
- **历史错误，见上方 V1.1 后注**：旧稿曾写“Android 不是本届强制”；正式通知 p4 明确手机端展示须基于 Android。正确结论是 `AI+影像` 不限定技术路线，但 CoFrame 的手机端形态必须 Android。
- 评审关注需求价值、创意表达、技术实现、体验验证、素材权益。
- 报名与区域赛初赛提交窗口：2026-10-30 至 2027-01-15 18:00。
- 全国赛日程至 2027-05-22/23 决赛颁奖。
- 学生不超过 4 人、教师不超过 2 人、总人数不超过 6 人；每生一队、每队一作品；允许跨专业/跨校。
- 提交内容不得出现学校名称和参赛成员姓名。

### 未核实

- 完整报名须知/附件、各阶段材料清单/格式/大小/视频时长。
- 现场答辩/演示设备与网络条件。
- AI 辅助编程披露、原创性/知识产权、开源仓库/许可证具体条款。
- OPPO 能力是否作为单独附件强制要求。
- 数值评分权重、晋级名额。

以上均明确标为 `NOT_VERIFIED`。负责人需在提交前从官网报名端、附件/QQ 群或组委会书面答复补齐。

## 6. 产品需求冻结结果

- 核心技术原型：媒体导入/特征/对齐/事件图/意图/叙事/真实 MP4，Phase 07 前。
- 竞赛完整产品：Android、多人协作、授权、编辑、分享、实验和部署，Phase 08—14。
- 长期扩展：更多活动、端侧推理、高级叙事、规模化、跨平台。
- 暂不开发：文生视频、三维重建、影视特效、实时直播、社交、支付订阅、人脸身份库。

需求文档含 115 个唯一正式 ID；优先级覆盖 Must/Should/Won't；状态均为未实现或明确排除。

## 7. 技术选型结果

### 已确定

- Android Kotlin/Compose/CameraX/Media3。
- FastAPI/SQLAlchemy/Alembic/Pydantic 模块化单体。
- 独立 Worker；MySQL 持久任务/租约。
- MySQL 8.x 唯一主数据库；媒体通过存储适配器独立保存。
- FFmpeg/FFprobe 负责最终媒体与 MP4。
- 四项纯 Python 算法包及可替换模型适配器。

### 候选版本

- Python 3.12、MySQL 8.4 LTS。
- AGP 9.5.3、Gradle 9.6.0、JDK 17、compile/target SDK 36 候选。
- Compose BOM 2026.11.01、CameraX 1.7.0、Media3 1.11.1。
- FastAPI 0.165.0、SQLAlchemy 2.1.9、Alembic 1.20.1、Pydantic 2.14.4。
- NumPy 2.5.5、SciPy 1.18.1、OpenCV 5.1.0.95、NetworkX 3.7、OR-Tools 9.15.6755。

### 环境差异

本机 Python 3.14.2、Java 21.0.12.1、MySQL 8.0.46；FFmpeg/FFprobe、Gradle、adb、Docker 不在 PATH；`ANDROID_HOME` 未设置。Phase 01 需独立 Python 3.12 venv 和实际 Android 工具链。没有宣称这些组合已构建/运行。

### 待验证

精确 FFmpeg tag/构建、MySQL 8.4 patch 支持、AGP/Compose/CameraX/Media3 最小构建、所有传递依赖锁、模型权重许可。

## 8. 四项算法论证结果

| 算法 | 基线 | 候选自主改进 | 主要风险 | 下阶段验证 |
| --- | --- | --- | --- | --- |
| CoAlign | 文件/元数据、单音频、单视觉、首两两无全局 | 物理锚点与事件语义分离、校准证据、鲁棒分量、拒绝 | 无共同声、重复音乐、视觉差异、错误边传播 | Phase 04 真实多机、median/P95、错误接受/拒绝 |
| EventGraph | 文件窗口、单视觉、无约束融合 | 时间正负约束、簇级验证、证据图、增量版本 | 相似不同事件、传递误合并、虚假顺序 | Phase 05 P/R/F1、错误合并/拆分、顺序 |
| StoryOpt | 时间/质量/贪心/LLM 直接方案/纯优化 | 事件图覆盖、多视角/重复/节奏、硬约束分层和验证 | 超时、不可行、叙事主观差异 | Phase 06 约束满足、意图差异、耗时/用户采纳 |
| DeltaEdit | 全量重生成、简单替换、固定窗口、仅 ID diff | 依赖闭包、多字段锁定、时长传播、局部求解/冲突 | 非目标变化、锁定边界、音字幕联动 | Phase 10 锁定保持、非目标变化、影响范围/undo |

所有算法都有问题定义、数学/伪代码、复杂度、参数/边界、失败、拒绝、对照、消融、敏感性、CPU、集成和未解决问题。没有算法实现或结果。

## 9. 数据库及数据契约

- MySQL 8.x 主库、UUIDv7/BINARY(16)、UTC、`DATETIME(6)`、默认 `utf8mb4`。
- 项目资源带 `project_id` 和组合索引；授权是版本化记录；原始/派生媒体独立存储。
- 任务表含租约 token、心跳、到期、重试、幂等键、进度、错误和结果对象。
- 素材授权撤回传播到原始/代理/缩略图/特征/图/草稿/渲染/成片；无法删除他人已下载副本。
- 事件图和时间线版本不可原地覆盖；并发编辑用乐观版本，任务领取用短事务/`SKIP LOCKED`。
- 20 个核心契约定义字段、类型、时间、置信、ID、状态和示例。
- 时间区分设备/文件/PTS/修正/输出；canonical 时间线用 int64 微秒左闭右开，源媒体保留有理 PTS。
- Android/服务端共享时间线契约；Media3 近似预览与 FFmpeg 最终渲染显式区分。

## 10. 真实检查记录

| 命令/操作 | 结果 | 退出码 | 判定 |
| --- | --- | --- | --- |
| 初始目录/文件检查 | 当前目录为空，未覆盖已有文件 | 0 | PASS |
| 官方题面/高校通知读取 | 题面、赛程、团队、匿名要求可见；完整附件不可见 | 0 | 部分 VERIFIED |
| Crossref 查询 | 9 篇论文题名/作者/年份/DOI 元数据可见 | 0 | PASS（仅书目） |
| GitHub API 查询 | 10 个仓库地址/license/pushed_at 可见 | 0 | PASS（仅元数据） |
| PyPI/Google Maven/AGP 官方文档查询 | 候选版本/兼容信息可见 | 0 | PASS（仅元数据） |
| `git/python/java/mysql/ffmpeg/adb/gradle/docker` 环境检查 | Git/Python/Java/MySQL 存在；FFmpeg/adb/Gradle/Docker 缺失 | 1（缺失命令） | 如实 FAIL/NOT_INSTALLED |
| `tree /F /A` | 30 个计划文档/脚本文件树可见 | 0 | PASS |
| 需求 ID 唯一/追踪 | 115 vs 115，缺失/额外均为 0 | 0 | PASS |
| Mermaid 计数 | 13 | 0 | PASS |
| 首次文档自检 | 脚本发现 UTF-8/路径/章节匹配缺陷；后两项初步报告缺失 | 1 | FAIL → 修复 |
| 复检 1 | 发现 1 份验收报告缺失及 3 个算法章节匹配问题；修复工具/标题 | 1 | FAIL → 修复 |
| 最终 `check_phase00_docs.ps1` | 文件、链接、需求、算法章节、图表、阶段边界全量检查 | 0 | PASS |
| 阶段边界目录 | `android/backend/algorithms/evaluation/contracts/infra` 均不存在 | 0 | PASS |

最终检查实际输出：

```json
{
  "checked_at_utc": "2026-11-30T09:09:40.2599220Z",
  "repo_root": "C:\\Users\\wangiii\\Desktop\\coframe",
  "required_files": 29,
  "markdown_files": 28,
  "requirement_ids": 115,
  "trace_ids": 115,
  "mermaid_diagrams": 13,
  "warnings": [],
  "failures": [],
  "status": "PASS"
}
EXIT_CODE=0
```

未运行：正式业务单元/API/Android/FFmpeg/算法实验/MySQL 连接/构建/真实用户测试，因为 Phase 00 禁止提前实现且前置环境未配置。它们是 `NOT_RUN`，不是 `PASS`。

## 11. 风险与未解决事项

### 已解决

- 当前目录覆盖风险：初始为空，已确认。
- 设计文件与相对链接完整性：脚本检查通过。
- 需求无追踪：115 个 ID 全部有矩阵项。
- 算法“仅概念介绍”风险：四项均有独立数学/伪代码/失败/实验设计。

### 可接受风险

- Phase 00 没有算法性能数据：本阶段不要求实现。
- 部分候选版本未构建：Phase 01 前置验证。
- 设计文档较长、模块多：通过需求追踪与阶段门禁控制。

### 待后续验证

- CoAlign 实际精度/拒绝/CPU；
- EventGraph 错误合并/拆分；
- StoryOpt 求解/叙事/用户采纳；
- DeltaEdit 锁定保持/影响范围；
- Android/服务端预览一致；
- 真实媒体格式；
- 任务恢复/备份/规模；
- 模型与依赖许可；
- 用户和实验数据。

### 当前阶段阻塞

- 赛事完整作品提交、AI 编程、原创/知识产权、开源/许可证、OPPO 附件与现场要求尚未核实。该阻塞影响参赛资格/发布动作，*不影响文档本身存在*，但使本报告建议状态为 `BLOCKED`，不得宣称正式通过。

## 12. 验收检查表

| 检查项 | 状态 | 说明 |
| --- | --- | --- |
| 必需文件全部存在且非空 | PASS | 最终自检 29/29 |
| 相对链接有效 | PASS | 自检未报告断链 |
| 需求编号唯一且追踪 | PASS | 115/115 |
| 四项算法章节完整 | PASS | 文档检查通过 |
| 架构/ER/流程/部署图 | PASS | 13 张 Mermaid |
| MySQL 主库/媒体分离 | PASS（设计） | 无真实迁移 |
| Android 原生设计 | PASS（设计） | 无工程/构建 |
| 算法数学/伪代码/实验 | PASS（设计） | 无实现/结果 |
| 官方题面/赛程/匿名/人数 | PASS | 有官方/正式高校来源 |
| AI 编程/原创/开源/OPPO 附件 | NOT_VERIFIED | 当前来源未覆盖 |
| 完整提交格式/答辩要求 | NOT_VERIFIED | 待负责人获取 |
| 依赖兼容/构建 | NOT_RUN | Phase 01 |
| 真实 MySQL/媒体/算法测试 | NOT_RUN | Phase 01+ |
| 进入 Phase 01 | NOT_RUN | 禁止未验收进入 |
| 虚构测试/论文/产品效果 | PASS（未发现） | 文档明确设计/目标 |

## 13. 建议验收状态

**BLOCKED**

理由：Phase 00 文件与设计自检已经通过，但赛事完整附件/关键合规要求仍未核实，命中“关键赛事合规要求无法确认”的一票否决项。当前不得启动 Phase 01，不得公开仓库或进行正式提交。

自评分数候选为 88/100：赛事研究受附件阻塞，算法没有实验（本阶段预期），依赖组合尚未构建；该分数不是官方评分，也不代替负责人验收。

解除建议：项目负责人补齐并归档官方资料后复核；若确认无额外强制要求，可由负责人将状态改为正式验收，再另行授权 Phase 01。
