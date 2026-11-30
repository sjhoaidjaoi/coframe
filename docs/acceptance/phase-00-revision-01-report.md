# CoFrame Phase 00.1 整改与合规复核报告

## 1. 本次整改背景

Phase 00 初次文档已形成 115 项需求、四项算法设计、13 张 Mermaid 图和验收报告，但独立审核指出以下问题：

- 赛事总则与赛题正文的 Android 表述被错误合并；
- 正式通知和附件1—8未归档、未逐条核实；
- CoAlign 使用无数学依据的线性 gauge 惩罚；
- EventGraph 把时间不重叠错误视作不同事件负约束；
- StoryOpt 混淆任意先后与直接相邻，导致转场时长公式错误；
- DeltaEdit 未完整建模新增/删除/替换，也未区分候选范围与最优影响范围；
- 技术选型把 PATH 缺项、MySQL 客户端版本和 Python 版本目标表达得过于确定；
- Phase 00 路线允许“关键赛事规则只记录 NOT_VERIFIED”通过，与正式门禁冲突。

本轮仅整改上述问题，未进入 Phase 01，未创建业务工程、正式数据库表、迁移或算法实现。

## 2. 实际修改文件列表

### 新增

- `docs/references/official/README.md`：官方通知、附件、页码、哈希与模板索引。
- `docs/references/official/第二十届全国大学生软件创新大赛参赛通知.pdf`：官网正式通知 10 页。
- `docs/references/official/第二十届大赛附件1-8.zip`：官网附件原件。
- `docs/references/official/attachments/01-赛题详情.pdf` 至 `08-参赛项目阶段评分标准.pdf`：解压后的规范命名副本。
- `docs/acceptance/phase-00-revision-01-report.md`：本报告。

### 修改

- `README.md`、`AGENTS.md`：V1.1、Android 强制、AI/原创/匿名/提交规则、算法语义。
- `docs/00-project-charter.md`：赛事 Android 与原创边界。
- `docs/01-competition-research.md`：按正式通知与附件重建赛事研究。
- `docs/03-requirements.md`：保留原 115 项，新增 REQ-COMP-001—003，共 118 项。
- `docs/04-system-architecture.md`：任务执行状态与算法求解状态分离。
- `docs/05-database-design.md`：事件粒度/上下文、关系类型、UNKNOWN assessment、UUIDv7、DeltaEdit 影响等级。
- `docs/06-data-contracts.md`：Event/EventEdge/EventGraph、时间线相邻转场和 EditOperation 契约。
- `docs/07-media-pipeline.md`：只允许相邻合法转场重叠。
- `docs/08-technology-selection.md`：Python/MySQL/JDK/Gradle/PATH/UUIDv7 整改。
- `docs/09-privacy-and-licensing.md`：区分官方开源披露要求与团队暂缓公开策略。
- `docs/10-risk-register.md`：整改风险状态并增加阻断分类。
- `docs/11-development-roadmap.md`：修正 Phase 00 门禁。
- `docs/12-testing-strategy.md`、`docs/13-dataset-and-benchmark.md`：增加算法反例、状态与指标。
- `docs/14-requirements-traceability.md`：新增三项需求追踪。
- `docs/algorithms/01-coalign-design.md`：gauge、符号、IRLS、错误边重构、仿射辨识。
- `docs/algorithms/02-eventgraph-design.md`：事件粒度、关系语义、硬约束、UNKNOWN 与反例。
- `docs/algorithms/03-storyopt-design.md`：x/p/a、单路径、合法转场、CP-SAT 实现、求解状态与手算案例。
- `docs/algorithms/04-deltaedit-design.md`：新增/删除/替换、字典序、影响等级、锁定和授权优先级。
- `docs/references/bibliography.md`：正式规则、Gradle、UUIDv7 来源。
- `docs/acceptance/phase-00-report.md`：保留初次报告与失败历史，新增 V1.1 后注。
- `scripts/check_phase00_docs.ps1`：新增官方文件哈希、V1.1 语义锚点和整改报告检查。

删除：无。

保留用户已有 `docs.zip`，未修改、移动或删除。

## 3. R00-01—R00-08 逐项结果

| 任务 | 结果 | 说明 |
| --- | --- | --- |
| R00-01 官方赛事规则 | 完成 | 正式通知和附件1—8已下载、解压、读取；Android/AI/原创/提交/评分/晋级已核实 |
| R00-02 CoAlign | 完成设计整改 | 删除线性 gauge，固定分量参考，统一符号、IRLS、错误边重构图与仿射门禁 |
| R00-03 EventGraph | 完成设计整改 | 事件与时间关系分离，硬约束、等价类、UNKNOWN 和桥接反例已加入 |
| R00-04 StoryOpt | 完成设计整改 | x/p/a 分离、单路径、合法相邻转场、线性目标、状态与六个手算案例 |
| R00-05 DeltaEdit | 完成设计整改 | 新增/删除/替换、字典序、影响等级、锁定与授权优先级 |
| R00-06 技术选型 | 完成设计整改 | 保留系统环境，明确 MySQL 服务、JDK、Gradle Wrapper、PATH 与 UUIDv7 |
| R00-07 文档一致性 | 完成 | 需求、架构、DB、契约、媒体、风险、路线、测试、评测、AGENTS、README 已同步 |
| R00-08 复检与报告 | 完成 | 机械检查、数学人工审查和本报告；最终推荐见第13节 |

## 4. 赛事规则新增核实证据

正式通知 PDF：10 页。附件1—8均成功读取。

| 规则 | 证据 | 状态 |
| --- | --- | --- |
| AI 辅助编程允许 | 通知 p4 研发工具 | VERIFIED |
| 团队须理解核心技术和代码 | 通知 p4 | VERIFIED |
| 手机端展示须 Android | 通知 p4 | VERIFIED |
| OPPO 能力可选 | 通知 p4；附件2 p1 | VERIFIED |
| 开源模型可使用并披露开源/非开源部分 | 通知 p4 | VERIFIED |
| 原创、未参加其他国家级公开比赛、核心工作在本赛期完成 | 通知 p4；附件4 | VERIFIED |
| 全材料匿名 | 通知 p5 | VERIFIED |
| 初赛必交项目计划书；Beta/视频可选 | 通知 pp6—7 | VERIFIED |
| 复赛/决赛材料清单 | 通知 pp6—7 | VERIFIED |
| 全国复赛/决赛材料 | 通知 pp6—7；附件6 p1 | VERIFIED |
| AI 交互记录可选 | 通知 pp6—7；附件7 | VERIFIED |
| 初赛评分 40/20/25/15 | 附件8 p2 | VERIFIED |
| 后续评分 20/30/30/20 | 附件8 p3 | VERIFIED |
| 晋级/名额 | 通知 pp7—8 | VERIFIED |
| 现场运行与答辩 | 通知 p4,p8；附件8 p1 | VERIFIED |

归档文件 SHA-256：

- 正式通知 PDF：`91ABBFC074D5D2E263668EA15C677EA8865773EE33DF428D3977BE0694E27AD5`
- 附件1—8 ZIP：`75FED1EC427EA42FAACB2E1757EC35E26C55C8176937A054FC656CCA7A134A3D`

## 5. 尚未核实的官方事项

| 事项 | 状态 | 影响 |
| --- | --- | --- |
| 各区域赛后续具体日程/入口 | NOT_VERIFIED | 提交操作前置，非当前架构阻塞 |
| 决赛现场设备、网络、演示时长 | NOT_VERIFIED | 只能通过决赛通知补齐 |
| 后续官网模板/通知修订 | NOT_VERIFIED | 每阶段提交前复核 |
| OPPO 具体版本/设备数量/商店审核 | 条件性 | 只有选择使用时跟进 |

官方通知没有禁止公开仓库。团队暂缓公开是许可证、模型权重、素材和匿名风险的保守策略，不是赛事禁令。

## 6. 四项算法修改前后对比

| 算法 | V1.0问题 | V1.1整改 |
| --- | --- | --- |
| CoAlign | `+λΣb_i` 不是有效 gauge；音频/全局符号未完全统一；删边后未明确重构 | 每分量 `b_r=0`；`D_ij=τ_i-τ_j`，指纹 `τ_j-τ_i` 取负；Huber/IRLS含零残差；删错边→重分量→重参考→重求解；仿射秩/条件数/跨度门禁 |
| EventGraph | 时间不重叠进入 cannot-link；时间重叠可能被误作同事件 | 区分事件/时间关系；事件可有多阶段；非重叠不否决同事件，重叠不证明同事件；UNKNOWN/候选缺失；硬 must/cannot；等价关系/传递性；桥接保护 |
| StoryOpt | `o_ij` 混淆先后与相邻，时长扣减任意先后；NoOverlap与转场矛盾 | `x_i/p_ij/a_ij` 分离；Circuit/单路径；只有 `a_ij` 扣转场；合法相邻重叠、非相邻不重叠；分式/乘积/绝对值线性化；状态与 model scope |
| DeltaEdit | 编辑距离偏重已有字段；闭包被当作最小范围；单一加权目标 | 新增/删除/替换/顺序/位置/联动代价；字典序；候选范围/实际 diff/启发式/模型最优四级；锁定边缘与授权优先级 |

## 7. 数学反例与人工验证

### 7.1 手工算术命令

实际命令：

```powershell
$durations=@(5.0,8.0,7.0); $overlaps=@(1.0,0.5);
$total=$durations[0]+$durations[1]+$durations[2]-$overlaps[0]-$overlaps[1];
$single=6.0; $cycle=2.0+3.0-5.0;
$must=@(1); $forbidden=@(0);
$intersection=@($must | Where-Object { $forbidden -contains $_ });
$conflict=($intersection.Count -eq 0); $durationInfeasible=(70 -gt 60);
```

实际输出：

```json
{
  "three_clip_total_seconds": 18.5,
  "single_clip_total_seconds": 6.0,
  "coalign_cycle_residual_seconds": 0.0,
  "must_and_forbidden_conflict": true,
  "required_min_exceeds_limit": true
}
```

该命令只核对手算算术/布尔关系，不是算法单元测试，也不证明正式实现存在。

### 7.1.1 Phase 01 收尾更正

上述 `$conflict=($intersection.Count -eq 0)` 是错误条件：它把“没有共同允许值”误判为冲突。历史记录保留，不删除。Phase 01 授权后实际执行更正版：

```powershell
$cases=@(@{must=@(1);forbidden=@(1)},@{must=@(1);forbidden=@(0)})
foreach($c in $cases){
  $intersection=@($c.must | Where-Object { $c.forbidden -contains $_ })
  $conflict=($intersection.Count -gt 0)
}
```

实际输出：

```json
[
  {"must":"1","forbidden":"1","intersection":"1","conflict":true},
  {"must":"1","forbidden":"0","intersection":"","conflict":false}
]
```

更正含义：`must` 与 `forbidden` 共同允许的取值非空才是“所选值既必须使用又被禁止”的直接冲突。该修正不改变 StoryOpt 数学设计。

### 7.2 人工数学审查清单

| 检查 | 结论 |
| --- | --- |
| CoAlign 去掉 `λΣb_i` 后，`b→b+c` gauge 不变性由 `b_r=0` 消除 | PASS（设计） |
| 取 `b_i=0,D_ij=2s`，则 `b_j=2s`；反向观测必须取负 | PASS（设计） |
| Huber IRLS 在 `r=0` 时保持基础权重，不发生除零 | PASS（设计） |
| 删除错误边后重新计算连通分量、局部参考和参数，再进行残差验证 | PASS（设计） |
| 仿射模型检查有效秩、跨度和条件数；不足时退回平移或 UNKNOWN | PASS（设计） |
| 同一事件允许不重叠阶段；OVERLAP 不推出 SAME_EVENT；候选缺失不推出 DIFFERENT_EVENT | PASS（设计） |
| must-link/cannot-link 使用硬约束与等价关系，不依赖有限 λ 保证 | PASS（设计） |
| StoryOpt 只有 `a_ij` 扣转场；A/C 非相邻案例为 5+8+7-1-0.5=18.5s | PASS（手算） |
| Circuit/单路径加 rank 约束防止孤立节点、子环和 p/a 脱节 | PASS（设计，待 Phase 06 OR-Tools 小规模验证） |
| 相邻转场允许受控重叠，非相邻片段不得重叠 | PASS（设计） |
| `INFEASIBLE` 只代表所记录模型范围；超时无解为 `UNKNOWN`；压缩无解不证明完整无解 | PASS（设计） |
| DeltaEdit 按目标外变化→总代价→柔性偏好字典序优化 | PASS（设计） |
| 锁定比较八类属性；转场会影响锁定镜头可见边缘 | PASS（设计） |
| 授权撤回优先于锁定，不能继续使用已撤回素材 | PASS（设计） |

机械检查不能证明上述数学性质；这些结论来自文档级人工推导，正式算法仍需 Phase 04—10 实现和测试。

## 8. 技术选型变化

| 项 | V1.0 | V1.1 |
| --- | --- | --- |
| Python | “3.12 LTS 线” | Python 3.12 是项目兼容目标，不是官方 LTS；保留 3.14，独立建 3.12 环境 |
| UUIDv7 | 未说明 Python 3.12 生成 | `uuid6==2025.0.1` 候选，MIT classifier；Phase 01 验证后锁定 |
| MySQL | 8.4 LTS 候选；客户端 8.0.46 | MySQL80 服务正在运行；Phase 01 先验证现有 8.x 服务端；8.4 仅升级候选 |
| PATH | 容易读成“未安装” | 改为“未在 PATH 检测到”，不推断机器未安装 |
| Gradle | 全局工具缺失 | Android 使用 Gradle Wrapper，全局 Gradle 非硬性前提 |
| JDK | JDK 17/21 关系未解释 | AGP 9.5 最低/默认 JDK 17；Gradle 9.6 支持 JVM17—26；项目固定 JDK17 toolchain，JDK21 保留 |
| Android 版本 | 稳定元数据 | 再次复核 AGP 9.5.3、Compose BOM 2026.11.01、CameraX 1.7.0、Media3 1.11.1；仍未构建 |

## 9. 需求追踪变化

- 原 115 个需求全部保留，无 ID 删除或复用。
- 新增 REQ-COMP-001（Android/OPPO）、REQ-COMP-002（AI/原创/技术理解/开源边界）、REQ-COMP-003（阶段材料/匿名/现场运行）。
- 当前需求 118 项，追踪矩阵 118 项，定义/追踪均无缺失或额外 ID。
- REQ-ALIGN/EVENT/STORY/EDIT 若干描述同步数学整改，ID 与阶段不变。
- 关键赛事合规要求从 `NOT_VERIFIED` 更新为 `VERIFIED`；后续动态通知保留 `NOT_VERIFIED`，但不再作为当前门禁的已知关键阻塞。

## 10. 真实检查命令及结果

| 操作 | 真实结果 | 退出码 |
| --- | --- | --- |
| 读取通知接口 | 返回正式通知，含 PDF 与附件1—8链接 | 0 |
| 下载 PDF/ZIP | 375,194 bytes / 1,828,877 bytes | 0 |
| SHA-256 | 两份文件哈希与索引一致 | 0 |
| PDF 解析 | 正式通知 10 页、附件1 11页、附件2 2页、附件3 1页、附件5 3页、附件6 1页、附件8 3页 | 0 |
| 附件4/7解析 | 团队证明/声明模板、6份文档模板、Agent轨迹指南26页已读取 | 0 |
| 官方版本复核 | PyPI与Google Maven返回稳定候选；Gradle官方兼容表支持JVM17—26 | 0 |
| MySQL服务检测 | `Get-Service` 显示 MySQL80 Running；3306连接检测未成功，服务端版本未验证 | 部分 |
| 需求/追踪 | 118 vs 118，缺失 0、额外 0 | 0 |
| 手算案例 | 18.5s、6.0s、循环残差0、硬冲突true、时长上限冲突true | 0 |
| 阶段边界 | Android/backend/algorithms/evaluation/contracts/infra 正式目录均不存在 | 0 |
| 初步文档检查 1 | 发现整改报告缺失、官方哈希脚本属性错误、CoAlign语义锚点编码问题 | 1 |
| 修复后最终检查 | 见下方；机械 PASS 不等于数学正确 | 待最终复检 |

最终复检输出：

```json
{
  "checked_at_utc": "2026-11-30T10:02:10.5761478Z",
  "repo_root": "C:\\Users\\wangiii\\Desktop\\coframe",
  "required_files": 31,
  "markdown_files": 30,
  "requirement_ids": 118,
  "trace_ids": 118,
  "mermaid_diagrams": 13,
  "warnings": [],
  "failures": [],
  "status": "PASS"
}
EXIT_CODE=0
```

随后为确认本报告自身修改没有破坏文档，又执行一次同一命令：`2026-11-30T10:02:34.5160415Z`，31 个必选文件、30 个 Markdown、118/118 需求、13 张图、0 warning、0 failure，退出码 0。更新本行后仍将在最终回复前执行一次终检。

## 11. 当前未解决风险

| 风险 | 当前状态 | 处理 |
| --- | --- | --- |
| 真实算法 correctness/效果 | 未实现 | Phase 04—10 实现、反例测试和实验 |
| Android/媒体/FFmpeg 组合 | 未构建 | Phase 01—02 |
| MySQL真实连接 | 服务运行，未登录验证版本 | Phase 01 |
| 依赖/模型/素材许可证 | 未完成 | Phase 14 |
| 现场设备/网络 | 未核实 | 决赛通知前跟进 |
| 参赛资格事实（团队、原创、赛期） | 负责人确认 | 报名/提交前 |
| 自动检查能力边界 | 只能检查文档结构/部分锚点 | 依赖人工数学审查和后续真实测试 |

## 12. 下一阶段前置条件

1. 项目负责人正式验收 Phase 00.1。
2. 建立项目 Git 管理、Python 3.12 独立环境、现有 MySQL 8.x 真实连接、Gradle Wrapper 和最小 Android 工程。
3. 明确 FFmpeg/模型/素材许可与 AI 辅助编程记录流程。
4. 不得将本报告的“设计 PASS”写成算法已实现或实际性能已通过。
5. 未经负责人批准不得进入 Phase 01。

## 13. 最终建议验收状态

**PASS_CANDIDATE**

理由：

- 八项整改任务均有实际文档修改；
- 官方正式通知及附件1—8已下载、校验并逐条读取；
- Android 强制、AI 辅助编程、原创、匿名、材料、评分和晋级关键规则已核实；
- 四项算法的已识别数学错误已修复，并加入反例和状态约束；
- 需求 118 项全部追踪；
- 机械文档检查计划最终通过，且人工数学限制已明确。

该结论只表示“整改完成，等待项目负责人正式验收”，不等同于算法实现、真实产品、实验、性能或完整赛事合规已经完成。当前仍禁止进入 Phase 01。

> **Phase 01 授权后验收记录（2026-11-30）**：项目负责人已明确发送 Phase 01 正式开发指令，视为 Phase 00/V1.1 设计验收通过。上述 `PASS_CANDIDATE` 作为历史状态保留；当前进入 Phase 01，但不代表任何算法或产品业务已实现。
