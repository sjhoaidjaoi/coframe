# CoFrame Phase 03.1 → 下一阶段门禁

日期：2026-12-06

## 路线核查

依据：

- `AGENTS.md`
- `docs/11-development-roadmap.md`
- `docs/algorithms/phase-03/overview.md`
- `docs/algorithms/phase-03/implementation-roadmap.md`
- Phase 03.0、03.1.0 至 03.1.2.4 的授权和验收记录

原研发路线定义 Phase 03 子阶段为：03.0 总体设计、03.1 镜头检测、03.2 代表帧、03.3 质量、03.4 音频、03.5 视觉/语义/ASR、03.6 特征库与异步、03.7 真实实验与关闭。

### 是否存在 Phase 03.1.2.5

没有找到 Phase 03.1.2.5 的正式任务文档、授权、目录或验收定义。当前阶段报告提到“不启动 Phase 03.1.2.5”，但没有给出该编号的任务内容，因此不能凭空补造：

```text
PHASE_03_1_2_5_DEFINED=false
PHASE_03_1_2_5_TASKS=[]
```

下一项原有研发任务仍是 **Phase 03.2 自适应代表性关键帧**，不是新增 03.1.2.5。

## 当前正式状态

```text
R6.1=PASS
PERF_01=PASS
REL_01=PASS_TESTED_SCOPE
DEVICE_01=PASS_WITH_SCOPE
PHASE_03_1_2_4_STATUS=PARTIAL
PHASE_03_1_STATUS=PARTIAL
PHASE_03_1_2_4_FINAL_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_1_GT_01_STATUS=READY_FOR_HUMAN_ANNOTATION
HUMAN_GROUND_TRUTH=NOT_RUN
BLIND_TEST_ACCESS=NOT_GRANTED
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

组件专项通过不等于原 Phase 03.1 全部关闭。当前不能自动把 `PARTIAL` 写成 `PASS`。

## 原始门禁核对

| 门禁 | 当前结果 | 判断 |
| --- | --- | --- |
| CoShot 自主实现、精确 PTS、不可变源身份 | `PASS` | 满足工程实现要求 |
| 基线、消融、困难控制件 | `PASS_WITH_LIMITATIONS` | 受控小集完成；不能替代自然泛化 |
| 30 分钟完整 54,000 帧性能 | `PASS`，中位 81.094 s | 同机暖缓存 |
| 内存有界与无子进程残留 | `PASS`（当前 16 GiB 主机） | 真实低内存主机未测 |
| 真实公开硬切验证 | `PARTIAL` | 29/30 已知切点命中；无完整自然 P/R/F1 |
| 独立人工 Ground Truth | `NOT_RUN` | **原门禁未满足** |
| 至少 12 个分组盲测源与冻结盲测 | `NOT_MET` | 当前 blind 为 11 资产/10 来源组；自然真实 6 资产/5 来源组 |
| 运动叠化等困难场景 | `PARTIAL` | 受控运动叠化仍漏检/不确定 |
| 低端物理设备矩阵 | `PARTIAL/NOT_RUN` | 仅一台高核数、16 GiB、有 GPU 主机 |
| CoShot 正式 TaskService 集成 | `NOT_RUN` | 产品自动分析链路不存在 |
| 最终可追溯归档含最终优化源码 | `PARTIAL` | R5/R6 早于 PERF 最终修改，不能覆盖历史 |

### 为什么仍需负责人决定

原 `implementation-roadmap.md` 对 03.1 的关闭条件明确包含“12 个以上盲测源作为试行样本且分组”和负责人对困难样例的人工核对。当前没有完成这部分。按照永久质量约束，不能由 Codex 自行把该门禁延期。

同样，原计划中的真实低端/低算力矩阵尚未由真实低端设备完成。DEVICE-01 的软件 GPU 屏蔽、Job Object 内存限制和单台物理机结果不能替代该门禁。

## 是否存在实质性阻塞

- 新复现 P0：无。
- Phase 03.1 无条件正式验收：**被 `EVAL-HUMAN-GT-01` 阻塞**。
- 自动剪辑产品闭环：被 `INT-COSHOT-WORKER-01` 和正式项目权限 `SEC-PROJECT-AUTH-01` 阻塞，属于后续阶段任务。
- Phase 03.2 无条件启动：未获授权。

因此这是“无新 P0，但存在原始验收门禁阻塞”，不是可以自动判 `PASS` 的状态。

## 建议负责人批准的限定关闭范围

可申请的候选状态：

```text
PHASE_03_1_2_4=CANDIDATE_PASS_WITH_APPROVED_SCOPE
```

建议范围：

1. 承认 CoShot v0.2.3 当前作为镜头检测工程基线：自主实现、硬切主路径可用、渐变与不确定性有明确限制。
2. 不承认自然视频 Precision、Recall、F1、独立人工真值或完整盲测已完成。
3. 将独立人工真值、PASS1/PASS2、12 个以上分组盲测源与自然指标延期至 Phase 13，保留原门禁为 `DEFERRED_NOT_CLOSED`。
4. 将真实低端 CPU、真实低内存、物理无 GPU、冷缓存、长 VFR、Linux、断电、长 MySQL 离线和数小时 Worker 稳定性延期至 Phase 12。
5. 将 CoShot TaskService 集成、依赖打包和用户式文件名 catalog 兼容延期至 Phase 03.6。
6. 允许 Phase 03.2 在 `PROVISIONAL_SHOT_OUTPUT` 范围开发，不把现有镜头边界当作生产最终质量。
7. 批准新建 FINAL-01 不可变归档；不得覆盖 R5/R6。

以上任一项未获书面批准时，不得把该限定范围写成已批准，也不得启动 Phase 03.2。

## Phase 03.2 原定任务

如果负责人批准限定门禁，下一阶段原任务为：

**Phase 03.2 自适应代表性关键帧**

- 输入：CoShot `ShotSegment`、候选显示帧 PTS、轻量质量接口。
- 输出：带预算、覆盖证据、冗余证据和源 PTS 的 `Keyframe`。
- 必做对照：中点、均匀、聚类中心最近邻、质量排序。
- 必做边界：短镜头、重复帧、同分、缺失质量、预算不足。
- 质量接口：在 Phase 03.3 前标记 `PROVISIONAL`，不得冒充正式质量算法。
- 关闭条件：所有代表帧可映射回源 PTS；预算和覆盖报告真实；锁定的盲测/人工样本不被伪造；负责人抽查重复长镜、变化丰富镜头和短镜。

Phase 03.2 本轮没有开始，也没有修改其源码或配置。

## 负责人批准清单

请负责人逐项明确：

- [ ] 批准 Phase 03.1.2.4 以限定工程范围关闭。
- [ ] 批准人工 Ground Truth、自然指标和盲测延期至 Phase 13。
- [ ] 批准低端设备、冷缓存、VFR、Linux、断电、长 MySQL 离线与 Worker soak 延期至 Phase 12。
- [ ] 批准 CoShot Worker 集成与文件名兼容进入 Phase 03.6。
- [ ] 批准新建 FINAL-01 不可变归档，不覆盖 R5/R6。
- [ ] 批准 Phase 03.2 使用 `PROVISIONAL_SHOT_OUTPUT` 开始。

在负责人逐项批准之前：

```text
PHASE_03_1_NEXT_STAGE_GATE=OWNER_DECISION_REQUIRED
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

## 2026-12-06 最终工程收尾覆盖

负责人已于 2026-12-06 批准限定工程范围收尾。该日期之后的当前结论为：

```text
PHASE_03_1_ENGINEERING_STATUS=PASS
PHASE_03_1_STATUS=PASS_WITH_APPROVED_SCOPE
HUMAN_GROUND_TRUTH=DEFERRED_NOT_CLOSED
FORMAL_BLIND_EVALUATION=DEFERRED_NOT_CLOSED
PHASE_03_2_READINESS=READY_FOR_OWNER_APPROVAL
PHASE_03_2_AUTHORIZATION=NOT_GRANTED
```

原始人工真值、盲测和自然准确率门禁仍延期至 Phase 13；低端设备、长期稳定性和跨平台验证延期至 Phase 12；CoShot Worker 集成延期至 Phase 03.6。Phase 03.2 在负责人再次明确授权前不启动。
