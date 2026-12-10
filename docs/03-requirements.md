# CoFrame 产品需求与范围冻结 V1.1

## 1. 文档约定

| 字段 | 规则 |
| --- | --- |
| 状态 | Phase 00 中全部正式业务需求均为 `PLANNED/NOT_IMPLEMENTED` |
| 优先级 | `Must`、`Should`、`Could`、`Won't` |
| 阶段 | 需求首次形成可验收能力的研发阶段，不代表可以跳过前置阶段 |
| ID | `REQ-<领域>-NNN`，永久唯一；范围改变时新增 ID，不复用旧 ID |
| 验收 | 行为结果、测试证据与手动步骤，见 [测试策略](12-testing-strategy.md) |

需求冻结不等于产品已经实现。标记为 `Must` 的功能也不得越过 Phase 00 或前置阶段提前开发。

## 2. 产品主流程

```text
创建多人项目
  → 邀请成员并授予范围
  → 成员拍摄/导入真实素材
  → 上传、校验、授权
  → FFprobe/代理/镜头/关键帧/音频与语义特征
  → CoAlign：精确同步、事件级关联或未知
  → EventGraph：事件、视角、重复、来源、顺序与证据
  → 创作意图：硬约束、柔性偏好、待澄清问题
  → StoryOpt：候选、选择、排序、时长和转场
  → 可解释时间线预览
  → DeltaEdit：局部修改、锁定验证、新版本
  → FFmpeg 渲染 H.264/AAC MP4
  → ffprobe 完整性校验、保存、分享
```

## 2.1 M00 赛事合规（阶段前置）

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-COMP-001 | Must | 00—14 | 手机端展示作品必须基于 Android；OPPO 能力保持可选，未启用时主流程仍可运行。状态：`PLANNED` |
| REQ-COMP-002 | Must | 00—14 | 合规使用 AI 辅助编程并保留交互/人工核验记录；团队可解释核心技术、架构和关键代码；明确开源与非开源模型、第三方组件；作品原创且核心工作在本届赛期完成。状态：`PLANNED` |
| REQ-COMP-003 | Must | 14 | 按官方阶段要求准备匿名提交材料：初赛项目计划书；复赛/决赛设计与技术报告、开发/测试/UI/数据/Beta/视频；全国决赛PPT/视频/程序及源代码；作品可现场运行。状态：`PLANNED` |

## 3. M01 用户与项目管理

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-AUTH-001 | Must | 08 | 用户可实名注册和登录；密码采用经审查的慢哈希，访问令牌可过期/刷新/撤销。状态：`NOT_IMPLEMENTED` |
| REQ-AUTH-002 | Must | 08 | 用户可查看和修改授权范围内的个人资料；敏感字段不进入日志。状态：`NOT_IMPLEMENTED` |
| REQ-AUTH-003 | Must | 08 | 会话可在设备维度撤销；被撤销 Token 不得继续访问项目资源。状态：`NOT_IMPLEMENTED` |
| REQ-AUTH-004 | Should | 08 | 用户可发起账号数据导出和删除流程；保留义务与删除完成状态可查询。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-001 | Must | 08 | 登录用户可创建项目，指定标题、时间范围、场景和封面；项目拥有唯一稳定 ID。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-002 | Must | 08 | 有权限成员可修改项目信息；并发写冲突必须由版本号检测并提示。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-003 | Must | 08 | 项目所有者可删除或归档项目；删除必须显示媒体与成片影响并进入可恢复窗口。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-004 | Must | 08 | 可通过一次性/限次邀请码邀请成员，邀请有角色、范围和过期时间。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-005 | Must | 08 | 支持 Owner、Editor、Contributor、Viewer 角色；服务端强制角色和项目成员校验。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-006 | Must | 08 | 成员权限变更或移除后立即阻止新的受限操作，并留下审计记录。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-007 | Should | 08 | 项目列表展示成员数、素材数、最近版本和任务状态；查询不得跨项目泄露。状态：`NOT_IMPLEMENTED` |
| REQ-PROJECT-008 | Should | 10 | 项目草稿可保存、比较、恢复和跨设备同步；离线操作使用幂等 ID 合并。状态：`NOT_IMPLEMENTED` |

## 4. M02 多人素材协同

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-ASSET-001 | Must | 02 | Android 可用 CameraX 拍摄照片/视频，并通过系统 Photo Picker 导入相册素材。验收必须使用真实手机文件。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-002 | Must | 08 | 支持视频/照片批量上传，单文件或批次失败不阻断其他文件重试。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-003 | Must | 08 | 上传会话记录分片范围、校验值、过期时间和状态，支持断点续传。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-004 | Must | 08 | 分片与完整文件计算 SHA-256；哈希不一致不得登记为可用素材。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-005 | Must | 08 | 批次内和项目内可发现完全重复文件；近重复检测标记为派生分析，不自动删除原件。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-006 | Must | 08 | 上传者必须明确选择共享范围并确认素材权利；项目成员只能访问授权范围内的原始与派生文件。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-007 | Must | 08 | 素材所有者可撤回授权；撤回后禁止新的下载、预览、处理和渲染，并触发派生数据失效流程。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-008 | Must | 02 | 原始、代理、缩略图、特征和成片分别保存为存储对象，MySQL 只存引用和元数据。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-009 | Must | 02 | 每项派生数据记录来源素材、处理类型、参数、算法/工具版本和内容哈希。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-010 | Must | 02 | 每个可用视频生成缩略图；缩略图请求必须经过同一项目/素材权限。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-011 | Should | 08 | 上传和任务可显示进度、错误类别、重试次数和取消状态；客户端重启后可恢复查询。状态：`NOT_IMPLEMENTED` |
| REQ-ASSET-012 | Should | 08 | 支持按成员、设备、日期、质量和事件筛选素材。状态：`NOT_IMPLEMENTED` |

## 5. M03 多模态素材理解

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-MEDIA-001 | Must | 02 | 上传完成后由 FFprobe 提取容器、流、时长、分辨率、旋转、帧率、PTS、音轨、编码、色彩和文件元数据。状态：`NOT_IMPLEMENTED` |
| REQ-MEDIA-002 | Must | 02 | 按探测结果生成可选代理视频和缩略图；失败给出可诊断错误码，不依靠扩展名判断格式。状态：`NOT_IMPLEMENTED` |
| REQ-MEDIA-003 | Must | 03 | 检测视频镜头边界并保存源 PTS 区间、检测方法和置信信息。状态：`NOT_IMPLEMENTED` |
| REQ-MEDIA-004 | Must | 03 | 为镜头提取代表性关键帧和关键帧时间点。状态：`IMPLEMENTED_ENGINEERING_REVIEW_REQUIRED`；人工内容质量延期至 Phase 13 |
| REQ-MEDIA-005 | Must | 03 | 评估清晰度、抖动、曝光、有效时长和黑场/遮挡等质量指标，并保留可解释分量。状态：`IMPLEMENTED_ENGINEERING_REVIEW_REQUIRED`；自然准确率和独立人工评价延期至 Phase 13 |
| REQ-MEDIA-006 | Must | 03 | 提取短时能量、过零率、频谱、节律等音频特征；无音轨必须显式标记。状态：`IMPLEMENTED_WITH_SCOPE`（能量、过零、频谱、谱通量和无轨/静音已实现；独立节律估计未在本阶段扩展） |
| REQ-MEDIA-007 | Should | 03 | 生成用于匹配的音频指纹，记录算法、版本、窗口和参数。状态：`IMPLEMENTED_OWNER_REVIEW_REQUIRED`（CoAudio v0.1 局部指纹与匹配） |
| REQ-MEDIA-008 | Should | 03 | 可替换适配器生成语音转写和时间戳；原始转写按隐私规则访问。CoSense 已完成本机普通话工程验证，真实泛化、时间戳精度和产品集成待验收。 |
| REQ-MEDIA-009 | Should | 03 | 可替换视觉模型生成场景/物体/语义特征；原始 logit 作为未校准分数。CoSense 已完成本机工程验证，产品集成待验收。 |
| REQ-MEDIA-010 | Should | 03 | 经用户授权时可读取地理位置；默认不向外部服务发送精确位置。状态：`NOT_IMPLEMENTED` |
| REQ-MEDIA-011 | Should | 03 | 识别无效片段并保留原因和区间；自动建议不能直接删除原始素材。状态：`IMPLEMENTED_ENGINEERING_REVIEW_REQUIRED`；取消与人工标签延期至 Phase 13 |
| REQ-MEDIA-012 | Must | 03 | 特征带内容哈希和版本缓存，同参数重复任务可复用；升级算法不覆盖旧结果。状态：`NOT_IMPLEMENTED` |
| REQ-PERF-001 | Should | 12 | 采用代理素材、关键帧与流式处理控制内存；不得将完整长视频一次性解码进内存。状态：`NOT_IMPLEMENTED` |

## 6. M04 跨设备时空语义对齐（CoAlign）

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-ALIGN-001 | Must | 04 | 解析设备时间、文件时间、媒体 PTS、时区和缺失状态，禁止将不同时间语义混用。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-002 | Must | 04 | 通过元数据产生候选筛选，但元数据时间不能作为真实拍摄时间的充分证据。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-003 | Must | 04 | 对音频执行标准化、STFT、谱峰、哈希匹配和时间差投票，输出原始证据与参数。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-004 | Should | 04 | 通过可替换视觉/语音适配器提供候选锚点或事件级辅助证据。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-005 | Must | 04 | 多模态证据融合保存各模态原始分、权重、校准置信度和算法版本。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-006 | Must | 04 | 只有可靠且延迟可解释/受约束的物理时间锚点可支持 `EXACT_SYNC`；语义相似只能支持 `EVENT_ONLY`；不足或冲突返回 `UNKNOWN`。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-007 | Must | 04 | 构建方向统一的可靠两两时间约束图；每分量固定唯一参考 `b_r=0`，按分量求解平移；只有锚点秩、跨度和条件数通过才尝试仿射。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-008 | Must | 04 | 检测循环冲突、低内点比、错误接受和跨分量不可辨识；拒绝传播错误锚点。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-009 | Must | 04 | 对齐结果提供配对、偏移、误差、状态、原因和证据可视化；事件级结果不显示虚假毫秒偏移。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-010 | Should | 04 | 用户可确认、拒绝或人工指定锚点；修正产生新的算法图版本并审计。状态：`NOT_IMPLEMENTED` |
| REQ-ALIGN-011 | Must | 04 | 提供文件时间、元数据、音视频单模态、两两无全局优化与融合方法的冻结基线。状态：`NOT_IMPLEMENTED` |

## 7. M05 多视角语义事件图（EventGraph）

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-EVENT-001 | Must | 05 | 从镜头、时间、场景、来源和授权特征提取事件候选。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-002 | Must | 05 | 通过多模态证据和正/负/时间约束聚类同事件镜头，禁止语义相似度的无限传递合并。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-003 | Must | 05 | 区分 `SAME_EVENT/DIFFERENT_EVENT/UNKNOWN`，并标记 `OVERLAP/SIMULTANEOUS/ALTERNATIVE_VIEW/DUPLICATE/PART_OF`；未比较对保持未知。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-004 | Must | 05 | 同一事件可包含不重叠阶段；时间不重叠不直接 cannot-link，时间重叠不直接 must-link；仅在证据充分时推理 `BEFORE/AFTER/OVERLAP`。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-005 | Must | 05 | 事件、节点、边保存来源、证据、置信度、用户确认和算法版本。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-006 | Must | 05 | 计算事件关键片段和多视角互补质量；重复归并不删除原镜头。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-007 | Should | 05 | 支持按“第一次登台”“朋友一起看日落”等自然语言检索事件，并返回证据供核对。状态：`NOT_IMPLEMENTED` |
| REQ-EVENT-008 | Should | 05 | Android 可浏览事件时间与关系图；事件图不取代可编辑影片时间线。状态：`NOT_IMPLEMENTED` |
| REQ-EVENT-009 | Should | 05 | 用户可调整事件归属和关系，修正冲突必须报告并传播到受影响范围。状态：`NOT_IMPLEMENTED` |
| REQ-EVENT-010 | Must | 05 | 新素材只更新受影响候选/连通分量；每次更新生成不可变图版本。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |
| REQ-EVENT-011 | Must | 05 | 提供文件时间聚类、单模态视觉、无约束融合和约束事件图基线。状态：`IMPLEMENTED_PHASE_05_ENGINEERING` |

## 8. M06 创作意图理解

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-INTENT-001 | Must | 06 | 接收自然语言中的主题、时长、主线、人物/主体、事件、节奏、风格、原声、字幕、保留/禁用素材和画幅。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-INTENT-002 | Must | 06 | 输出结构化 `CreationIntent`：硬性约束、柔性偏好、来源引用、优先级和 schema 版本。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-INTENT-003 | Must | 06 | 对缺失且影响合法性的信息提出澄清问题；不得自行发明人物身份或用户意图。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-INTENT-004 | Must | 06 | 检测冲突并返回涉及约束；未解决冲突不得静默生成违反硬约束的结果。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-INTENT-005 | Should | 06 | 意图解析器可替换，记录模型/规则版本、超时、错误和隐私策略；无外部模型时有明确降级。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06`，授权模型直接路径仍为 `NOT_RUN` |

## 9. M07 自主叙事剪辑（StoryOpt）

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-STORY-001 | Must | 06 | 从事件图生成带源区间、质量、语义相关、事件覆盖、视角互补、重复和节奏特征的镜头候选。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-STORY-002 | Must | 06 | 以归一化、可解释的分量组成目标函数，保存权重来源和算法配置。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-STORY-003 | Must | 06 | 硬约束包括授权、禁用素材、必须保留、锁定镜头、事件顺序和目标时长容差。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06`，锁定编辑细节延至 Phase 10 |
| REQ-STORY-004 | Must | 06 | 选择、叙事顺序和直接相邻剪辑路径分开建模；时长按实际相邻转场计算，大模型不得直接输出最终时间线。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06`，实现为有界启发式 |
| REQ-STORY-005 | Must | 06 | 对不可行任务返回冲突原因；超时降级只可调整柔性偏好，不得静默违反硬约束。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-STORY-006 | Must | 06 | 生成结构化多轨时间线，包括源区间、输出区间、事件、原声、字幕、转场和锁定。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06`，锁定编辑细节延至 Phase 10 |
| REQ-STORY-007 | Must | 06 | 独立验证器检查时长、授权、顺序、事件覆盖、重叠、锁定和输出区间连续性，并拒绝无效方案。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06` |
| REQ-STORY-008 | Should | 06 | 同一素材在不同主题/节奏/时长意图下可生成明显不同且可解释的候选。状态：`PASS_WITH_APPROVED_SCOPE_PHASE_06`，受控差异不等于用户满意度 |
| REQ-STORY-009 | Should | 06 | 用户可查看镜头入选理由、证据和未入选原因，并可固定满意片段。状态：`PARTIAL`，诊断页已实现，固定片段延至 Phase 10 |
| REQ-STORY-010 | Must | 06 | 提供时间顺序、质量排序、贪心、LLM 直接方案、约束优化和事件图约束方法对照。状态：`PARTIAL`，6 个非外部模型基线已运行；LLM 直接方案因无授权模型/密钥明确为 `NOT_RUN` |

## 10. M08 非破坏式编辑（DeltaEdit）

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-EDIT-001 | Must | 10 | Android 使用 Media3 提供基于 canonical 时间线契约的真实预览。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-002 | Must | 10 | 视频、原声、字幕等轨道可独立展示和编辑，不覆盖原始素材。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-003 | Must | 10 | 支持镜头裁剪、替换、删除、插入、顺序调整和时长调整。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-004 | Must | 10 | 支持原声开关/音量、字幕文本/时间、基础转场和画幅/填充参数的版本化编辑。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-005 | Must | 10 | 支持素材来源、源区间、内容、顺序、输出位置、字幕、音频和转场等细粒度锁定。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-006 | Must | 10 | 支持撤销、恢复和只追加版本；旧版本仍可查看，提交新版本采用乐观并发控制。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-007 | Must | 10 | 自然语言修改先解析目标、动作和范围，再计算依赖影响集和最小重规划范围。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-008 | Must | 10 | 锁定验证比较源素材、源区间、内容、顺序、输出位置、音频、字幕和转场，不得只比较 clip ID。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-009 | Must | 10 | 局部修改导致后续时段变化时，报告并仅在允许范围内自动平移；无法满足时返回冲突。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-010 | Must | 10 | 编辑距离包含新增、删除、替换、顺序/输出位置/音字幕/转场联动；按非目标变化→总编辑代价→柔性偏好的字典序优化，并进入自动测试与实验。状态：`NOT_IMPLEMENTED` |
| REQ-EDIT-011 | Should | 10 | 未经用户确认不得解除锁定、越出目标范围或采用全量重生成作为局部修改降级。状态：`NOT_IMPLEMENTED` |

## 11. M09 视频渲染与导出

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-RENDER-001 | Must | 02/11 | Worker 可按 canonical 时间线真实裁剪、拼接、合成音频/字幕/基础转场并输出 MP4。状态：`PARTIAL`，Phase 07.1 含叠化/调色/推拉/标题/音乐，负责人视觉复验待完成 |
| REQ-RENDER-002 | Must | 11 | 支持横屏 16:9 与竖屏 9:16；裁剪/缩放/填充策略显式且可在预览中核对。状态：`PARTIAL`，Phase 07 已真实输出横竖 720p |
| REQ-RENDER-003 | Must | 11 | 至少输出 1080p、720p、480p 可选档位，编码为 H.264、像素格式 yuv420p、AAC 音频。状态：`PARTIAL`，Phase 07 仅 LANDSCAPE_720/PORTRAIT_720 |
| REQ-RENDER-004 | Must | 11 | 渲染任务持久化进度、输入时间线版本、参数、日志摘要、取消和重试状态。状态：`PARTIAL`，Phase 07.1 已有算法/音乐/渲染身份、失败 Render 幂等恢复和阶段耗时 |
| REQ-RENDER-005 | Must | 11 | 取消后在检查点终止 FFmpeg 子进程并清理暂存文件；服务重启可恢复或重试未完成任务。状态：`PARTIAL`，Phase 07 已测取消和 TaskService 实例重建，未做真实进程强杀 |
| REQ-RENDER-006 | Must | 11 | 输出完成后使用 FFprobe 检查容器、流、时长、可解码性和文件哈希；失败文件不得标记成功。状态：`IMPLEMENTED_PHASE_07_1_ENGINEERING`，并含黑场/冻结/响度质量检查 |
| REQ-RENDER-007 | Must | 11 | Android 可下载、保存和通过系统 Intent 分享成片；分享权限和来源说明可配置。状态：`NOT_IMPLEMENTED` |
| REQ-RENDER-008 | Should | 11 | 服务端准确预览与 Android 即时近似预览必须标注差异；两者共享同一时间基、源区间和轨道契约。状态：`NOT_IMPLEMENTED` |

## 12. M10 工程与开源支撑

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-ENG-001 | Must | 01 | Monorepo 模块、锁文件、配置和自动化测试可复现启动；真实 MySQL 连接而非 SQLite 替身。状态：`NOT_IMPLEMENTED` |
| REQ-ENG-002 | Must | 01—14 | Git 历史、迁移、CI、代码审查及阶段变更清单可追溯。状态：`NOT_IMPLEMENTED` |
| REQ-ENG-003 | Must | 03—13 | 评测工具冻结数据、参数、随机种子、硬件和指标；结果可从原始记录复算。状态：`NOT_IMPLEMENTED` |
| REQ-ENG-004 | Should | 12 | 提供 API、数据库、任务、CPU、内存、失败和错误码监测；日志脱敏。状态：`NOT_IMPLEMENTED` |
| REQ-ENG-005 | Must | 12 | 备份恢复、任务租约/心跳、幂等、失败重试、孤立文件清理和事务边界经过集成测试。状态：`NOT_IMPLEMENTED` |
| REQ-ENG-006 | Must | 14 | Docker/Compose 或等效可复现部署、API 文档、算法文档和贡献指南齐备。状态：`NOT_IMPLEMENTED` |
| REQ-ENG-007 | Must | 14 | 第三方代码、FFmpeg 构建、模型权重、数据与素材许可清单完成审查后才决定 LICENSE 和公开发布。状态：`NOT_IMPLEMENTED` |

## 13. 隐私与安全需求

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-PRIVACY-001 | Must | 08 | 项目级权限隔离覆盖数据库查询、媒体对象读取、缩略图、特征和下载 URL。状态：`NOT_IMPLEMENTED` |
| REQ-PRIVACY-002 | Must | 08 | 素材共享、外部模型处理、地理信息和生成说明分别取得明确同意。状态：`NOT_IMPLEMENTED` |
| REQ-PRIVACY-003 | Must | 08/12 | 撤回授权后停止新处理与渲染，使派生缓存失效，保留最小审计；不承诺删除他人已下载副本。状态：`NOT_IMPLEMENTED` |
| REQ-PRIVACY-004 | Must | 01/12 | 上传与媒体处理防路径遍历、命令注入、格式欺骗、过大文件、SSRF 和资源耗尽。状态：`NOT_IMPLEMENTED` |
| REQ-PRIVACY-005 | Must | 01/12 | 密钥从环境/Secret Manager 注入，日志和错误响应不含 Token、密码或私人媒体内容。状态：`NOT_IMPLEMENTED` |
| REQ-PRIVACY-006 | Won't | 长期 | 不将未经授权的人脸身份识别作为功能前提。当前范围明确排除。 |

## 14. 性能、可用性与容量需求

| ID | 优先级 | 阶段 | 需求与验收 |
| --- | --- | --- | --- |
| REQ-PERF-002 | Must | 12 | 任务队列在 Worker 崩溃后无永久丢失；租约过期任务可安全重领，重复执行不产生错误重复提交。状态：`NOT_IMPLEMENTED` |
| REQ-PERF-003 | Must | 12 | 项目与任务关键查询有索引和分页；大数据量导出不一次性载入全部记录。状态：`NOT_IMPLEMENTED` |
| REQ-PERF-004 | Should | 12 | 以真实硬件、素材规模和并发报告处理耗时、内存与 CPU；Phase 00 不设虚构 SLO。状态：`NOT_IMPLEMENTED` |

## 15. Won't 范围（Phase 00—14）

以下内容明确不进入竞赛主产品范围：

| ID | 内容 | 原因 |
| --- | --- | --- |
| REQ-SCOPE-001 | 文生视频模型或纯生成视频 | 偏离真实共同经历素材与可追溯编辑 |
| REQ-SCOPE-002 | 专业影视级视觉特效、三维重建 | 研发成本和算力超出核心验证 |
| REQ-SCOPE-003 | 实时多机位直播 | 与异步影像创作闭环不同 |
| REQ-SCOPE-004 | 短视频信息流、关注/评论/推荐社交 | 不属于本次共同创作核心 |
| REQ-SCOPE-005 | 支付、订阅、商业化运营 | 未验证且增加合规成本 |
| REQ-SCOPE-006 | 人脸身份库与未授权生物识别 | 隐私风险且非必要 |

## 16. 跨需求质量约束

- 所有素材、算法结果和时间线必须有项目归属与来源。
- 所有自动结果必须可拒绝、可修正或可降级。
- 精确同步状态不得由事件相似度冒充。
- 大模型不可直接产生未经验证的最终时间线。
- 自动剪辑结果必须通过硬约束验证后才能预览/渲染。
- 原始媒体只读；编辑是引用与版本的组合。
- 任何失败都必须保留可操作错误、原因和重试/取消路径。
- 统计指标、模型置信度和用户确认状态必须分开命名。
