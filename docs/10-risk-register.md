# 风险登记表 V1.1

## 1. 评级定义

| 等级 | 判定 |
| --- | --- |
| Critical | 可能使方案不成立、产生严重隐私/合规问题或无法参赛；负责人必须决定 |
| High | 可能导致核心验收失败或大量返工，需早期原型/实验 |
| Medium | 可在阶段内通过测试/设计减轻 |
| Low | 局部影响，常规工程控制即可 |

概率/影响使用 `H/M/L`。状态为 `OPEN/MONITORED/MITIGATED/BLOCKED/ACCEPTED/CLOSED`。Phase 00 没有任何已通过的真实算法实验，因此大多数核心风险仍未关闭。

## 2. 风险清单

| ID | 风险 | 模块 | 概率/影响/等级 | 当前证据 | 缓解与降级 | 验证阶段/验收 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| RISK-001 | 官方通知后续修订、赛区日程或决赛现场条件变化 | 赛事/合规 | M/M/Medium | 正式通知与附件1—8已核实；赛区/决赛仍有后续通知 | 每阶段提交前复核官网和赛区通知；版本化归档 | 提交前检查来源与日期 | MONITORED |
| RISK-002 | 跨设备时间同步精度不足 | CoAlign | H/H/High | 只用元数据和相似度会产生错误偏移 | 音频锚点+视觉瞬态+全局鲁棒优化；不足返回 `UNKNOWN/EVENT_ONLY` | Phase 04 真实多机数据，报告 median/P95/覆盖率 | OPEN |
| RISK-003 | 无共同声音时缺乏精确同步证据 | CoAlign | H/H/High | 静默素材缺少音频指纹 | 视觉瞬态、语音/元数据辅助；不能证明时降级事件级 | 专项静音样本；错误接受率/拒绝率 | OPEN |
| RISK-004 | 多视角事件关联失败 | EventGraph | H/H/High | 角度/遮挡/运动差异大 | 多模态证据+时间约束+负样本；保留 UNKNOWN | Phase 05 P/R/F1、错误合并/拆分 | OPEN |
| RISK-005 | 相似画面导致错误聚类 | EventGraph | M/H/High | 同地点不同事件视觉可能相似 | 时间不可兼容即禁止边；人工确认；置信阈值 | 同地点不同事件专项；混淆矩阵 | OPEN |
| RISK-006 | 错误匹配向全局传播 | CoAlign | M/H/High | 鲁棒求解对离群边敏感 | 仅可靠边入图；连通分量；循环冲突；内点/残差拒绝 | 注入错误锚点压力测试；全局误差稳定性 | OPEN |
| RISK-007 | CPU 视频处理速度不足 | 媒体/Worker | H/H/High | 6 个合成文件实际导入总耗时 463—618ms；长视频真实导入未执行 | 代理、关键帧、流式、limit；优先级队列；可分批 | Phase 02.4 真实视频 benchmark；资源上限内完成 | OPEN |
| RISK-008 | 视觉/语音模型过大 | 多模态 | H/M/High | 本机未选定模型 | 轻量模型/传统特征/按需推理；适配器可替换 | Phase 03 模型矩阵；大小/时延/精度记录 | OPEN |
| RISK-009 | 大量素材导致内存不足 | 媒体/算法 | M/H/High | 长视频和候选图可能线性膨胀 | 流式读取、分片向量、候选压缩、分页 | 20—40 分钟/多项目压力测试；内存峰值 | OPEN |
| RISK-010 | 叙事优化求解超时 | StoryOpt | H/H/High | 候选与顺序组合可能爆炸 | 事件级压缩、top-k、CP-SAT 时限、分层优化、可解释降级 | Phase 06 时限/可行性/方案质量对照 | OPEN |
| RISK-011 | 硬约束不可行 | StoryOpt/DeltaEdit | M/H/High | 用户可能要求冲突时长/素材 | 需求预检、不可行报告、用户选择；禁止静默放松 | 不可行样本识别率；明确冲突 UI | OPEN |
| RISK-012 | 自动剪辑叙事不合理 | StoryOpt | H/H/High | 摘要指标不等于故事质量 | 事件图覆盖、叙事规则、用户可控、人工评测 | Phase 06/13 用户采纳和基线比较 | OPEN |
| RISK-013 | Android 预览与成片不一致 | Media3/FFmpeg | H/M/High | 两端渲染实现不同 | 共享 canonical timeline，近似预览标签，样例对比 | Phase 11 关键样例视口/时长/音频核对 | OPEN |
| RISK-014 | 局部修改影响非目标片段 | DeltaEdit | H/H/High | clip ID 相等不代表内容/位置未变 | 依赖闭包、细粒度锁定、多字段 diff、验证器 | Phase 10 锁定保持率/非目标变化率 | OPEN |
| RISK-015 | 手机媒体编码不兼容 | 媒体 | H/M/High | 7 个唯一真实样本完成 H.264/HEVC、严格 CFR/VFR、旋转、长视频与完整解码；MOV/HDR/无音轨/1080p 未覆盖 | 探测+代理+明确支持矩阵+错误提示 | Phase 02.2/02.4 补齐真实矩阵 | OPEN（部分覆盖） |
| RISK-016 | 媒体任务中断/重复执行 | Worker/MySQL | M/H/High | 导入级幂等、并发锁和事务回滚已实现；正式媒体任务租约未实现 | 租约+心跳+幂等+原子提交+孤儿清理 | Phase 02.1 导入通过；Worker 媒体任务仍后移 | MITIGATED（导入） |
| RISK-017 | 上传失败/断点续传错误 | Upload | M/M/Medium | 只有契约设计 | 分片哈希、幂等、过期会话、重试状态 | 网络闪断/服务重启集成测试 | OPEN |
| RISK-018 | 数据库并发/版本冲突 | Backend | M/H/High | 导入并发同内容已完成单对象验证；多成员编辑未实现 | 乐观锁、版本、幂等操作、409 冲突 | Phase 02.1 并发导入 PASS；编辑冲突后续 | MITIGATED（导入） |
| RISK-019 | 外部模型不可用/幻觉 | 适配器/Intent | H/M/High | 无模型基线 | 可替换、规则降级、schema 验证、澄清问题 | 断网/超时/非法输出测试 | OPEN |
| RISK-020 | 模型调用成本过高 | 适配器 | H/M/High | 未使用付费服务 | 本地优先、缓存、按需、预算上限 | 成本/请求计量；无付费 API 仍可运行 | OPEN |
| RISK-021 | 隐私/授权撤回不完整 | 隐私 | M/Critical | 内研授权、参与同意和保留期限已确认；拍摄者授权未逐文件明确；撤回传播未实现 | 授权快照、派生 taint、任务阻断、清理扫描 | Phase 02.1 manifest 排除 PASS；撤回演练后续 | OPEN |
| RISK-022 | 第三方许可冲突 | 开源 | H/H/High | FFmpeg 9.1 GPLv3 构建已记录；模型/数据/最终发行许可未定 | SBOM、NOTICE、构建清单、source offer、法律/负责人审查 | Phase 14 许可证矩阵+决策审批 | OPEN |
| RISK-023 | 功能范围膨胀 | 产品 | H/H/High | 十模块范围极广 | 三层冻结、Must 优先、阶段门禁、Won't 清单 | 每阶段范围评审；无未经批准扩张 | MONITORED |
| RISK-024 | 核心算法与已有研究高度重复 | 创新 | H/H/High | 基础论文已覆盖音频同步/摘要/优化 | 明确差异假设、基线和消融、只报告真实结果 | Phase 04—06/13 论文对比和 reviewer 评审 | OPEN |
| RISK-025 | 数据规模不足/数据泄漏 | 评测 | H/H/High | 当前只有计划，无真实数据集 | 按活动划分、冻结测试、版本化、扩充样本 | Phase 13 独立测试协议；无活动泄漏 | OPEN |
| RISK-026 | 开发环境缺 FFmpeg/Android 工具链 | 工程 | H/M/High | Python/JDK/Android SDK/FFmpeg 均已项目级隔离并实际验证 | 固定目录、锁文件、哈希和能力检查 | Android 构建与 FFmpeg smoke 均通过 | CLOSED |
| RISK-027 | Python 版本不一致（本机 3.14） | 工程 | M/M/Medium | 系统3.14保留；项目已用3.12.16并锁定41包 | 独立 venv、lockfile、CI | 导入/单测/类型检查通过 | MITIGATED |
| RISK-028 | AGP 9.5 工具链组合未构建 | Android | M/M/Medium | AGP9.5.3/Gradle9.6/JDK17/API37.1实际构建成功 | ADR-005记录；真机仍待验证 | assemble/lint/JVM单测通过 | MITIGATED（构建）/OPEN（设备） |
| RISK-029 | 文件系统与数据库提交不一致 | 存储 | M/H/High | 临时写入、原子提交、DB 回滚、只读一致性检查已实现；自动 GC 未实现 | stage→db commit→cleanup；对象状态与哈希扫描 | 数据库故障测试产生可检测 orphan，未删除 | MITIGATED |
| RISK-030 | 日志泄露私人媒体/Token | 安全 | M/Critical | 媒体导入 API 不返回路径；验证错误路径已脱敏；正式集中日志未实现 | 结构化白名单日志、脱敏、secrets 扫描 | Phase 02.1 API/错误测试通过；Phase 12 继续 | OPEN（部分缓解） |
| RISK-031 | 匿名评审信息泄露 | 赛事 | M/H/High | 提交格式未完全核实 | 匿名清单、元数据清理、包扫描、人工复核 | Phase 14 匿名扫描通过 | OPEN |
| RISK-032 | 服务端单卷限制扩展性 | 部署 | M/M/Medium | 本地存储单机/共享卷 | 存储适配器；规模超阈值迁 S3 | Phase 12 并发/多 Worker 压测 | MONITORED |
| RISK-033 | 缺少MySQL管理凭据导致真实数据库初始化阻塞 | MySQL/工程 | H/H/High | 已由负责人安全完成；dev/test账号真实连接 | 保留脱敏初始化/修复脚本；不记录密码 | Phase 01 迁移、21项测试、API/Worker通过 | CLOSED |
| RISK-034 | 无当前运行设备导致本轮自动安装复测不可执行 | Android | H/M/High | Pixel_7 AVD存在但本轮未运行；负责人已提供API 35手动PASS | 保留负责人验收记录；需要时重开模拟器复测 | Phase 01人工证据/Phase 09矩阵 | MITIGATED |
| RISK-035 | Phase 02 缺少项目级 FFprobe 与同版本 FFmpeg | 媒体/部署 | H/H/High | FFmpeg/FFprobe 9.1 同包安装；哈希、能力、smoke 和独立审核 PASS | 锁文件与 PowerShell 5.1 安装/检查脚本 | Phase 02.0 工具链验收 | CLOSED（Windows） |
| RISK-036 | GPLv3 静态 FFmpeg 的发行与编解码器许可 | 许可/媒体 | H/H/High | 构建含 `--enable-gpl --enable-version3 --enable-static --enable-libx264` | 当前仅内部使用；发行前完成 source offer、许可声明与专利审查 | Phase 14 公开发行门禁 | OPEN |
| RISK-037 | Android Studio生成未提交Gradle toolchain配置 | Android/工程 | M/M/Medium | 已备份后移除 Java25 daemon 配置和额外 tooling 配置；JDK17 构建回归通过 | 保持 Wrapper/JDK17 基线；新工具链配置须有 ADR/回归证据 | Phase 02.0 Android 复检 | CLOSED |
| RISK-038 | 真实素材拍摄者授权未逐文件明确 | 隐私/媒体 | H/H/High | 早期拍摄者授权未逐文件提供，正式导入被阻断；负责人随后逐文件确认 9/9，7 个唯一素材完成正式导入与验收 | manifest 三项授权齐备前不读取；历史阻塞证据保留 | Phase 02.1 真实素材门禁 | CLOSED（2026-12-02） |
| RISK-039 | 命令层无法删除过渡，过渡撤销只能依赖 UI Ctrl+Z | R00.2.5-T01 | H/M/Medium | 上游 FreeCut 固定基线**已有** `removeTransition`（`edit-op-support.ts:29`、`edit-ops.ts:199-205,461`）；缺口在 CoFrame 命令层缺 planner，故返回 `UNSUPPORTED_OPERATION`（2026-12-11 更正原“上游无此能力”的记录） | 契约文档与验收记录显式标注；负责人决定是否授权在命令层补齐 planner | 负责人验收时确认边界接受；新实现需命令层测试 | OPEN |
| RISK-040 | 撤销文本后空 overlay 轨残留 | R00.2.5-T01 | M/L/Low | 上游无 removeTrack；撤销 addText 只恢复 item 不删轨 | 记录为已知残留；后续可在 planAddText 复用空 overlay 轨（低风险改动） | T01 验收记录 §4 已知边界；复用实现需回归 | OPEN |

## 3. 阻断分类

| 类别 | 当前问题 | 是否阻塞 Phase 00 设计自检 | 责任/时点 |
| --- | --- | --- | --- |
| 阻塞技术架构 | 未发现关键未知；Android、MySQL、算法边界已确定 | 否 | 如出现架构变化须新 ADR |
| 阻塞参赛资格 | 需负责人实际确认团队人数、原创、赛期工作和证明/声明事实 | 否（设计已明确要求） | 报名/提交前 |
| 阻塞正式提交 | 各赛区具体日程、赛区材料更新、现场网络/设备需后续确认 | 否（已知国家阶段材料） | 提交前复核 |
| 阻塞开源发布 | FFmpeg 构建、模型权重/数据/依赖许可证和匿名风险未完成审查 | 否（本阶段不发布） | Phase 14 |
| 后续验证 | 算法效果、Android/媒体、规模、测试、用户与性能 | 否（Phase 00 不实现） | Phase 01—13 |

Phase 01/02.0 当前执行结论：

- MySQL 阻塞已解除：专用账号、迁移、21 项集成测试、`/ready` 200 与 Worker 心跳均已验证；
- Android 当前自动复测因模拟器未运行而 `NOT_RUN`；负责人已提供 Pixel 7/API 35 的安装、正常通信、错误地址与恢复 PASS 记录，因此不再作为 Phase 01 阻塞。
- Phase 02.0 媒体工具：Windows 项目级 FFmpeg/FFprobe 已固定并通过合成 smoke，但不代表真实手机兼容或公开分发许可通过。
- Phase 02.1 已获负责人开发授权；导入/探测引擎、合成端到端、迁移、API、CLI、并发和一致性测试已完成。
- 完整媒体兼容矩阵仍缺 MOV、确认 HDR、无音轨、1080p/不同分辨率，按 ADR-007 后移至 Phase 02.2/02.4。
- Phase 02.1 当前真实数据阻塞：逐文件拍摄者授权未明确，正式导入器已按 manifest 在文件读取前排除。

## 4. 必须立项验证的风险

这些风险若在对应阶段没有可复现验证，负责人不得批准进入后续阶段：

- RISK-002/003/006：没有真实同步误差和拒绝指标，不得宣称 CoAlign 可用。
- RISK-004/005：没有事件误合并/误拆分分析，不得宣称事件图成立。
- RISK-010/011/012：没有硬约束验证和对照，不得宣称自主叙事优化成立。
- RISK-014：没有锁定与非目标 diff 测试，不得宣称非破坏式局部修改。
- RISK-015/016/029：没有真实媒体和崩溃恢复，核心闭环不成立。
- RISK-021/022/001：未解决隐私、许可或参赛关键规则，不得发布/提交。

## 5. 风险关闭规则

风险关闭必须附：

1. 真实执行的测试/实验命令、环境和退出码；
2. 原始指标/产物位置；
3. 通过阈值与失败样本；
4. 负责人评审记录；
5. 若采用降级方案，明确产品对外限制。

“已设计”“预期有效”不构成风险关闭证据。

## Phase 02.2

Phase 02.2 的本地授权以当前有效 manifest、原件状态及已知截止时间为准。负责人已完成手动功能验收并确认 `PASS`。当前矩阵缺真实 HDR、MOV、无音轨及 1080p。Phase 02.4 前由负责人补齐覆盖。暂无正式多人权限，Media3 真机寻址仍待 Android 阶段。小样本中代理可能大于原件；7 个真实代理总体积低于原件约 30.75%，但这不等于每个代理都更小。

## Phase 02.3

- 真实 H.264/HEVC、CFR/VFR、旋转、横竖屏、三设备拼接、长视频非起始裁剪、720p/1080p 输出和基础音画同步已实测。
- 单次 filtergraph 不提供片段级失败恢复；异步 Worker、取消、租约和分段缓存仍为 Phase 02.4，当前同步渲染不得作为生产任务系统。
- HDR、BT.2020、超过 8 bit 和复杂 Display Matrix 继续拒绝；真实手机 HDR 矩阵未关闭。
- 1080p 测试包含真实 720p 输入升采样，不构成真实 1080p 手机素材覆盖；合成 1080p/MOV 已在自动化集成中验证。
- 完整真实 MOV、无音轨、HDR 和更多设备组合仍保持 `PARTIAL/NOT_COVERED`。Android Media3 与成片显示一致性留待 Android 阶段。
- 当前项目权限仍是本地 media scope，不是正式多人授权；Phase 08 必须接入 Project 权限并迁移。

## Phase 03.1.2.4 FINAL-01 统一缺陷与技术债务入口

从 FINAL-01 开始，已实际发现的实现缺陷、验收证据缺口和有条件延期项统一登记在 [phase-03-1-2-4-deferred-issues.json](acceptance/phase-03-1-2-4-deferred-issues.json)。本风险表继续保存更宏观的项目、算法和赛事风险，不另建第二份实现缺陷表。后续对应阶段启动时必须同时读取该机器登记表，并保留每项的真实证据、负责人授权状态和关闭回执。
