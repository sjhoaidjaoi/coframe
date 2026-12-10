# CoFrame 统一开发规范

更新日期：2026-12-09

本文件是跨 Agent 的开发规范入口。原始 `AGENTS.md` V1.1 完整归档在 `docs/agent/history/`，其中未在本文件重复的历史阶段细节仍可查阅，但当前状态以 `CURRENT_STATE.md` 和阶段状态 JSON 为准。

## 1. 技术栈限制

- Android：Kotlin 原生、Jetpack Compose、CameraX、Media3、Coroutines、Room、WorkManager。
- 后端：Python 3.12、FastAPI、Pydantic、SQLAlchemy、Alembic，模块化单体。
- 正式服务端数据库：MySQL 8.x；禁止用 SQLite、JSON 或内存字典替代。
- 媒体：FFmpeg/FFprobe 按参数数组调用，禁止 shell 字符串和用户任意滤镜/协议。
- 当前转型工作台：FreeCut 固定 commit `5ceeeb388eef5423640b7db157706274bf1b8165`，位于 `.tools/freecut-upstream`。
- 未经 ADR 和负责人批准，不得替换技术栈、拆微服务、引入 Redis/图数据库或第二正式时间线。

## 2. 目录与模块边界

- 后端领域模块位于 `backend/src/coframe_backend/<domain>/`。
- 公共契约位于 `contracts/src/coframe_contracts/`。
- 算法包位于 `algorithms/src/`，不得读取数据库、FastAPI 配置或用户文件路径。
- 迁移位于 `backend/migrations/versions/`；当前 head 为 `0011_phase070`。
- Android 只依赖公共 API 和共享契约，不导入 Python 代码或访问数据库。
- `.tools/` 是 Git 忽略的开发工具、工作区、实验和审核材料，不得当作正式源码提交。
- FreeCut 修改必须限制在明确文件范围；不得把整个上游源码复制进根仓库。

## 3. 代码风格与命名

- Python 使用 Ruff `py312`、line length 100；类型检查目标为 strict mypy。
- Python 标识符、schema、枚举和错误码保持已有风格；禁止裸 `except`。
- TypeScript/React 使用项目现有 lint、format 和分层规则。
- 数据库、JSON、API 和模型字段必须版本化；破坏性变化新增版本和迁移。
- 不进行只为减少 warning 数量的大规模上游重构。

异常处理必须保留失败类别和真实上下文；日志使用结构化字段并脱敏。不得吞掉授权、数据库、媒体和任务错误，也不得用兜底成功响应掩盖失败。

## 4. 数据库规范

- 业务时间使用 UTC `DATETIME(6)`。
- 时间线 canonical 时间使用有符号 64 位微秒，区间左闭右开。
- 源媒体保留有理数 time base 和帧率。
- 原始、代理、缩略图、特征、转写和成片使用独立存储对象。
- 迁移必须单向、可审查、可恢复；禁止生产自动降级或自动删列。
- 项目资源必须按 Project/成员/素材授权校验，不能只依赖不可猜 URL。

## 5. API 与前后端协作

- FastAPI 路由只处理 HTTP 边界，不直接执行 SQL 或 FFmpeg。
- 请求/响应必须有 schema 版本；错误码稳定；幂等任务使用幂等键。
- 任务状态来自持久数据库，不依赖 WebSocket 或客户端内存作为事实来源。
- 浏览器、Android 和 Python 渲染必须消费同一 canonical 时间线和裁剪区间。
- AI 输出必须先成为经过验证的 `EditIntent` / `EditCommand`，不能直接改 Zustand store 或 DOM。

## 6. 安全与隐私

- 不读取授权不明的原始素材。
- 不把私人视频、音频、关键帧、转写或位置发送给外部服务，除非已有明确授权。
- 上传、路径、对象 Key、媒体魔数、FFmpeg 参数必须防注入、遍历和资源耗尽。
- 日志不得记录 Token、密码、完整私人路径、字幕正文或可定位个人的敏感信息。
- 仓库和审核包不得包含 `.env` 实际值、API Key、私钥、数据库密码或签名密钥。

## 7. 测试与验收

- 每项实现必须配套正常、边界、失败和回归测试。
- 只允许使用状态：`PASS`、`FAIL`、`NOT_RUN`、`BLOCKED`、`PENDING_MANUAL`、`DEFERRED`。
- 自动化测试通过不等于阶段验收通过。
- 不得删除失败测试、放宽断言、跳过失败路径或用测试专用转码掩盖产品问题。
- 每次修改按范围执行回归；阶段结束执行完整门禁。
- 测试记录必须包含命令、时间、环境、退出码、数量、失败原因和证据路径。

## 8. Git 与多 Agent 协作

- 默认串行接力，不允许多个 Agent 同时修改同一工作目录。
- 并行工作必须使用独立分支或 Git worktree，并提前划分文件范围。
- 禁止未经授权 commit、push、reset、clean、stash、强推或改写历史。
- 不得覆盖未知未提交修改。
- 当前根仓库和 FreeCut 工作树都有未提交成果，修改前必须重新检查 `git status`。
- 若获授权提交，应按独立任务小粒度提交，并在 `HANDOFF.md` 记录 commit。

## 9. 文档维护

- 静态规范与动态状态分离。
- `CURRENT_STATE.md`、`TASKS.md`、`HANDOFF.md` 是动态检查点，每完成独立子任务即更新。
- `DECISIONS.md` 汇总决策入口；详细 ADR 保留在 `docs/adr/`。
- `TEST_ACCEPTANCE.md` 记录真实测试和验收；历史详细证据保留原处。
- `KNOWN_ISSUES.md` 只做摘要，唯一机器登记仍是 `docs/acceptance/phase-03-1-2-4-deferred-issues.json`。
- 历史交接复制到 `docs/agent/history/`，不得覆盖。
- 发现文档冲突时必须记录，不得擅自选择对进度最有利的版本。

## 10. 阶段与功能保护

- 上一阶段未正式 PASS，不得进入下一阶段。
- 不得降低已有功能完整性或删除页面、按钮、接口和业务流程来简化实现。
- 不得用空实现、假数据、固定结果或 mock 真实业务冒充完成。
- 不得扩张当前任务范围或修改正式需求与验收标准。
- 当前允许的下一步只有负责人验收、缺陷修复或文档维护；R00.2、R01、Phase 08 均未授权。

## 11. 项目特殊要求

- 旧 CoFrame 的 Project/MySQL/Worker/CoAlign/EventGraph/StoryOpt 成果必须保留。
- FreeCut 是转型工作台候选，不得未经验收就替换旧后端或宣布正式产品完成。
- 两套 roadmap 的映射必须等待负责人决定。
- 根仓库和 FreeCut 都可能存在未提交成果，迁移时复制完整工作目录，不只复制 Git 历史。

## 12. 检查点触发条件

出现以下任一情况必须更新动态文档：

- 完成功能模块或独立子任务；
- 修改接口、数据库、算法或时间线；
- 完成或失败一项测试；
- 发现或修复重要缺陷；
- 作出技术决策；
- 遇到阻塞；
- 进入新子阶段或将切换 Agent。

## 13. 禁止行为

- 禁止伪造测试、截图、日志、人工验收和负责人授权。
- 禁止把 `NOT_RUN`、`PARTIAL`、跳过项写成 `PASS`。
- 禁止未授权清理 Git 或删除历史证据。
- 禁止把 `.tools/`、媒体、模型、密钥或 `.env` 上传到公共区域。
- 禁止在当前未验收阶段自动进入下一阶段。

