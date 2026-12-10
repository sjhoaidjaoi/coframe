# 同幕 CoFrame 项目交接说明

> **历史交接快照。** 本文正文保留旧 Phase 06 时期的迁移信息，不再是当前状态入口。
> 新 Agent 必须从 [AGENTS.md](AGENTS.md) 和
> [docs/agent/CURRENT_STATE.md](docs/agent/CURRENT_STATE.md) 开始；R00.1-R1 当前状态见
> [R00.1-R1 状态](docs/coframe-v2/acceptance/R00.1-R1-status.json)。

更新时间：2026-12-08（Asia/Shanghai）

仓库：`<CoFrame 仓库根目录>`
用途：供更换开发平台后的新模型、开发者或负责人直接恢复上下文。

---

## 0. 先读这一段

当前不是完整商业产品，也不能直接开发 Phase 07。

```text
PHASE_05_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_06_STATUS=OWNER_REVIEW_REQUIRED
PHASE_07_AUTHORIZATION=NOT_GRANTED
```
最高优先级交接风险：

1. **不要只 clone Git 历史。** 当前 `main` 最后一个提交是
   `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，时间 2026-12-03；
   Phase 03–06 的大量源码、迁移、测试、文档和证据仍在工作树中。
2. 当前 `git status --short` 有：

   ```text
   39 modified entries
   335 untracked entries（本次检查时；新增本文后至少 336）
   374 total entries
   ```

   其中“目录”在 Git 状态中按一个 entry 计数，不代表只有 335 个文件。
3. 迁移平台必须复制**整个工作目录**，包括修改过的 tracked 文件和全部
   untracked 文件，不能只复制提交历史或只复制若干目录。
4. `.env`、`.env.test`、数据库密码、测试媒体、模型和本机工具必须以安全方式
   单独迁移，不能放进公开压缩包或聊天记录。
5. 未获负责人明确授权，不得开始 Phase 07，也不得把 Phase 06 写成正式 `PASS`。

---

## 1. 项目是什么

同幕 CoFrame 是面向多人共同经历的跨设备影像理解、事件组织、个性化叙事和
非破坏式创作系统。

当前冻结场景：

- 朋友旅行；
- 校园活动；
- 朋友聚会。

核心理念是“让共同经历成为共同创作”，不生成不存在的生活，不以替换专业
剪辑软件为目标。

项目必须能够处理真实用户拍摄素材，完成：

- 多设备素材组织；
- 创作意图理解；
- 事件图与多视角语义关系；
- 镜头选择、叙事排序和时长控制；
- 可编辑、可验证的时间线；
- 真实视频预览和 MP4 导出。

---

## 2. 当前阶段与状态

### 2.1 权威状态

新模型必须先读取：

1. [AGENTS.md](AGENTS.md)
2. [当前交接文档](PROJECT-HANDOFF.md)
3. [Phase 06 状态](docs/acceptance/phase-06-status.json)
4. [Phase 06 工程报告](docs/acceptance/phase-06-report.md)
5. [Phase 07 启动门禁](docs/acceptance/phase-07-next-stage-gate.md)
6. [统一缺陷与技术债务登记表](docs/acceptance/phase-03-1-2-4-deferred-issues.json)

状态文档优先于聊天记忆和历史阶段说明。

### 2.2 当前工程结果

| 项目 | 当前值 |
| --- | --- |
| Phase 05 | `PASS_WITH_APPROVED_SCOPE` |
| EventGraph | `coframe.eventgraph/v0.1.1` |
| EventGraph 结果契约 | `coframe.eventgraph-result/v2`，保留 v1 |
| Phase 06 | `OWNER_REVIEW_REQUIRED` |
| StoryOpt | `coframe.storyopt/v0.1` |
| Timeline | `coframe.story-timeline/v1` |
| MySQL migration | `0010_phase060 (head)` |
| Phase 07 | `NOT_GRANTED` |

### 2.3 真实工程闭环

已用三个授权公开工程衍生素材完成：

```text
多模态分析
→ CoAlign
→ EventGraph/v2
→ StoryOpt
→ 结构化时间线
→ MySQL 持久化
→ 六个只读 API
→ 720p H.264/AAC 实际预览
→ 授权撤回后失效
```

实际结果：

- StoryOpt：`FEASIBLE`；
- 时间线：6 个片段，18.65 秒，`VALID`；
- 预览：1280×720，612 帧，20.4 秒；
- 预览验证：`FULLY_VALIDATED`；
- 预览 SHA-256：
  `fd188fed6bfb0ce18c9a8ef093379ea15c893e59acd715e6983b46e6384e7a0f`；
- 撤回 Event-A 视觉授权后，EventGraph 与 StoryOpt API 均返回 404。

结构化时间线的 18.65 秒与硬切预览的 20.4 秒不同：结构化时间线合法扣除了
计划中的相邻转场重叠；当前 Phase 02 预览不支持非零转场，因此采用硬切源区间，
不是时间线计算错误。

---

## 3. 阶段进度

不要把“某组件工程闭环完成”误写成“完整产品阶段全部完成”。

| 阶段 | 当前结论 | 说明 |
| --- | --- | --- |
| Phase 00 | PASS | 需求、架构、算法和赛事基线；不是产品完成 |
| Phase 01 | PASS | Python/MySQL/Worker/Android 基础骨架 |
| Phase 02 | PASS | 媒体导入、派生、裁剪、拼接、基础 MP4 和 Worker |
| Phase 03.0 | PASS | 算法研究、设计与评测基线 |
| Phase 03.1.2.4 / Phase 03.1 总体 | PARTIAL | 仍有自然数据、人工真值和设备范围问题 |
| Phase 03.2–03.7 | 分组件完成并进入负责人范围审查 | 不要用单一状态覆盖各子阶段限制 |
| Phase 04 CoAlign | PASS_WITH_APPROVED_SCOPE | 保留自然多设备精度缺口 |
| Phase 05 EventGraph v0.1.1 | PASS_WITH_APPROVED_SCOPE | 七类入场问题修复并有回归证据 |
| Phase 06 StoryOpt v0.1 | OWNER_REVIEW_REQUIRED | 等待负责人审查 |
| Phase 07 | NOT_GRANTED | 禁止自动开始 |

---

## 4. 已实现的核心系统

### 4.1 四项正式算法边界

四项算法必须保持独立 Python 包，可脱离 FastAPI、SQLAlchemy 和真实数据库测试：

- CoAlign：跨设备时间对齐；
- EventGraph：多视角语义事件图；
- StoryOpt：创作意图驱动的叙事优化；
- DeltaEdit：后续非破坏式局部编辑。

当前 CoAlign、EventGraph、StoryOpt 有实际实现并被产品链路调用。DeltaEdit 仍属
后续阶段。

### 4.2 EventGraph v0.1.1

已修复：

- 同源不同时间片段误判重复；
- 重复组单链传递；
- 增量更新保留旧事件；
- CoAlign 有效源支持范围外推；
- 整素材音频/语义证据错误继承到局部片段；
- 缺少 StoryOpt 候选契约；
- 评测器在失败时返回满分；
- 发布事务未重验全部依赖。

关键源码：

- `algorithms/src/eventgraph/contracts.py`
- `algorithms/src/eventgraph/core.py`
- `backend/src/coframe_backend/eventgraph/pipeline.py`
- `backend/src/coframe_backend/eventgraph/repository.py`
- `backend/src/coframe_backend/eventgraph/service.py`

注意：`EventGraph.incremental_update` 当前是明确的安全全量重建回退，不是已证明
等价的局部增量算法。性能优化不能牺牲正确性。

### 4.3 StoryOpt v0.1

已实现：

- 中英文规则意图解析；
- 目标时长、画幅、风格、叙事模式、重点/排除内容；
- 原声、音乐、字幕、转场和滤镜偏好；
- 冲突、澄清问题和模型不可用降级；
- EventGraph/v2 候选到各种合法裁剪；
- 授权、时长、必须事件和排除条件预检；
- 事件级 Beam Search；
- 目标时长方向约束的边际补足；
- 事件覆盖、多视角、重复抑制、质量、相关度和节奏目标；
- 显式事件先后约束与顺序环拒绝；
- 结构化时间线；
- 独立验证器；
- 基线与消融；
- 硬切源音频预览适配。

关键源码：

- `algorithms/src/storyopt/contracts.py`
- `algorithms/src/storyopt/intent.py`
- `algorithms/src/storyopt/candidates.py`
- `algorithms/src/storyopt/core.py`
- `algorithms/src/storyopt/validation.py`
- `algorithms/src/storyopt/baselines.py`
- `algorithms/src/storyopt/evaluation.py`
- `algorithms/src/storyopt/render_preview.py`
- `backend/src/coframe_backend/storyopt/pipeline.py`
- `backend/src/coframe_backend/storyopt/repository.py`
- `backend/src/coframe_backend/storyopt/api.py`
- `backend/src/coframe_backend/db/storyopt_models.py`

StoryOpt 是启发式近似，不证明全局最优。结果必须保持：

```text
objective_scope=HEURISTIC_APPROXIMATION
model_scope=REDUCED
optimality_proven=false
```

### 4.4 TaskService、MySQL 与 API

继续使用唯一正式主数据库 MySQL 8.x 和现有 TaskService/Worker，不得创建第二套
任务系统。

StoryOpt 新增：

- `STORY_OPT` TaskInput；
- `STORY_OPT` / `STORY_OPT_PUBLICATION` Worker 阶段；
- `storyopt_runs`；
- `storyopt_dependencies`；
- `storyopt_timeline_clips`；
- Migration `0010_phase060`；
- loopback-only API：
  - `/api/v1/storyopt/tasks`
  - `/runs/{id}`
  - `/timeline`
  - `/clips`
  - `/reasons`
  - `/unmet`
  - `/visualization`

发布事务会重新验证 EventGraph、CoAlign、FeatureBundle、特征版本、字幕、音乐、
媒体源和授权。授权撤回会同步使 StoryOpt 结果失效。

---

## 5. 关键数据与契约

服务端业务时间使用 UTC `DATETIME(6)`。

时间线 canonical 时间：

- 有符号 64 位微秒；
- 左闭右开；
- 源媒体保留有理数 time base；
- 只有直接相邻转场才扣减重叠。

不要破坏的契约：

- EventGraph v1 保持可读；
- 新 EventGraph 输出使用 v2 候选；
- `StoryTimeline/v1` 是共享时间线；
- Android Media3 和 FFmpeg 必须消费同一时间基、裁剪区间和轨道语义；
- 用户硬约束失败时不得静默放宽；
- 未经校准的相似度不得命名为 `confidence`。

---

## 6. 已验证证据

### 6.1 自动化测试

最终证据：

- 全仓非 MySQL：`654 passed, 1 skipped, 0 failed`；
- MySQL/Worker/API：`2 passed, 0 failed`；
- Ruff：PASS；
- mypy strict：225 个源码文件 PASS；
- Alembic：`0010_phase060 (head)`，schema drift 为 0；
- 文档检查：118 个永久需求 ID 和追踪矩阵完整，断链 0。

1 个 skip 是既有受控媒体访问限制，不能写成 PASS。

原始与脱敏 JUnit：

- `docs/acceptance/evidence/phase-06/full-nonmysql.junit.xml`
- `docs/acceptance/evidence/phase-06/full-nonmysql.junit.redacted.junit.xml`
- `docs/acceptance/evidence/phase-06/phase05-phase06-mysql.junit.xml`
- `docs/acceptance/evidence/phase-06/phase05-phase06-mysql.junit.redacted.junit.xml`

### 6.2 真实和受控证据

- [Phase 05 入场修复](docs/acceptance/phase-05-entry-repair-r1.md)
- [Phase 06 工程报告](docs/acceptance/phase-06-report.md)
- [真实结构化时间线](docs/acceptance/evidence/phase-06/real-timeline.json)
- [预览渲染验证](docs/acceptance/evidence/phase-06/preview-render.json)
- [15 个 StoryOpt 场景、基线和消融](docs/acceptance/evidence/phase-06/storyopt-experiments.json)
- [实际诊断 HTML](docs/acceptance/evidence/phase-06/storyopt-diagnostic.html)

### 6.3 公共审查包

```text
.tools/phase-06-storyopt/Phase-06-StoryOpt-review.zip
members: 75
status: OWNER_REVIEW_REQUIRED
```

最终 SHA-256 以同目录 `.zip.sha256` 和
[归档清单](docs/acceptance/phase-06-archive-release.json)为准。

如果修改任何交付源码或文档，旧 ZIP 和 SHA-256 会过期，必须重新运行：

```powershell
.venv\Scripts\python.exe scripts/package_phase06_acceptance.py
```

公共包不包含原始视频、MP4、私人转写、密钥或本机用户路径。

---

## 7. 统一缺陷登记

正式入口只有一个：

`docs/acceptance/phase-03-1-2-4-deferred-issues.json`

截至交接：

```text
issues=109
P0=0
CLOSED=61
nonclosed=48
```

非关闭项包括负责人已延期事项、Phase 13 用户/自然真值、Phase 07/11 正式效果
渲染、Phase 09 Android 产品页和 Phase 12 优化。

任何新缺陷都必须追加或更新该表，不得另建平行登记表。只有真实修复和回归证据
才可标记 `CLOSED`。

---

## 8. 已知限制与未验证事项

不得把以下内容写成已完成：

- 真实用户满意度；
- 独立人工叙事质量；
- 自然多人多设备 EventGraph 准确率；
- LLM 直接生成时间线的正式基线；
- 商业音乐库；
- 音乐、字幕、滤镜和非零转场的正式渲染；
- Android StoryOpt 产品页面；
- Phase 10 完整非破坏式编辑和固定片段；
- 低收入/低配设备最终性能认证；
- Project/成员正式权限体系。

Phase 06 的预览只验证：

- 硬切；
- 已验证源区间；
- 实际源音频流；
- 输出画幅和编码；
- 时间线可被现有渲染模块消费。

---

## 9. 新平台迁移清单

### 9.1 必须迁移

完整复制工作目录，包含：

- `.git`
- 全部 tracked 修改
- 全部 untracked 源码、迁移、测试、脚本、文档和验收证据
- `pyproject.toml`、`uv.lock`
- `backend/alembic.ini`
- `infra/toolchains/ffmpeg.lock.json`

至少抽查以下当前未跟踪核心目录已经存在：

- `algorithms/src/coalign/`
- `algorithms/src/eventgraph/`
- `algorithms/src/storyopt/`
- `algorithms/src/coshot/`、`cokey/`、`coquality/`、`coaudio/`、`cosense/`
- `backend/src/coframe_backend/alignment/`
- `backend/src/coframe_backend/analysis/`
- `backend/src/coframe_backend/eventgraph/`
- `backend/src/coframe_backend/storyopt/`
- `backend/migrations/versions/0006_*` 到 `0010_*`
- `docs/acceptance/evidence/`
- `tests/` 与 `backend/tests/`

### 9.2 安全单独迁移

- `.env`
- `.env.test`
- 数据库账号和密码
- `.tools/ffmpeg/9.1`
- `.tools/phase-03-5-cosense/models`
- 已授权的数据集与媒体
- `.tools/phase-06-storyopt/Phase-06-StoryOpt-review.zip`

不要把这些内容放进公开仓库、Issue、聊天或无访问控制的云盘。

### 9.3 不要直接迁移

- `.venv/`：跨操作系统或 Python 架构不可复用；应在新平台重建；
- 临时 pytest 目录；
- 本机缓存；
- 未授权的原始媒体到公共区域。

### 9.4 迁移后首先检查

```powershell
git status --short --branch
.venv\Scripts\python.exe -m pytest -q tests/test_storyopt.py tests/test_eventgraph.py tests/test_eventgraph_metrics.py backend/tests/test_storyopt_contracts.py backend/tests/test_eventgraph_contracts.py
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
```

如果 `.venv` 不存在，按 `docs/development/local-setup.md` 和
`scripts/setup_backend.ps1` 重建，不应复制旧虚拟环境。

---

## 10. 常用验证命令

以下示例按当前 Windows 工作区给出。迁移到 Linux/macOS 时，把
`.venv\Scripts\python.exe` 改为 `.venv/bin/python`，并用 shell 对应的环境变量
语法；不要复制 Windows `.exe` 虚拟环境或 FFmpeg 二进制到其他操作系统。

### 10.1 Ruff

```powershell
.venv\Scripts\python.exe -m ruff check backend/src algorithms/src contracts/src evaluation/src backend/tests tests
```

### 10.2 mypy strict

```powershell
.venv\Scripts\python.exe -m mypy backend/src algorithms/src contracts/src evaluation/src --strict
```

### 10.3 全仓非 MySQL

当前 Windows 环境的系统临时目录曾出现权限问题，因此使用工作区 basetemp：

```powershell
.venv\Scripts\python.exe -m pytest -q -m "not mysql" --basetemp .tools/pytest-handoff-01
```

Linux/macOS 等价：

```bash
.venv/bin/python -m pytest -q -m "not mysql" --basetemp .tools/pytest-handoff-01
```

不要复用已存在的 basetemp；换一个新目录名。

### 10.4 MySQL

不要显示密码：

```powershell
$env:COFRAME_ENV_FILE='.env.test'
$env:COFRAME_RUN_MYSQL_TESTS='1'
.venv\Scripts\python.exe -m pytest -q backend/tests/test_phase050_mysql.py backend/tests/test_phase060_mysql.py --basetemp .tools/pytest-handoff-mysql-01
```

Linux/macOS 环境变量等价：

```bash
COFRAME_ENV_FILE=.env.test COFRAME_RUN_MYSQL_TESTS=1 \
  .venv/bin/python -m pytest -q \
  backend/tests/test_phase050_mysql.py \
  backend/tests/test_phase060_mysql.py \
  --basetemp .tools/pytest-handoff-mysql-01
```

### 10.5 Alembic

```powershell
$env:COFRAME_ENV_FILE='.env.test'
.venv\Scripts\python.exe -m alembic -c backend/alembic.ini current
.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check
```

### 10.6 文档

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check_docs.ps1
```

---

## 11. 架构与阶段纪律

必须继续保持：

- Android：Kotlin + Compose + CameraX + Media3；
- 后端：Python 3.12、FastAPI、SQLAlchemy、Alembic、Pydantic；
- 模块化单体；
- MySQL 8.x 是唯一正式服务端主数据库；
- 耗时媒体任务由独立 Worker 执行；
- FFmpeg/FFprobe 以参数数组调用，禁止 shell 字符串；
- 原始、代理、关键帧、特征二进制、成片独立存储；
- 算法包不得读取数据库、FastAPI 配置或用户文件路径；
- 外部模型必须可替换，未经授权不得上传私人媒体、音频、转写或视觉嵌入；
- 用户硬约束、授权和隐私优先于软目标。

阶段纪律：

- 上一阶段未通过正式验收，不进入下一阶段；
- 不得自动开始 Phase 07；
- 不得把 `NOT_RUN` / `PARTIAL` / 跳过写成 `PASS`；
- 不得删除困难测试、降低标准或隐藏失败记录；
- 不得伪造测试、截图、引用、性能或用户反馈；
- 每个新阶段先读取统一缺陷登记并纳入未关闭项。

---

## 12. 不要执行

未经负责人明确要求：

- 不 commit；
- 不 push；
- 不 reset；
- 不 clean；
- 不 stash；
- 不改写 Git 历史；
- 不清空开发数据库；
- 不删除历史验收归档；
- 不上传原始媒体、转写、密钥或 `.env`；
- 不启动 Phase 07；
- 不把 StoryOpt 启发式称为全局最优；
- 不把硬切预览称为完整音乐/字幕/转场渲染。

---

## 13. 下一模型建议启动流程

### 13.1 第一步：只读确认

1. 阅读本文件。
2. 阅读 `AGENTS.md`。
3. 阅读 Phase 06 状态、报告和 Phase 07 门禁。
4. 检查统一缺陷登记中当前阶段相关项。
5. 执行 `git status --short --branch`。
6. 确认 39 个 modified / 335 个 untracked entry 是否已完整迁移。
7. 检查 `.env`、MySQL、FFmpeg 和模型是否可用，但不要在输出中显示密码。

### 13.2 第二步：报告当前事实

新模型首先应向用户确认：

```text
当前 Phase 06 = OWNER_REVIEW_REQUIRED
Phase 07 = NOT_GRANTED
下一步默认等待负责人审查，不自动开发新阶段
```

### 13.3 第三步：根据用户意图行动

- 若用户要求“继续当前问题/修复审查意见”：
  - 先复现真实问题；
  - 再改代码和测试；
  - 更新统一缺陷登记；
  - 重跑相关和全仓回归；
  - 重新生成 JUnit、证据和 Phase 06 ZIP。
- 若用户明确书面授权 Phase 07：
  - 先更新阶段状态和门禁记录；
  - 明确 Phase 07 支持的效果、预览和 MP4 验收标准；
  - 只实现 Phase 07 范围。
- 若没有新授权：
  - 只做 Phase 06 审查支持、文档、复现或问题修复；
  - 不开始 Phase 07。

### 13.4 可直接发给新模型的启动提示

```text
请先读取仓库根目录 PROJECT-HANDOFF.md、AGENTS.md、
docs/acceptance/phase-06-status.json、
docs/acceptance/phase-06-report.md、
docs/acceptance/phase-07-next-stage-gate.md 和
docs/acceptance/phase-03-1-2-4-deferred-issues.json。

当前 Phase 06 为 OWNER_REVIEW_REQUIRED，Phase 07 为 NOT_GRANTED。
不要自动启动 Phase 07，不要 commit/push/reset/clean/stash。
先检查工作树是否完整迁移，再根据我的最新指令继续。
```

