# 同幕 CoFrame

**面向多素材生活视频的开源 AI 剪辑工作台。**

CoFrame 把旅行、校园活动、朋友聚会和日常 Vlog 的碎片素材，组织成一条**可解释、可编辑、
可人工审核、可局部精修**的时间线：AI 负责素材理解与叙事编排，人负责最终决定。

> **当前状态：产品研发阶段（V0.1 筹备中）。**
> **尚未集成任何真实多模态 AI 模型**，因此当前**不存在 AI 自动专业剪辑能力**，也不存在“输入提示词就自动出成片”的可用版本。
> 已具备的是：可运行的可视化剪辑工作台、结构化命令层（含可信人类权限、owner-HMAC 恢复授权与真实崩溃恢复）、
> 镜头/质量/音频/叙事算法，以及分阶段通过验收的渲染与导出能力。
> 媒体库仪表盘下已有 **5 份 720p 本地功能验收成片**（`media_data/acceptance/HEBTU-Campus-V1/renders/`，
> 负责人 2026-12-12 观看结论 `PASS_WITH_NOTES`），仅用于功能验收，不是产品级画质展示。请勿把规划中的能力当作已完成。
>
> 任何 Agent 接手前必须先读 [AGENTS.md](AGENTS.md)、[docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)、
> [docs/AGENT_HANDOVER.md](docs/AGENT_HANDOVER.md)。

---

## 1. 项目定位

CoFrame（同幕）面向 **5–20 段真实素材、30–90 秒成片** 的生活视频创作：

- 朋友结伴旅行、大学毕业旅行
- 校园活动、社团/班级记录
- 朋友聚会、短途出游
- 日常 Vlog（16:9 与 9:16）

不做文生视频、不做社交平台、不做直播/支付，也不把私人素材在未授权时发给外部模型。

## 2. 核心价值

1. **AI 做初剪，人做决定**：AI 给出方案与理由，用户接受、拒绝、锁定或要求局部修改。
2. **产出可编辑工程，不是一次性 MP4**：AI 的输出是结构化时间线与命令，随时能回到工作台继续改。
3. **复用真实算法，不靠模型编时间戳**：镜头边界、质量、音频、叙事优化由仓库内算法完成。
4. **可撤销、可复核、可解释**：每次 AI 操作是事务，带修订号与操作日志。
5. **专业工作台保留**：基于 FreeCut 的可视化编辑、预览与导出，不是“黑盒生成按钮”。

## 3. 产品使用流程（目标形态）

```text
导入素材 → 自动理解 → 输入创作要求 → AI 生成可编辑时间线
        → 人工审核（接受/拒绝/锁定）→ 自然语言局部修改 / 手动精修
        → 质量复核 → 导出 MP4（16:9 / 9:16）
```

V0.1 的目标范围与验收标准见 [V0.1 产品规格](docs/V0.1_PRODUCT_SPEC.md)。

## 4. 主要功能

### 已具备（有源码与测试证据）

| 能力 | 说明 |
| --- | --- |
| 可视化剪辑工作台 | 时间线、多轨、片段、字幕、转场、预览（基于 FreeCut 固定版） |
| 结构化命令层 | `EditCommand/v1`：8 个单操作 + `batchEdit` 原子批量（上限 200 条，失败整批回滚） |
| 片段锁定（命令层） | `lockItems`/`unlockItems`：item/range 两类锁，冲突返回 `LOCKED_RANGE_CONFLICT` |
| 可信人类权限 | `principal.mjs`：ai\|owner 双通道，owner-grant HMAC + 120 s TTL，owner key 0600 在仓库外；AI 不能伪造 human / force / 锁定覆盖 |
| 原子提交与恢复 | revision CAS、幂等重放、journal、真实子进程崩溃恢复、项目锁 |
| 时间线契约 | `CoFrameTimeline/v1` 只读投影（微秒 + 有理数帧率） |
| 镜头检测 | 自研 coshot / coshot_explain：独立开发集硬切 F1 0.909、渐变区间 F1 0.889 |
| 关键帧与质量 | cokey、coquality：清晰度/曝光/抖动/黑帧/冻结 |
| 音频特征 | coaudio：响度、静音、语音活动、节拍、指纹 |
| 语义与对齐 | cosense（视觉/语音契约）、coalign（跨设备时间对齐） |
| 事件与叙事 | eventgraph、storyopt v0.3.2（约束求解 + 可解释输出） |
| 渲染导出 | FFmpeg 9.1 + 工作台导出，1080p H.264/AAC；本机另有 5 份 720p 本地功能验收成片（负责人 2026-12-12 `PASS_WITH_NOTES`） |
| 测试与评测 | Python/Node/浏览器真实测试；workbench 271/271；镜头评测工具包 |

### 规划中（尚未实现，见路线图）

- 真实 AI 模型接入与产品级 API
- 多模态素材理解的统一落库与工作台展示
- **自主 AI 剪辑引擎**（候选选择 → 叙事规划 → 时间线编译）
- 片段锁定与自然语言局部修改（DeltaEdit）
- 智能质量复核与端到端一键闭环
- 9:16 预设的完整验证

## 5. AI 剪辑能力（设计目标）

AI 不是“提示词直出命令”，而是分层协作：

```text
素材分析（算法）→ 创作意图（规则 + 受约束的 LLM）
→ 镜头决策（质量×相关性×多样性）→ 叙事规划（storyopt）
→ 节奏/音乐/字幕 → 时间线编译 → 命令层执行 → 质量复核 → 人工审核
```

- 大模型负责**理解与创意规划**；时间戳由确定性优化器在帧网格上求解。
- AI 只能通过 `EditCommand/v1` 写工程，不能直接改 FreeCut 内部状态。
- 每个入选镜头给出理由、分数与被拒候选。
- 详细方案：[V0.1 AI 剪辑引擎](docs/V0.1_AI_EDITING_ENGINE.md)

## 6. 人工审核与编辑能力

- 查看 AI 选择的镜头、顺序、理由与被拒候选。
- 整版接受/拒绝，或只接受部分片段。
- **锁定**已确认片段；后续 AI 局部修改不得触碰，冲突返回 `LOCKED_RANGE_CONFLICT`。
- 自然语言局部修改（设计目标）：“把第 2 段换成更亮的”“压到 20 秒”。
- 手动拖拽、裁剪、改字幕、换音乐。
- 撤销/重做、修订历史、操作日志。
- 最终确认后导出；导出后可继续编辑。

> 当前命令层已有 LockSet 与 `LOCKED_RANGE_CONFLICT`（T02），但“锁定 UI + 自然语言局部修改”仍为 **NOT_STARTED**；
> 浏览器人工编辑尚不持有项目锁。

## 7. 当前实际研发状态（2026-12-12）

```text
R00_1_STATUS=PASS_WITH_APPROVED_SCOPE
R00_2_STATUS=PASS_WITH_SCOPE（仅 R00.2.1–R00.2.4 与 R00.2-R1）
R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_5_T01_ENGINEERING=DONE
R00_2_5_T01_OWNER_ACCEPTANCE=PASS_WITH_NOTES（负责人 2026-12-12 观看 4 份视频）
R00_2_5_T02_ENGINEERING=DONE（R1 工程 + R2 恢复权限安全修复）
R00_2_5_T02_OWNER_ACCEPTANCE=PASS_WITH_NOTES（负责人 2026-12-12 观看 5 份视频 + 实际操作工作台）
R00_2_5_T02_R2_RECOVERY_AUTH=DONE（owner HMAC 一次性授权；AI recover/migrate fail-closed）
R00_2_5_T02_R2_WINDOWS_ACL=ASSESSED（LOCAL_TRUSTED_OPERATOR_ONLY，不宣称 OS 级隔离）
R00_2_5_T02_DATASET=DATASET_BLOCKED（5 份原件，0/8 段入库）
R00_2_5_T02_ACCEPTANCE_RENDERS=PASS_WITH_NOTES（5 份 720p 功能验收件，非高清）
R00_2_5_T02_TESTS=PASS（271/271）
R00_2_5_REMAINING_SUBTASKS=NOT_GRANTED
R00_2_5_STAGE_STATUS=IN_PROGRESS_NOT_PASS
MVP_02_AUTHORIZATION=NOT_GRANTED
MAIN_MERGE=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

- **当前门禁**：负责人与 ChatGPT 独立复核 R2 恢复权限修复、271/271 证据与审核包
  `.tools/CoFrame-T02-R2-review-package.zip`；负责人人工验收已归档为 `PASS_WITH_NOTES`（不升级 PASS）。
  素材库仍 `DATASET_BLOCKED`（5 份原件共 389.26 s，均低于 1920×1080，3 份带第三方抖音水印）。
- **MVP-02 及之后阶段均未获授权**，不得开始模型接入或后续里程碑；不得合并 `main`。
- 测试：workbench 全量 **271/271 PASS**（0 skip，exit 0，57921.3843 ms，
  `.tools/r00.2.5-t02-r2/logs/full-suite-20261212-183124.log`）。
- Windows ACL 实测记录：[windows-owner-key-acl.md](docs/coframe-v2/security/windows-owner-key-acl.md)。
- 验收材料：[T01 人工验收指南](docs/coframe-v2/acceptance/R00.2.5-T01-owner-review-guide.md) ·
  [T01 验收报告](docs/coframe-v2/acceptance/R00.2.5-T01-acceptance.md) ·
  [T01 证据索引](docs/coframe-v2/acceptance/R00.2.5-T01-evidence-index.json) ·
  [T02 验收报告](docs/coframe-v2/acceptance/R00.2.5-T02-acceptance.md) ·
  [T02 状态 JSON](docs/coframe-v2/acceptance/R00.2.5-T02-status.json) ·
  [HEBTU-Campus-V1 记录](docs/acceptance/HEBTU-Campus-V1.md)
- 真实状态以 [docs/agent/CURRENT_STATE.md](docs/agent/CURRENT_STATE.md) 和阶段 JSON 为准。

## 8. 技术架构

```text
浏览器工作台（FreeCut 固定 commit）
   ├─ CoFrame 命令层（workbench/，Node 22+）
   │    EditCommand/v1 · 原子提交 · 幂等 · journal · 时间线投影
   └─ 前端编辑/预览/导出（mediabunny + WebCodecs）
后端（Python 3.12）
   ├─ FastAPI 模块化单体 + SQLAlchemy + Alembic + Pydantic
   ├─ MySQL 8.x（唯一正式主数据库）+ 独立 Worker
   └─ 媒体管线：FFmpeg/FFprobe（参数数组调用）
算法层（纯 Python，无 DB/Web 依赖）
   coalign · eventgraph · storyopt · deltaedit
   coshot · cokey · coquality · coaudio · cosense
数据与存储
   原始件只读 · 代理/缩略图/特征/转写/成片独立存储
```

细节：[架构摘要](docs/ARCHITECTURE.md) · [Agent 架构](docs/agent/ARCHITECTURE.md) ·
[时间线契约 ADR](docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md) ·
[命令协议](docs/coframe-v2/edit-command-protocol.md)

## 9. 开源技术来源与致谢

| 项目 | 许可证 | 用途 | 说明 |
| --- | --- | --- | --- |
| [FreeCut](https://github.com/walterlow/freecut) | MIT | 可视化工作台与权威时间线 | 固定 commit `5ceeeb3`，独立部署，未复制源码入库 |
| [FFmpeg](https://ffmpeg.org/) | GPLv3+（本机构建） | 探测/代理/渲染/导出 | 独立进程；`--enable-gpl --enable-version3` |
| [mediabunny](https://github.com/Vanilagy/mediabunny) | MPL-2.0 | 浏览器编解码/导出 | 经 FreeCut 使用 |
| [PySceneDetect](https://github.com/Breakthrough/PySceneDetect) | BSD-3-Clause | 评测基线 | 非产品默认检测器 |

设计参考（Reference Only，未复制代码）：OpenShot（GPL-3.0）、OpenCut、OpenCut Classic、
MakeMyClip Editor、auto-editor。

完整清单与义务：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) ·
[开源采用与致谢](docs/OPEN_SOURCE_ADOPTION.md)

## 10. 后续路线

| 阶段 | 目标 |
| --- | --- |
| MVP-00 | 产品需求、开源治理、当前验收准备 |
| MVP-01 | 原子批量编辑与可靠执行（含锁定校验） |
| MVP-02 | 真实 AI 模型接入与产品 API |
| MVP-03 | 多模态素材理解与分析整合 |
| MVP-04 | 自主 AI 剪辑引擎（编译到可编辑时间线） |
| MVP-05 | 人工审核、自然语言局部修改、手动精修 |
| MVP-06 | 智能质量复核、渲染与端到端闭环 |
| V0.1 | 真实可用原型（12 套素材盲评达标） |
| V0.2 | 成片质量与能力深化 |
| V1.0 | 完整竞赛版本 |

详细路线：[docs/ROADMAP.md](docs/ROADMAP.md) ·
[评测方案](docs/V0.1_EVALUATION_PLAN.md) ·
[算法复用](docs/V0.1_ALGORITHM_REUSE.md)

## 11. 本地运行

**环境**：Windows + PowerShell 5.1/7、Python 3.12、Node.js ≥ 22、MySQL 8.x、Chrome/Edge 113+。

```powershell
# 1) 后端与数据库
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_mysql.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_backend.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_backend.ps1

# 2) FFmpeg（固定 9.1）与自检
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_ffmpeg.ps1

# 3) FreeCut 工作台（首次拉取固定 commit 并构建）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/r00_1/setup_freecut.ps1
cd .tools/freecut-upstream
npm run dev:coframe        # 开发页 http://127.0.0.1:5173
# 或 npm run preview:coframe → http://127.0.0.1:4174

# 4) 命令层（可选，验证编辑能力）
node workbench/bin/coframe-edit.mjs state --workspace <dir> --project <id>
node workbench/bin/coframe-edit.mjs timeline --workspace <dir> --project <id>

# 5) 测试
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_backend_tests.ps1
cd workbench; npm test
```

说明：

- `.tools/` 与媒体文件被 Git 忽略；不上传上游源码、二进制或私人素材。
- **原始视频与导出的 MP4 一律不入 Git**（仅保留 `quality-report.json`、SHA-256 与文字记录）。
- 密码只写入被忽略的 `.env`，不要贴在聊天或命令行参数里。
- 更细的说明见 [workbench/README.md](workbench/README.md)、
  [本地环境](docs/development/local-setup.md)。

## 12. 文档入口

- [V0.1 产品规格](docs/V0.1_PRODUCT_SPEC.md)
- [V0.1 AI 剪辑引擎](docs/V0.1_AI_EDITING_ENGINE.md)
- [V0.1 评测方案](docs/V0.1_EVALUATION_PLAN.md)
- [V0.1 算法复用](docs/V0.1_ALGORITHM_REUSE.md)
- [项目概览](docs/PROJECT_OVERVIEW.md) · [当前状态](docs/PROJECT_STATUS.md) ·
  [功能矩阵](docs/FEATURE_MATRIX.md) · [路线图](docs/ROADMAP.md) ·
  [下一任务](docs/NEXT_TASK.md) · [交接](docs/AGENT_HANDOVER.md)
- [跨 Agent 强制入口](AGENTS.md) · [开发规范](docs/DEVELOPMENT_GUIDELINES.md)

## 13. 许可证

- CoFrame 自身许可证**尚未最终确定**（`pyproject.toml` 标注 pending），
  正式发布前由负责人决定；在此之前不视为可自由再分发。
- FreeCut 原始版权与 MIT 许可证保留（`.tools/freecut-upstream/LICENSE`）。
- FFmpeg 为本机 GPLv3 构建，分发义务见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 任何 GPL 项目（如 OpenShot）仅作设计参考，未经兼容性审查不得复制或合并其代码。
