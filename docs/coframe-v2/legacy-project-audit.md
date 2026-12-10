# 原 CoFrame 项目审计

更新日期：2026-12-09

## 1. 保护结论

R00.1 没有执行 `reset`、`clean`、`stash`、强制推送、数据库清空或历史验收覆盖。旧项目仍有大量尚未提交的 Phase 03-07.1 源码、迁移、测试、证据和文档，全部保留在原工作树。

审计起点：

```text
repository: C:\Users\wangiii\Desktop\coframe
branch: main
HEAD: 3666415631fa69bd3626950915fa22d86ab11859
remote: https://github.com/sjhoaidjaoi/coframe.git
git status at R00.1 inspection: 46 tracked modifications, 40 untracked entries
```

untracked entry 数量按 Git 顶层目录折叠计数，不代表文件总数。R00.1 新增内容写入 `docs/coframe-v2/`、`scripts/r00_1/` 和 Git 忽略的 `.tools/r00.1/`；同时在唯一缺陷登记表中追加 R00.1 问题并更新汇总。旧源码、迁移、测试和已归档历史报告未被改写。

## 2. 旧项目当前事实

| 项目 | 审计结果 |
| --- | --- |
| Python | 独立 `.venv` 为 Python 3.12；系统 Python 为 3.14 |
| Web | FastAPI、Pydantic、SQLAlchemy、Alembic |
| MySQL | MySQL80 服务正在运行；测试库 Alembic 为 `0011_phase070 (head)` |
| Worker | MySQL 持久任务、租约、心跳、恢复、重试和取消已存在 |
| FFmpeg | `.tools/ffmpeg/9.1/bin`，FFmpeg/FFprobe 9.1 |
| Android | Kotlin、Compose、CameraX、Media3 工程存在 |
| 时间线 | `coframe.story-timeline/v3` 和可执行 `StoryRenderPlan/v1` |
| 算法 | CoShot、CoKey、CoQuality、CoAudio、CoSense、CoAlign、EventGraph、StoryOpt 均有实际实现和分阶段证据 |
| DeltaEdit | 仍是后续正式实现范围 |

旧项目阶段状态必须继续以状态 JSON 和门禁文档为准：

- Phase 00、01、02 整体、03.0、04、05、03.1/03.2/03.3/03.4/03.5/03.6/03.7 的相关组件均有分阶段 PASS 或范围性结论。
- Phase 03.1.2.4 和 Phase 03.1 总体仍保留受控范围限制。
- Phase 07.1 为 `OWNER_REVIEW_REQUIRED`，负责人视觉结论尚未通过。
- Phase 08 在旧路线中未获授权。

R00.1 不撤销这些历史结论，也不把旧路线未经授权推进为下一阶段。

机器生成的验收文件索引覆盖 36 个状态 JSON 和 88 份阶段报告，共提取 774 个状态/授权字段，见 [legacy-acceptance-inventory.json](evidence/legacy-acceptance-inventory.json)。

## 3. 可复用成果

### 3.1 媒体与渲染

- 真实媒体魔数、FFprobe、SHA-256、暂存和原子提交。
- 本地 `media_scope`、原始/代理/缩略图/特征/成片分离。
- 精确裁剪、转子/SAR/FIT、CFR 帧网格、H.264/AAC MP4 和 Range 预览。
- StoryRender 的硬切、叠化、淡黑、调色、文字、字幕、音乐和音画完整性检查。

### 3.2 数据与任务

- MySQL 8.x、Alembic 单向迁移和显式事务。
- TaskService/Worker、幂等、租约、恢复、取消和进度。
- 项目素材授权、撤回和派生引用复核。

### 3.3 算法

- CoShot 和 CoKey 可继续提供镜头边界、代表性关键帧。
- CoQuality 可提供技术画质、冻结/黑场等风险证据。
- CoAudio 可提供局部音频证据和音画关联辅助。
- CoSense 可提供授权范围内的结构化主体/语义证据。
- CoAlign、EventGraph、StoryOpt 可继续作为智能导演与叙事决策后端，不降级为 UI 占位。

### 3.4 测试素材

可继续内部使用的真实/受控素材包括：

- H.264、HEVC、MP4、MOV、横屏、竖屏、旋转、CFR/VFR、SDR、HDR 和安全拒绝样例；
- 17 个授权公开来源及受控衍生件；
- 38,059 帧质量实验数据、2,936 个质量窗口和 536 个质量关键帧；
- 多部 720p 自动成片和 R00.1 使用的 5 个真实视频输入。

授权不明素材不得读取。公开或合成衍生件不能冒充团队自采、原生设备、自然多人事件或人工真值。

## 4. R00.1 旧项目回归

| 检查 | 结果 |
| --- | --- |
| StoryOpt/EventGraph 定向测试 | `59 passed` |
| Ruff | PASS |
| 文档契约 | PASS，200 份 Markdown、118 个永久需求 ID、0 断链 |
| Alembic current | `0011_phase070 (head)` |
| 统一缺陷登记 | 137 项，P0=0，CLOSED=81，非关闭=56 |

完整历史全仓回归未在 R00.1 重跑；原 Phase 07.1 的 670 passed/1 skipped 与 MySQL 证据仍保留，但不能替代本次针对转型的审计。

## 5. 转型判断

继续从零研发全部基础剪辑器不符合当前产品目标。旧项目的强项应保留为“媒体与智能决策后端”；成熟工作台优先从 FreeCut 演进。后续不得同时把旧 HTML 自动剪辑页和 FreeCut 工作台维护成两套正式编辑器。
