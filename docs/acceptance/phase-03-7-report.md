# 同幕 CoFrame Phase 03.7 多模态素材分析整体验收报告

2026-12-07，Asia/Shanghai

```text
PHASE_03_6_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_7_AUTHORIZATION=APPROVED
PHASE_03_7_STATUS=OWNER_REVIEW_REQUIRED
PHASE_04_AUTHORIZATION=NOT_GRANTED
```

Phase 03.7 已完成工程范围的多模态素材分析整体验收和 Phase 04 输入基线冻结。
本状态不是最终科研验收、正式盲测、设备认证或 Phase 04 启动授权。

## 1. 实际范围

本阶段没有新增或重新设计基础算法。实际完成：

- Phase 03.6 六类入场修复。
- 五基础算法在正式 Worker、MySQL、对象存储和 API 中的协同验证。
- 统一可信 `FeatureBundle` 读取边界。
- 实际素材的精确时间、帧、关键帧、质量、PCM 和 ASR 往返验证。
- 缓存、授权、对象完整性和并发故障注入。
- 全仓回归、缺陷登记和 Phase 04 门禁。

## 2. 真实视频闭环

测试使用负责人已批准公开工程来源的 5 个受控衍生件，覆盖：

- 城市交通普通有音轨素材。
- 相同画面的不同容器/摘要副本，用于跨素材物理去重。
- 夜景市场复杂画面。
- 无音轨运动素材。
- 校园场景并有独立 `ASR_TRANSCRIPT` 授权。

每个任务实际经过：

1. 授权媒体导入与 SHA-256 身份。
2. 持久任务提交、Worker claim、租约和心跳。
3. CoShot、CoQuality、CoKey、CoAudio、CoSense Visual/Semantic。
4. 校园素材本地 Whisper。
5. 特征版本、精确时间、对象、逻辑引用和 API 发布。
6. 进程结束后的 Repository/API 重读。
7. 缓存命中、重新计算和部分模态不可用。

最新运行证据：
`.tools/phase-03-7-integration/run-6d451929be244a7584744cdcb001f1c0/summary.json`。

| 素材 | 帧 | 镜头 | 质量窗口 | 关键帧 | ASR | 指纹 |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| tirana-primary | 100 | 1 | 8 | 2 | `UNAVAILABLE` | 0 |
| tirana-remux | 100 | 1 | 8 | 2 | 未请求 | 0 |
| bangkok-night | 100 | 2 | 9 | 3 | 未请求 | 0 |
| beach-no-audio | 60 | 1 | 8 | 2 | 未请求 | 0 |
| campus | 120 | 2 | 8 | 2 | `PARTIAL`, 3 段 | 167 |

校园 ASR 结果保留为真实 `PARTIAL`，没有把失败窗口填补为完整文本。

## 3. 时间与身份

流水线在发布前验证：

- CoShot 镜头和 CoQuality 窗口均按精确源帧完整分区。
- 每个镜头起点与精确帧 `relative_time_us` 一致。
- 关键帧真实帧索引属于其镜头；正式质量引用属于对应窗口。
- CoAudio 视频原点、源摘要、流索引和帧索引摘要一致。
- PCM 运行段有序、ID 唯一，允许真实编码/舍入导致的边界重叠。
- ASR 片段必须落在其 `clock_run_id` 的可信区间内。
- 帧索引持久化后重新读取，仍保持 asset、stream、SHA-256、PTS 和相对微秒。
- VFR、非零起始 PTS、负相对时间、EOF 和序列化往返沿用既有精确测试。

比较使用整数微秒和有理数时间基，不使用四舍五入后的毫秒值。

## 4. 可信 FeatureBundle

新增 `coframe.feature-bundle/v1`，提供：

- 素材 ID、摘要、视频流和精确时间范围。
- 原始源帧索引。
- 镜头、关键帧、质量风险和正式质量引用。
- PCM 时钟运行段、有效范围和实际音频指纹。
- HSV/pHash、ORB 关键点/描述子、视觉嵌入和模型身份。
- 场景语义和独立授权 ASR。
- 上游不确定性、特征/算法/schema 版本和授权快照。
- 对象完整性核验记录。

下游用途明确区分：

| 用途 | 可用证据 |
| --- | --- |
| 精确时间匹配 | CoShot、可信 CoAudio |
| 局部视觉匹配 | CoKey、CoSense Visual/ORB |
| 粗粒度场景检索 | CoSense Semantic |
| 质量感知证据 | CoQuality、CoKey |
| 语义事件线索 | CoSense Semantic、ASR |

场景语义相似只作为事件线索，不构成同一事件或同一时刻证明。

API 实测：详情、FeatureBundle、音频指纹和转写均返回 200；响应不含本机绝对
路径。损坏指纹对象在三重校验中失败并以 409 拒绝，未向下游返回假特征。

## 5. 故障与并发

真实 MySQL/Worker 定向故障均通过：

- 对象发布后持久化失败：数据库回滚，无部分运行。
- Worker 重启：失败任务状态和成功任务结果均可重读。
- 取消与发布边界：无运行发布。
- 撤回与发布：发布失去授权并拒绝。
- 同 scope 不同素材共享对象：A 撤回不影响 B。
- 撤回后换清单重新授权：新 grant/version；旧引用保持 invalidated。
- 同缓存键并发：两个任务全部模块引用相同特征版本。
- 临时模型失败：`RETRY_WAIT` 后真实恢复。
- 对象缺失/损坏：明确拒绝。

## 6. 数据库与迁移

- MySQL：8.0.46。
- 当前迁移：`0007_phase037 (head)`。
- `alembic check`：无待生成操作。
- 新增逻辑引用表；特征缓存历史索引改为非唯一并由事务合并。
- 干净数据库可从 `base` 重建到 `0007`。
- 重复缓存键历史存在时，0007 降级在任何 DDL 前明确拒绝，避免半降级。

## 7. 测试结果

| 范围 | 结果 | 原始证据 |
| --- | --- | --- |
| Ruff | 通过 | 退出码 0 |
| mypy strict | 188 个源码文件通过 | 退出码 0 |
| 全仓非 MySQL | 588 通过、1 跳过、0 失败 | `full-nonmysql.junit.xml` |
| Phase 03.6 真实回归 | 1 通过 | `phase036-regression.junit.xml` |
| Phase 03.7 真实闭环 | 1 通过 | `phase037-mysql.junit.xml` |
| 任务队列 + REL-01 | 12 通过 | `history-mysql.junit.xml` |
| 媒体/API MySQL | 19 通过 | `media-mysql.junit.xml` |
| 基础 MySQL | 4 通过 | `base-mysql.junit.xml` |

合计 626 项：625 通过、1 历史跳过、0 失败。跳过项为既有受限控制素材，
不是 Phase 03.7 新结果。

## 8. 保留限制

- 自然同事件多设备对齐/匹配准确率尚未验证。
- 中文及中英混合 ASR 独立 CER、独立语音时间戳真值未完成。
- 物理低端设备、长时间 soak、Linux、断电和长期稳定性延期。
- Android 分析与质量 UI 未实现。
- 完整用户/项目成员权限仍在 Phase 08。
- 最终依赖漏洞、FFmpeg/OpenCV/模型和媒体发行许可仍需专项审查。
- 本阶段没有实现 CoAlign 全局同步或 EventGraph/StoryOpt/DeltaEdit 产品链路。

上述事项均保留在
[统一缺陷登记表](phase-03-1-2-4-deferred-issues.json)，不得因本报告声称完成。

## 9. 结论

Phase 03.7 工程交付达到负责人审查条件，状态保持
`OWNER_REVIEW_REQUIRED`。Phase 04 未获授权，不得自动启动。

