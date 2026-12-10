# 需求追踪矩阵 V1.1

## 1. 来源与状态

| 代码 | 来源 |
| --- | --- |
| S1 | [第二十届 `AI+影像` 官方题面](01-competition-research.md) |
| S2 | [项目章程与产品范围](00-project-charter.md) |
| S3 | Phase 00 强制执行的技术架构约束 |
| S4 | 隐私、授权、安全与开源要求 |
| S5 | 风险登记与真实场景可行性 |
| S6 | 工程、测试、部署与可复现要求 |

Phase 01 工程基础、Phase 02.0 媒体工具链及 Phase 02.1 导入/探测均正式通过。Phase 02.2 派生媒体与 Phase 02.3 精确裁剪、顺序拼接和基础 MP4 渲染均为负责人正式 `PASS`。除 `REQ-SCOPE-001`—`006` 为 `WON'T` 外，产品业务需求不得按局部链路误标为完成。见 [Phase 02.2 验收报告](acceptance/phase-02-2-report.md)和 [Phase 02.3 验收报告](acceptance/phase-02-3-report.md)。

## 1.1 赛事合规

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-COMP-001 | Must / 00—14 | S1 | [赛事研究](01-competition-research.md)、[官方资料](references/official/README.md) | TEST-COMP-001 | Android 真机可运行，OPPO 不启用也完整；PLANNED |
| REQ-COMP-002 | Must / 00—14 | S1,S4 | [赛事研究](01-competition-research.md)、[工程选型](08-technology-selection.md) | TEST-COMP-002 | AI记录/人工核验/开源边界/原创声明可审计；PLANNED |
| REQ-COMP-003 | Must / 14 | S1,S6 | [赛事研究](01-competition-research.md) | TEST-COMP-003 | 阶段材料完整、匿名、现场运行；PLANNED |

## 2. 用户与项目

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-AUTH-001, REQ-AUTH-002, REQ-AUTH-003 | Must / 08 | S2,S4 | [系统架构](04-system-architecture.md)、[数据库](05-database-design.md) | TEST-AUTH-001 | 登录/会话/撤销通过；PLANNED |
| REQ-AUTH-004 | Should / 08 | S2,S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-AUTH-002 | 导出/删除有状态与审计；PLANNED |
| REQ-PROJECT-001, REQ-PROJECT-002, REQ-PROJECT-003 | Must / 08 | S2 | [系统架构](04-system-architecture.md)、[数据库](05-database-design.md) | TEST-PROJECT-001 | CRUD/版本/删除影响通过；PLANNED |
| REQ-PROJECT-004, REQ-PROJECT-005, REQ-PROJECT-006 | Must / 08 | S2,S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-PROJECT-002 | 邀请/角色/越权/移除通过；PLANNED |
| REQ-PROJECT-007, REQ-PROJECT-008 | Should / 08,10 | S2 | [数据契约](06-data-contracts.md) | TEST-PROJECT-003 | 项目隔离/草稿同步通过；PLANNED |

## 3. 素材与媒体特征

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-ASSET-001, REQ-ASSET-002, REQ-ASSET-003 | Must / 02,08 | S1,S2,S3 | [媒体流程](07-media-pipeline.md) | TEST-ASSET-001 | 真机采集/批量/恢复通过；PLANNED |
| REQ-ASSET-004, REQ-ASSET-005, REQ-ASSET-006 | Must / 08 | S1,S4 | [数据库](05-database-design.md) | TEST-ASSET-002 | 哈希/重复/授权通过；PLANNED |
| REQ-ASSET-007, REQ-ASSET-008, REQ-ASSET-009 | Must / 08,02 | S1,S3,S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-ASSET-003 | 撤回/独立存储/来源通过；PLANNED |
| REQ-ASSET-010, REQ-ASSET-011, REQ-ASSET-012 | Must/Should / 02,08 | S1,S2 | [系统架构](04-system-architecture.md) | TEST-ASSET-004 | 缩略图/进度/筛选通过；PLANNED |
| REQ-MEDIA-001, REQ-MEDIA-002 | Must / 02 | S1,S3 | [媒体流程](07-media-pipeline.md) | TEST-MEDIA-001 | FFprobe/代理/缩略图真实样例；PLANNED |
| REQ-MEDIA-003, REQ-MEDIA-004, REQ-MEDIA-005, REQ-MEDIA-006 | Must / 03 | S1,S3 | [媒体流程](07-media-pipeline.md) | TEST-MEDIA-002 | 镜头工程限定 PASS；CoQuality `v0.1.1` 入场修复通过；CoAudio `v0.1` 已实现音频基础特征；自然人工真值和独立节律仍延期 |
| REQ-MEDIA-007, REQ-MEDIA-008, REQ-MEDIA-009 | Should / 03 | S1,S3 | [技术选型](08-technology-selection.md) | TEST-MEDIA-003 | CoAudio v0.1.1 按负责人批准范围通过；本机视觉和普通话转写已完成工程验证；Phase 03.6 已接入 Worker/MySQL/API，当前等待 Phase 03.6 负责人审查 |
| REQ-MEDIA-010, REQ-MEDIA-011, REQ-MEDIA-012 | Should/Must / 03 | S1,S3,S4 | [数据契约](06-data-contracts.md) | TEST-MEDIA-004 | 质量风险区间工程实现待审查；自然人工评价、地理授权、Worker 缓存版本仍延期 |
| REQ-PERF-001 | Should / 12 | S5 | [媒体流程](07-media-pipeline.md) | TEST-PERF-001 | 长视频内存受控；PLANNED |

## 4. CoAlign

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-ALIGN-001, REQ-ALIGN-002, REQ-ALIGN-003 | Must / 04 | S1,S3,S5 | [CoAlign](algorithms/01-coalign-design.md) | TEST-ALIGN-001 | 时间语义/候选/音频锚点通过；PLANNED |
| REQ-ALIGN-004, REQ-ALIGN-005, REQ-ALIGN-006 | Must/Should / 04 | S1,S3 | [CoAlign](algorithms/01-coalign-design.md) | TEST-ALIGN-002 | 融合/三态/语义不当同步通过；PLANNED |
| REQ-ALIGN-007, REQ-ALIGN-008 | Must / 04 | S3,S5 | [CoAlign](algorithms/01-coalign-design.md) | TEST-ALIGN-003 | 分量/仿射/冲突拒绝通过；PLANNED |
| REQ-ALIGN-009, REQ-ALIGN-010, REQ-ALIGN-011 | Must/Should / 04 | S1,S5 | [CoAlign](algorithms/01-coalign-design.md) | TEST-ALIGN-004 | 证据/修正/基线通过；PLANNED |

## 5. EventGraph

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-EVENT-001, REQ-EVENT-002, REQ-EVENT-003 | Must / 05 | S1,S3 | [EventGraph](algorithms/phase-05/algorithm-design.md) | TEST-EVENT-001 | 负责人条件验收；七类入场问题由 v0.1.1 修复，PASS_WITH_APPROVED_SCOPE |
| REQ-EVENT-004, REQ-EVENT-005, REQ-EVENT-006 | Must / 05 | S1,S3 | [EventGraph](algorithms/phase-05/algorithm-design.md) | TEST-EVENT-002 | 顺序/局部证据/候选 v2/MySQL 图通过；PASS_WITH_APPROVED_SCOPE |
| REQ-EVENT-007, REQ-EVENT-008, REQ-EVENT-009 | Should / 05 | S1,S2 | [系统架构](04-system-architecture.md) | TEST-EVENT-003 | 检索/可视/修正通过；PLANNED |
| REQ-EVENT-010, REQ-EVENT-011 | Must / 05 | S3,S5 | [EventGraph](algorithms/phase-05/algorithm-design.md) | TEST-EVENT-004 | 局部复用在等价证明前禁用，安全全量回退通过；PASS_WITH_APPROVED_SCOPE |

## 6. 创作意图与叙事

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-INTENT-001, REQ-INTENT-002 | Must / 06 | S1,S2 | [StoryOpt 实现](algorithms/phase-06/implementation.md) | TEST-INTENT-001 | 规则结构化意图/版本通过；PASS_WITH_APPROVED_SCOPE |
| REQ-INTENT-003, REQ-INTENT-004, REQ-INTENT-005 | Must/Should / 06 | S1,S4 | [StoryOpt 算法](algorithms/phase-06/algorithm-design.md) | TEST-INTENT-002 | 澄清/冲突/无模型规则降级通过；授权模型直接路径 NOT_RUN |
| REQ-STORY-001, REQ-STORY-002, REQ-STORY-003 | Must / 06 | S1,S3 | [StoryOpt 算法](algorithms/phase-06/algorithm-design.md) | TEST-STORY-001 | 候选/启发式目标/硬约束通过；PASS_WITH_APPROVED_SCOPE |
| REQ-STORY-004, REQ-STORY-005, REQ-STORY-006, REQ-STORY-007 | Must / 06 | S1,S3,S5 | [StoryOpt 实现](algorithms/phase-06/implementation.md) | TEST-STORY-002 | 有界选择/失败报告/结构化时间线/独立验证通过；PASS_WITH_APPROVED_SCOPE |
| REQ-STORY-008, REQ-STORY-009, REQ-STORY-010 | Should/Must / 06 | S1,S2 | [评测协议](algorithms/phase-06/evaluation-protocol.md) | TEST-STORY-003 | 基线/消融/诊断通过；LLM 直接基线与固定片段编辑仍 PARTIAL |

## 7. DeltaEdit 与渲染

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-EDIT-001, REQ-EDIT-002, REQ-EDIT-003, REQ-EDIT-004 | Must / 10 | S1,S3 | [DeltaEdit](algorithms/04-deltaedit-design.md) | TEST-EDIT-001 | 预览/多轨/基础编辑通过；PLANNED |
| REQ-EDIT-005, REQ-EDIT-006, REQ-EDIT-007 | Must / 10 | S1,S2 | [DeltaEdit](algorithms/04-deltaedit-design.md) | TEST-EDIT-002 | 细粒度锁定/版本/NL编辑通过；PLANNED |
| REQ-EDIT-008, REQ-EDIT-009, REQ-EDIT-010, REQ-EDIT-011 | Must/Should / 10 | S1,S5 | [DeltaEdit](algorithms/04-deltaedit-design.md) | TEST-EDIT-003 | 多字段锁定/传播/指标/冲突通过；PLANNED |
| REQ-RENDER-001, REQ-RENDER-002, REQ-RENDER-003 | Must / 02,11 | S1,S3 | [媒体流程](07-media-pipeline.md) | TEST-RENDER-001 | 真实 MP4/画幅/档位通过；PLANNED |
| REQ-RENDER-004, REQ-RENDER-005, REQ-RENDER-006 | Must / 11 | S3,S5 | [系统架构](04-system-architecture.md) | TEST-RENDER-002 | 进度/取消/恢复/校验通过；PLANNED |
| REQ-RENDER-007, REQ-RENDER-008 | Must/Should / 11 | S1,S2 | [媒体流程](07-media-pipeline.md) | TEST-RENDER-003 | 保存分享/预览一致性通过；PLANNED |

## 8. 工程、安全与性能

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-ENG-001, REQ-ENG-002, REQ-ENG-003 | Must / 01—14 | S3,S6 | [研发路线](11-development-roadmap.md) | TEST-ENG-001 | 骨架/MySQL/评测可复现；PLANNED |
| REQ-ENG-004, REQ-ENG-005 | Should/Must / 12 | S5,S6 | [系统架构](04-system-architecture.md) | TEST-ENG-002 | 监测/备份/恢复通过；PLANNED |
| REQ-ENG-006, REQ-ENG-007 | Must / 14 | S1,S6 | [隐私许可](09-privacy-and-licensing.md) | TEST-ENG-003 | 部署/许可/Release 审查通过；PLANNED |
| REQ-PRIVACY-001, REQ-PRIVACY-002, REQ-PRIVACY-003 | Must / 08,12 | S1,S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-SEC-001 | 隔离/同意/撤回通过；PLANNED |
| REQ-PRIVACY-004, REQ-PRIVACY-005 | Must / 01,12 | S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-SEC-002 | 注入/文件/秘密测试通过；PLANNED |
| REQ-PRIVACY-006 | Won't / 长期 | S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-SEC-003 | 功能不依赖人脸身份；WON'T |
| REQ-PERF-002, REQ-PERF-003, REQ-PERF-004 | Must/Should / 12 | S5,S6 | [数据库](05-database-design.md) | TEST-PERF-002 | 租约/索引/真实资源报告；PLANNED |

## 9. 范围排除

| 需求 ID | 优先级 / 阶段 | 来源 | 设计文档 | 测试编号 | 验收与状态 |
| --- | --- | --- | --- | --- | --- |
| REQ-SCOPE-001, REQ-SCOPE-002 | Won't / 不开发 | S2 | [项目章程](00-project-charter.md) | TEST-SCOPE-001 | 产品不出现生成视频/专业特效；WON'T |
| REQ-SCOPE-003, REQ-SCOPE-004 | Won't / 不开发 | S2 | [项目章程](00-project-charter.md) | TEST-SCOPE-002 | 不出现直播/社交信息流；WON'T |
| REQ-SCOPE-005, REQ-SCOPE-006 | Won't / 不开发 | S2,S4 | [隐私许可](09-privacy-and-licensing.md) | TEST-SCOPE-003 | 无支付订阅/人脸身份库；WON'T |

## 10. 官方要求追踪

| 官方要求 | 产品需求 | 阶段 | 证据 |
| --- | --- | --- | --- |
| 真实场景完整流程 | REQ-PROJECT-001, REQ-ASSET-001, REQ-STORY-001, REQ-RENDER-001 | 07—11 | E2E 真实素材视频与记录 |
| AI 多模态理解 | REQ-MEDIA-003—009 | 03 | 特征/模型/运行记录 |
| 用户调整与个性化 | REQ-INTENT-001, REQ-STORY-008, REQ-EDIT-007 | 06—10 | 意图差异与局部修改测试 |
| 授权/隐私 | REQ-ASSET-006—007, REQ-PRIVACY-001—005 | 08—12 | 越权/撤回安全测试 |
| 可运行原型 | REQ-ENG-001, REQ-RENDER-001, REQ-RENDER-007 | 07—14 | APK、部署、可播放 MP4 |
| 工程质量 | REQ-ENG-001—007 | 01—14 | CI、迁移、文档、许可证 |

## 11. 校验规则

## 11.1 Phase 01 实现状态更新

| 需求 ID | 当前状态 | 证据/限制 |
| --- | --- | --- |
| REQ-ENG-001 | IMPLEMENTED | Monorepo、Python 3.12、lockfile、真实 MySQL 双库/账号迁移、API、Worker、Android 构建均通过 |
| REQ-ENG-002 | PARTIAL | Git 本地提交、迁移脚本、CI 配置、测试已建立；远程 CI 未运行 |
| REQ-ENG-003 | PLANNED | 评测工具不在 Phase 01 范围 |
| REQ-ENG-004 | PLANNED | 生产监测不在 Phase 01 范围 |
| REQ-ENG-005 | PARTIAL | 真实连接池、事务、约束、回滚与 Worker 心跳测试通过；完整备份和故障恢复仍属后续 |
| REQ-ENG-006 | PARTIAL | 本地/CI/Compose 配置存在；Docker 和远程 CI 未运行 |
| REQ-ENG-007 | PLANNED | 完整许可证/SBOM/Release 审查属于后续 |
| REQ-COMP-001 | PARTIAL | Android APK 构建成功；Pixel 7/API 35 安装、通信与错误恢复由负责人手动验收 PASS，Phase 02.0 还使用最新 APK 完成 Codex 自动 UI 回归 |
| REQ-COMP-002 | PARTIAL | 工程规则和 AI 记录要求已写入；尚无后续阶段开发交互证据 |
| REQ-COMP-003 | PLANNED | 赛事提交材料属于 Phase 14 |
| REQ-MEDIA-001, REQ-MEDIA-002 | PARTIAL | FFmpeg/FFprobe 9.1 工具链和合成 smoke 通过；7 个唯一真实文件完成 H.264/HEVC、CFR/VFR、旋转、SDR、长视频及完整解码，MOV/HDR/无音轨/1080p 仍缺 |

这些状态不改变 118 个永久需求编号。

## 11.2 Phase 02.0 就绪更新

| 需求 ID | 当前状态 | Phase 02.0 证据/限制 |
| --- | --- | --- |
| REQ-ENG-001 | IMPLEMENTED | Phase 01 基线保留；新增项目级媒体工具锁、Windows PowerShell 5.1 安装/检查/smoke 脚本 |
| REQ-ENG-002 | PARTIAL | FFmpeg 来源、哈希、构建配置和测试可复现；远程 CI 与 Linux/Docker 未运行 |
| REQ-ENG-006 | PARTIAL | 工程配置已记录；公开发行许可证/SBOM/source offer 尚未完成 |
| REQ-ENG-007 | PARTIAL | ADR-006 明确当前仅内部使用；最终许可与 Release 审查未完成 |
| REQ-ASSET-007, REQ-ASSET-008 | PARTIAL | 开发/测试媒体目录分离且 Git 忽略；正式存储适配、引用和撤回未实现 |
| REQ-MEDIA-001, REQ-MEDIA-002 | PARTIAL | 合成 smoke 与 7 个唯一真实文件 FFprobe/完整解码通过；授权基础 PASS，完整矩阵缺 MOV、确认 HDR、无音轨、1080p，不代表 API/Worker 功能完成 |
| REQ-PERF-001 | PLANNED | 尚无真实长视频资源与并发/取消/临时空间测试 |
| REQ-PRIVACY-005 | PARTIAL | 工具命令不打印密码，日志仅在本机忽略目录；正式业务日志/路径脱敏仍待实现 |

Phase 02.0 没有新增需求编号；新增实现是原 `REQ-ENG`、`REQ-ASSET`、`REQ-MEDIA`、`REQ-PERF` 和 `REQ-PRIVACY` 的阶段前置工程证据。业务实现状态仍按未来阶段验收更新。

ADR-007 只调整阶段门禁的责任划分，不改变、删除或新增 118 个永久需求 ID。MOV/HDR/无音轨/1080p/多分辨率和跨设备数据条件仍保留在对应后续阶段的测试与验收要求中。

## 11.3 Phase 02.1 实现状态更新

| 需求 ID | 当前状态 | Phase 02.1 证据/限制 |
| --- | --- | --- |
| REQ-ASSET-004 | PARTIAL | SHA-256 流式计算、重复导入和物理去重已真实通过；完整上传会话/撤回来仍属后续 |
| REQ-ASSET-005, REQ-ASSET-006 | PARTIAL | 原始对象不可覆盖、来源类别/授权引用已持久化；正式权限和撤回传播未实现 |
| REQ-ASSET-007, REQ-ASSET-008 | PARTIAL | 开发/测试媒体根隔离、原始/派生目录边界、内容寻址存储和一致性检查已实现 |
| REQ-ASSET-010, REQ-ASSET-011 | PARTIAL | 单文件/授权 manifest 的 CLI 进度式结果与结构化错误已实现；正式上传进度/UI 未实现 |
| REQ-MEDIA-001 | IMPLEMENTED（Phase 02.1） | 实际 FFprobe、视频/音频流解析、旋转、CFR/VFR、HDR 识别和真实解码验证 |
| REQ-MEDIA-002 | PARTIAL | Phase 02.2 已实现本机同步缩略图、指定时间画面和 CPU 代理，7 个真实素材及 35 个派生对象验证通过；正式异步媒体 Worker、完整真实兼容矩阵和 Android Media3 仍属后续 |
| REQ-PERF-001 | PARTIAL | 已记录真实长视频代理和本机资源采样；完整并发吞吐、长期压力和内存峰值门槛未测 |
| REQ-PRIVACY-004, REQ-PRIVACY-005 | PARTIAL | URL/路径输入受限、数组式进程调用、输出上限、路径脱敏和本机 API 已实现；正式集中日志/权限未实现 |
| REQ-ENG-001, REQ-ENG-002 | IMPLEMENTED/PARTIAL | 新迁移、真实 MySQL、CLI、API、并发和一致性测试通过；远程 CI 未运行 |

Phase 02.1 未新增永久需求 ID。历史初审时，逐文件拍摄者授权待补充，当时 `REQ-ASSET-006` 与真实素材验收保持阻塞。

后续文档检查至少确认：

1. `docs/03-requirements.md` 的每个 ID 在本文件出现。
2. 本文件不存在未在需求表定义的 ID。
3. 每个 ID 有阶段、设计指向、测试编号和状态。
4. 设计指向的相对链接可解析。
5. `Won't` 不进入当前阶段实现范围。

## Phase 02.2

本轮增量实现并验证 REQ-ASSET-010、REQ-ASSET-011、REQ-MEDIA-002 涉及的本地缩略图和代理能力，并复用 REQ-MEDIA-001 的探测能力：

- 28 张真实缩略图、7 个真实 Proxy 360、35 个一致派生对象；
- 指定时间画面、旋转/比例、VFR/CFR 时间映射和音轨标准化；
- 缓存复用、并发去重、事务补偿、损坏检测、originals SHA-256 不变；
- MySQL `0003_phase022`、CLI、派生 API 与 HTTP Range；
- 合成 MOV/1080p/无音轨/HDR 拒绝边界。

正式产品需求、多人权限、Android 产品化保持各自阶段状态。真实 HDR/MOV/无音轨/1080p 和 Android Media3 仍为未覆盖，完整媒体矩阵保持 `PARTIAL`。

负责人已于 2026-12-02 手动验收 Phase 02.2 并正式确认 `PASS`。性能证据现区分对象创建时记录的编码/验证耗时、已有缓存复用和未测量项；不能再用缓存命中耗时冒充首次生成。该阶段未新增或删除 118 个永久需求 ID。

## Phase 02.3

| 需求 ID | 当前状态 | Phase 02.3 证据/限制 |
| --- | --- | --- |
| REQ-MEDIA-002 | PARTIAL | 增加版本化剪辑计划、精确裁剪、FIT 标准化、原声标准化和顺序拼接；异步 Worker 与完整 Android Media3 仍属后续 |
| REQ-ASSET-007, REQ-ASSET-008 | PARTIAL | 原件只读、成片独立存储、暂存/校验/原子发布和数据库一致性已验证；正式 Project 权限与撤回清理未实现 |
| REQ-RENDER-001 | PARTIAL | 真实 720p/1080p、H.264/AAC MP4、横竖屏和多设备拼接通过；Android 完整导出及后续分享阶段仍待完成 |
| REQ-RENDER-002 | PARTIAL | 当前同步渲染有完整输出验证、幂等和失败补偿；进度、取消、恢复和异步 Worker 仍属 Phase 02.4/后续 |
| REQ-RENDER-004, REQ-RENDER-005, REQ-RENDER-006 | PARTIAL | 本机验证、SHA-256、解码、帧数、采样数和计划/文件一致性已实现；生产 Worker 恢复与整片分享未实现 |
| REQ-PRIVACY-004, REQ-PRIVACY-005 | PARTIAL | 无任意路径/参数、回环 API、授权重验和路径脱敏已验证；正式集中日志/多用户权限未实现 |

Phase 02.3 不新增永久需求编号。产品级 Android 剪辑器、多轨、复杂转场、核心四项算法和正式多人权限仍保持各自阶段状态。

## Phase 02.4

| 需求 ID | 当前状态 | Phase 02.4 证据/限制 |
| --- | --- | --- |
| REQ-MEDIA-001, REQ-MEDIA-002 | PARTIAL（Phase 02 门禁 PASS） | FFprobe/完整解码覆盖团队自采 720p、公开 1080p 横竖屏、179.477 秒长片、MOV 容器、PQ HDR 和公开无音轨；异步导入、派生、裁剪与 1080p MP4 实际输出通过。原生手机 MOV/HDR/无音轨/1080p 保留未覆盖 |
| REQ-ASSET-004, REQ-ASSET-005, REQ-ASSET-006, REQ-ASSET-007, REQ-ASSET-008 | PARTIAL | 域内 SHA-256 去重、源授权、衍生来源、内容寻址存储、一致性检查通过；正式 Project 权限、上传会话与撤回传播仍属 Phase 08 |
| REQ-PERF-001 | PARTIAL（Phase 02 基线通过） | 179.433 秒输出任务实测 118.544 秒；FFmpeg 69.928 秒、验证 21.867 秒、临时峰值 44,347,313 B。174.790 秒采样窗口的 Worker 进程树峰值工作集 373,157,888 B；更大规模并发压力仍未测 |
| REQ-RENDER-001, REQ-RENDER-002, REQ-RENDER-004, REQ-RENDER-005, REQ-RENDER-006 | PARTIAL（Phase 02 门禁 PASS） | 版本化任务、真实 Worker、进度、取消、恢复、横竖屏 1080p 输出完整性及 HTTP Range 通过；Android Media3 真机为 NOT_RUN，生产部署与分享归后续阶段 |
| REQ-PRIVACY-004, REQ-PRIVACY-005 | PARTIAL | 公开素材逐文件许可登记、独立域、回环 API、授权重验和路径脱敏已验证；正式集中日志、多人权限与撤回传播未实现 |

2026-12-03 Phase 02 正式归档。负责人已通过六部成片播放并批准格式验收范围，产品级需求沿用各自的阶段。Phase 03 前置条件通过，开发待负责人单独授权。

### Phase 02 延期事项追踪

保留现有 118 项永久需求 ID 与测试映射。以下索引将已批准延期的事项关联到既有需求，[路线图](11-development-roadmap.md#phase-02-已批准延期的验收事项)记录完整原因和关闭标准。

| 遗留事项 | 关联需求 | 现状与原因 | 阶段及关闭证据 |
| --- | --- | --- | --- |
| 原生手机 1080p | REQ-ASSET-001、REQ-MEDIA-001、REQ-MEDIA-002 | NOT_COVERED，自采原片为 720p 级 | Phase 12，授权原生横竖样本的探测、解码、派生和成片 |
| 原生手机 MOV | REQ-ASSET-001、REQ-MEDIA-001、REQ-MEDIA-002 | NOT_COVERED，验收使用公开重新封装件 | Phase 12，授权原生 MOV 容器和全链路结果 |
| 原生手机 HDR | REQ-ASSET-001、REQ-MEDIA-001、REQ-MEDIA-002 | NOT_COVERED，采用公开转码件做安全拒绝 | Phase 12，授权原生 HDR 的色彩信号、解码与策略结果 |
| 原生手机无音轨 | REQ-ASSET-001、REQ-MEDIA-001、REQ-MEDIA-002 | NOT_COVERED，使用公开无音轨和自采去音轨 | Phase 12，授权原生零音轨、静音补轨和混剪 |
| Android Media3 真机成片 | REQ-COMP-001、REQ-RENDER-001 | NOT_RUN，本轮为本机播放器和回环 API | Phase 09，真机播放、拖动、方向、音画和 EOF |
| Linux | REQ-ENG-002 | NOT_RUN，当前锁定 Windows | Phase 12，Linux 上工具链、MySQL、API 和 Worker 回归 |
| Docker | REQ-ENG-002、REQ-ENG-005 | NOT_RUN，当前为本机进程与 MySQL | Phase 12，镜像、媒体卷、迁移与 Worker 恢复 |
| 远程 CI | REQ-ENG-002、REQ-ENG-006 | NOT_RUN，仓库为本地 Git | Phase 12 远程作业日志，Phase 14 发布门禁 |
| Worker 心跳频率及日志 | REQ-ENG-004、REQ-RENDER-004 | OPEN，心跳日志较密 | Phase 12，事件频率及续租/恢复/诊断回归 |
| 历史 Worker 在线判断 | REQ-ENG-004、REQ-ENG-005 | OPEN，过期心跳可能显示 IDLE | Phase 12，过期、停机与重新上线验证 |
| Windows Job Object 挂接前窗口 | REQ-ENG-005、REQ-RENDER-006 | OPEN，启动与挂接存在时间窗口 | Phase 12，故障注入、子进程退出与暂存恢复 |
| 项目级撤回、到期删除及跨设备副本 | REQ-ASSET-007、REQ-PRIVACY-003 | OPEN，已有本地授权复核 | Phase 08，撤回/到期拦截、派生清理审计和副本处置 |
| favicon 404 | REQ-COMP-001 | OPEN，本机播放入口无图标 | Phase 09，验证入口图标或移除无效请求 |

## Phase 03.0 设计关联

2026-12-03，负责人正式验收 Phase 03.0，确认需求追踪 `PASS`。以下为既有需求映射，正式实现状态沿用原条目。118 个原始 ID 保持原样。 [负责人确认](acceptance/phase-03-0-report.md)

| 既有需求 | Phase 03 设计及验收映射 |
| --- | --- |
| REQ-MEDIA-003 | 03.1 实际 PTS、镜头/渐变状态、未校准得分及原因；TEST-MEDIA-002 |
| REQ-MEDIA-004 | 03.2 代表帧、03.3 正式质量接入；TEST-MEDIA-002 |
| REQ-MEDIA-005 | 03.3 可解释清晰/曝光/抖动/有效时长和异常；TEST-MEDIA-002 |
| REQ-MEDIA-006 | 03.4 短时能量、过零、频谱、节律及无轨；TEST-MEDIA-002 |
| REQ-MEDIA-007 | 03.4 指纹版本、窗口、噪声与局部源时钟；TEST-MEDIA-003 |
| REQ-MEDIA-008 | 03.5 可替换中文本地 ASR，03.7 中文 CER、源时戳、静音拒绝与权限；TEST-MEDIA-003 |
| REQ-MEDIA-009 | 03.5 传统与可替换视觉语义、授权主体标签与相似度界限；TEST-MEDIA-003 |
| REQ-MEDIA-010 | 03.6 地理位置独立同意、默认缺省及本地最小精度，03.7 授权/撤回验收；TEST-MEDIA-004 |
| REQ-MEDIA-011 | 03.3 异常区间与解释，建议状态保留原件；TEST-MEDIA-004 |
| REQ-MEDIA-012 | 03.6 scope、版本、SHA-256 和依赖驱动的缓存，03.7 复用及撤回验证；TEST-MEDIA-004 |
| REQ-ENG-003、REQ-PERF-001 | 03.0 设计评测快照，03.1–03.7 冻结数据和环境、CPU 流式边界；TEST-ENG-001 和原性能追踪 |
| REQ-MEDIA-001、REQ-MEDIA-002 及 REQ-ASSET 系列 | Phase 02 探测、授权、派生、源引用和真实 PTS 为输入。Phase 08 正式项目权限及上传关系仍由原阶段验收 |
| REQ-ALIGN、REQ-EVENT、REQ-STORY、REQ-EDIT | 分别消费局部音频/视觉证据、镜头及语义、质量及候选、不可变版本及依赖；四项算法在原阶段验证 |
| REQ-AUTH、REQ-PROJECT、REQ-RENDER、REQ-PRIVACY | 权限、版本、展示与撤回约束，渲染与多人业务保留原阶段边界 |
| REQ-COMP、REQ-ENG、REQ-PERF 其余项 | 算法证据、许可证、可复现和资源追踪，当前阶段先建立证据链 |
| REQ-INTENT、REQ-SCOPE | 用户偏好和范围约束；保持原计划及六项冻结范围，身份识别禁止作为必需功能 |

逐 ID 的 118 项关联导出保存在本机 Phase 03.0 验收证据。 [子阶段及原测试要求](algorithms/phase-03/implementation-roadmap.md) · [整体评测设计](algorithms/phase-03/evaluation-plan.md)

### AI 创作与手动编辑的扩展追踪

以下映射用于后续阶段设计与验收，既有需求 ID、优先级和实现状态沿用冻结条目。滤镜、独立文字叠层等补充产品能力在 Phase 11 定义具体支持范围。

| 能力及原需求关联 | 阶段与预计验收证据 |
| --- | --- |
| 真实镜头候选的来源、时间、版本和解释。REQ-MEDIA-003、REQ-MEDIA-004、REQ-MEDIA-005、REQ-MEDIA-012、REQ-STORY-001 | Phase 03 发布可复用的源证据。Phase 04 对齐、05 事件图按各自契约消费。Phase 06 验证候选能回到已授权原件和确切区间，模态缺失或未知时间按规则处理 |
| 意图、选择、顺序、节奏和转场/效果建议。REQ-INTENT-002、REQ-STORY-004、REQ-STORY-006、REQ-STORY-007 | Phase 06 核对结构化方案、真实直接相邻边、参数、总时长和硬约束。Phase 07 验证兼容的硬切方案能从真实输入导出 MP4，能力不符时提供诊断 |
| 多轨、AI 方案手改、局部修改与版本。REQ-EDIT-002、REQ-EDIT-003、REQ-EDIT-004、REQ-EDIT-006、REQ-EDIT-008、REQ-EDIT-010 | Phase 10 验证轨道管理、源素材不覆盖、撤销/恢复及乐观并发。局部修改比较实际输出影响和锁定约束，验证字幕、音频、叠层和相邻边的联动 |
| 转场、基础效果、字幕/文字样式和多音轨混合。关联 REQ-EDIT-004、REQ-RENDER-001、REQ-RENDER-008 | Phase 10 验证基础参数编辑与保存。Phase 11 用实际渲染核对转场边缘时长、文字/字幕样式、滤镜/色彩、原声/配乐混音与淡入淡出。预览差异显式记录 |
| 渲染 profile、效果版本、授权与 MP4 导出。REQ-RENDER-001、REQ-RENDER-003、REQ-RENDER-004、REQ-RENDER-006 | Phase 02 继续使用现有硬切验收基线。Phase 11 复验该基线，并校验版本化导出清单、源和资源摘要、时长、画幅、音频、输出文件及授权 |

Phase 03.0 的验收仍为调研、设计与只读可行性。 [架构差距及兼容规则](04-system-architecture.md#ai-创作与手动编辑的扩展边界)

## Phase 03.1.0 数据与评测准备

负责人授权为 `PHASE_03_1_OWNER_AUTHORIZATION=APPROVED`，当前仅执行 03.1.0。该子阶段没有新增、删除或重编永久需求 ID，也没有实现镜头检测算法或数据库迁移。

| 既有需求 | Phase 03.1.0 证据 | 当前状态 |
| --- | --- | --- |
| REQ-MEDIA-003 | 逐文件许可/授权登记、真实显示 PTS、CFR/VFR、完整解码、合成精确边界、标注与划分规范 | `PARTIAL`：数据基础通过候选审查，真实人工边界数量仍不足 |
| REQ-ENG-003 | 数据版本、公开候选元数据、生成器版本、配置哈希前置字段、真实终端检查记录 | `PARTIAL`：冻结准备完成，正式算法实验未运行 |
| REQ-PERF-001 | 数据规模、媒体字节、运行时资源评测字段和冷/热运行协议 | `NOT_RUN`：本子阶段不实现检测器，无算法性能结果 |

验收候选证据见 [Phase 03.1.0 报告](acceptance/phase-03-1-0-report.md)、[许可报告](acceptance/phase-03-1-0-license-report.md)、[数据规格](algorithms/phase-03/shot-dataset-specification.md)及[评测协议](algorithms/phase-03/shot-evaluation-protocol.md)。正式状态仍待负责人验收，Phase 03.1.1 不得自动开始。

## Phase 06 入场修复与 Phase 07 自动成片

2026-12-08，负责人条件授权后的 StoryOpt 修复发布
`coframe.storyopt/v0.2`，Phase 06 更新为 `PASS_WITH_APPROVED_SCOPE`。
Phase 07 当前为 `OWNER_REVIEW_REQUIRED`，Phase 08 未获授权。

| 既有需求 | Phase 07 实际证据 | 当前状态 |
| --- | --- | --- |
| REQ-INTENT-001—005、REQ-STORY-001—008 | 硬约束统一验证、独立时间线校验、局部裁剪证据、硬切优先、音乐/字幕授权、规则意图反例和真实双意图成片 | `PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-STORY-009 | 入选/未入选原因和真实 RenderPlan 可查看；固定片段编辑仍属 Phase 10 | `PARTIAL` |
| REQ-STORY-010 | 事件图、顺序、质量、均匀和固定模板对照保留；授权 LLM 直接基线仍 `NOT_RUN` | `PARTIAL` |
| REQ-RENDER-001 | 真实自动链路已渲染基础转场、滤镜、音乐、ducking、ASR 字幕和 MP4 | `PARTIAL_OWNER_REVIEW_REQUIRED` |
| REQ-RENDER-002 | 真实输出横屏 1280×720 和竖屏 720×1280 | `PARTIAL_OWNER_REVIEW_REQUIRED` |
| REQ-RENDER-003 | H.264 `yuv420p`、AAC 48 kHz stereo；仅 720p 横竖档，1080p/480p 未实现 | `PARTIAL` |
| REQ-RENDER-004—006 | MySQL 父/子任务、阶段耗时、取消、重试状态、服务实例重建、完整 FFprobe/音视频解码/帧数/采样数/SHA-256 | `PARTIAL_OWNER_REVIEW_REQUIRED`；真实进程强杀恢复未测 |
| REQ-RENDER-007—008 | Android 保存/分享和 Media3 准确预览未实现 | `NOT_IMPLEMENTED` |
| REQ-ASSET-006—008、REQ-PRIVACY-003 | 当前 scope 的素材、音乐、ASR、字体和视频依赖在提交、发布、读取时重验；音乐撤回阻断成片读取；正式 Project 权限与物理删除策略仍属 Phase 08 | `PARTIAL` |
| REQ-ENG-003、REQ-PERF-001 | 真实实验冻结输入/输出摘要；记录渲染和阶段耗时；未做多成员规模压力与低端设备认证 | `PARTIAL` |

全局测试：664 passed、1 skipped、0 failed（非 MySQL）；2 passed（Phase
06/07 真实 MySQL/Worker/API）。集中证据见
[Phase 07 报告](acceptance/phase-07-report.md)和
[效果对照](acceptance/evidence/phase-07/effect-controls.json)。

自然独立多手机、真实用户叙事质量、Android Media3 和生产级渲染不得因本阶段
工程闭环而标为已完成。

## Phase 07.1 高质量智能剪辑

负责人实际观看 Phase 07 后未确认创作差异、音乐、转场、滤镜、混音和整体观看
价值，产品质量保持未通过。Phase 07.1 当前为
`OWNER_REVIEW_REQUIRED`，负责人视觉验收为 `PENDING_REVIEW`。

| 既有需求 | Phase 07.1 实际证据 | 当前状态 |
| --- | --- | --- |
| REQ-STORY-001—008 | StoryOpt `v0.3.2`、故事节拍、内容价值、连续性、低价值/突兀切换惩罚、有效时长搜索；旧 24 片段变为新版 10 片段 | `PARTIAL_OWNER_VISUAL_REVIEW_REQUIRED` |
| REQ-STORY-009—010 | 选择原因、故事计划、同素材 fast/calm 时间线和 RenderPlan 可复查；人工参考成片仍无 | `PARTIAL` |
| REQ-RENDER-001 | 真实输出叠化、淡黑、增强调色、推拉、标题、音乐混音和字幕 | `PARTIAL_OWNER_REVIEW_REQUIRED` |
| REQ-RENDER-002—003 | 横屏 1280×720、竖屏 720×1280；仍是 720p 范围 | `PARTIAL` |
| REQ-RENDER-004—006 | Worker 身份、发布、取消/恢复、完整解码、黑场/冻结/响度检查 | `PARTIAL_OWNER_REVIEW_REQUIRED` |
| REQ-INTENT-001—004 | 明确叠化/淡黑/混合转场和风格解析 | `PASS_WITH_APPROVED_SCOPE_PHASE_06`，混合转场复测通过 |
| REQ-MEDIA-006—009 | 项目自有音乐 BPM/节拍/能量；本地 ASR 仍含低可信错误 | `PARTIAL` |
| REQ-PRIVACY-003—005 | 音乐、算法、渲染版本进入任务身份；公共包脱敏 | `PARTIAL` |
| REQ-PERF-001—004 | 记录完整阶段/渲染耗时；未做低端设备和并发认证 | `PARTIAL` |

最终实际证据：

- 市场旅行 10 片段、27.566667 秒、9 叠化、0 极短片段；
- 轻快 8 片段、29.133333 秒、7 硬切；
- 舒缓 6 片段、28 秒、5 叠化；
- 校园 10 片段、40.366667 秒、8 硬切+1 叠化、13 字幕；
- 四部质量检查 `PASS`，完整音视频验证通过。

非关闭项包括负责人真实观看结论、ASR 文字质量、自然独立多手机、人工参考成片、
Android Media3 和正式发行许可。
