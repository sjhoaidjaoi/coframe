# CoFrame 2.0 研发路线

> **当前 Agent 状态入口：** [docs/agent/ROADMAP.md](../agent/ROADMAP.md) 与
> [CURRENT_STATE.md](../agent/CURRENT_STATE.md)。本文件保留 R00/R01 转型路线。

更新日期：2026-12-09

## 当前状态

```text
R00_1_STATUS=PASS_WITH_APPROVED_SCOPE
R00_1_OWNER_MANUAL_ACCEPTANCE=COMPLETED_BY_OWNER
R00_2_AUTHORIZATION=APPROVED
R00_2_STAGE_STATUS=IN_PROGRESS_NOT_PASS
R00_2_1=DONE
R00_2_2=DONE
R00_2_3=DONE
R00_2_4=DONE（工程范围，待人工验收）
R00_2_5_AUTHORIZATION=NOT_GRANTED
R01_AUTHORIZATION=NOT_GRANTED
PHASE_08_AUTHORIZATION=NOT_GRANTED
```

R00.2.4 完成后停在 R00.2.4，不自动进入 R00.2.5、R01 或 Phase 08。

## R00.1 开源剪辑底座部署、原项目审计与真实剪辑验证

状态：`PASS_WITH_APPROVED_SCOPE`（负责人条件授权，2026-12-09）

已完成：

- 固定 FreeCut commit `5ceeeb388eef5423640b7db157706274bf1b8165` 并隔离部署；
- 安装、构建、开发启动和生产预览；
- 真实素材导入、多轨编辑、保存恢复和横竖屏 MP4；
- 浏览器能力、FFprobe、完整解码和许可证据；
- OpenCut、OpenCut Classic、MakeMyClip 源码预审；
- 八个自主模块边界与统一架构建议；
- 负责人完成真实浏览器操作与四份成片观看，成片可导入剪映；
- 最终复核 11 项，0 阻断问题。

保留延期（未关闭）：

1. `VideoSample` GC 警告；
2. 未复现的 `FONTS_NOT_APPLIED`；
3. 上游既有 lint warnings（443 条，0 新增 key）；
4. 长视频 / 大规模素材 / 复杂工程性能测试；
5. 更广泛设备与播放器兼容性；
6. 正式商业化分发的完整许可证审计；
7. 专业剪辑成片质量对照实验。

## R00.2 授权范围（进行中，阶段未 PASS）

授权来源：负责人 2026-12-09 书面条件授权。范围严格限于 R00.2.1–R00.2.4。

### R00.2.1 源码级融合审计 — DONE

- 审计 FreeCut / MakeMyClip Editor / OpenCut Classic 真实源码。
- 结论：FreeCut 为唯一可写底座，不引入第二套编辑器。
- 识别 4 个上游陷阱 + 1 个 linked 对错位风险。
- 交付：`r002.1-fusion-matrix.md`。

### R00.2.2 统一时间线契约 — DONE

- ADR-014：FreeCut 唯一权威编辑状态；`CoFrameTimeline/v1` 只读投影。
- 微秒 canonical + 有理数帧率；29.97 / 23.976 一小时零漂移。
- 交付：`docs/adr/014-*.md`、`workbench/src/{time,timeline-v1}.mjs`。

### R00.2.3 自主剪辑命令控制层 — DONE

- `EditCommand/v1` / `EditResult/v1`；revision 侧车；幂等；append-only oplog；verify-before-commit。
- 交付：`edit-command-protocol.md`、`workbench/src/{command-schema,state-store,executor,workspace,freecut-bridge}.mjs`。

### R00.2.4 第一批六种真实剪辑工具 — DONE（工程范围）

- `addClip` / `moveClip` / `splitClip` / `trimClip` / `removeClip` / `setVolume`。
- 全部经 `window.freecut.editProject` 驱动真实动作层。
- 真实 UI 可见、可续剪、可撤销重做、可保存刷新重开。
- 两份真实 MP4 均通过 10 项检查（1920×1080 / H.264 High / AAC 48k / 音画差 8ms / 全解码 0 错误）。
- 交付：`workbench/README.md`、`workbench/bin/coframe-edit.mjs`、`scripts/r00_2/`。

### R00.2 阶段结论

`IN_PROGRESS_NOT_PASS`。工程范围 PASS 不等于阶段 PASS，需负责人按 `R00.2-manual-checklist.md` 确认。

## R00.2.5 疑似范围（未授权）

- `addText`、`addTransition`、`setTransform`、`addEffect`；
- 批量编辑 `batchEdit` 与完整事务回滚；
- 质量预检与有依据自动返修；
- 侧车与 project.json 的 reconcile；
- 导出 worker fallback 显式化（`R002-R001-EXPORT-WORKER-MAINTHREAD-FALLBACK-01`）；
- 旧 CoFrame 媒体分析结果接入命令层（CoDirector 语义前置）。

只有负责人明确授权后才可调整范围。

## R01 疑似范围（未授权）

- Project / 素材授权契约；
- FreeCut 工作台读取统一项目；
- 同一 canonical timeline 的浏览器预览与 Python 渲染一致性验证；
- Android 只对接稳定 API。

## 后续主题

- CoDirector/CoEdit/CoSkill/CoStyle/CoAssist/CoReview/CoMemory/CoCollab；
- Android 产品工作台；
- 多人协作与权限（Phase 08）；
- 高级效果、生产渲染、可靠性和真实用户研究；
- 赛事材料、许可证和最终开源策略。

阶段编号只表示技术里程碑，不授权自动推进。
