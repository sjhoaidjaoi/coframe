# CoFrame Phase 02.1 验收报告

## 负责人正式归档 · 2026-12-02

**Phase 02.1 PASS。Phase 02.2 AUTHORIZED。完整真实媒体矩阵 PARTIAL。** 独立审核已检查报告、ZIP、自动化与 API 截图。负责人在端口 18721 的验收域手动查询 7 个 READY、FULLY_VALIDATED 素材；8000 是另一个 scope。Phone A-01（01a23429-384e-7711-80d6-ef8e1fbf486a）详情为 H.264 High、1280×720 → 720×1280、−90°、16.298 秒、490 帧、AAC 48 kHz 双声道、名义 CFR 首部异常、HDR UNKNOWN。视频及音频全解码成功。以下保留 Codex 实际集成结果、历史自动化、候选状态和早期 BLOCKED 记录。

## 2026-12-02 真实素材补充验收

```text
PHASE_02_0_STATUS=PASS
TOOLCHAIN_STATUS=PASS
PHASE_02_1_ENGINEERING_STATUS=PASS
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_1_STATUS=PASS
PHASE_02_2_GATE=AUTHORIZED
REMOTE_CI_STATUS=NOT_RUN
```

负责人已于 2026-12-02 正式验收 Phase 02.1 PASS，并单独授权 Phase 02.2。正式归档提交为 `a69792f`（`Archive Phase 02.1 authorized media import and owner acceptance`）。以下补充结果使用负责人提交的逐文件书面确认和正式导入数据。第 1—19 节继续保留补充验收前的授权阻塞、候选状态、自动化/Codex 集成、失败与修复历史，不能把历史 `BLOCKED` 改写成当时已通过。

### 授权、导入与原件核验

- 逐项确认拍摄者授权 9/9，原有参与者同意和内部使用范围有效。独立生成新 manifest，旧 manifest 和 9/9 `EXCLUDED` 批次保留并核对 SHA-256。限定内部研发、测试及算法验证，禁止公开、外部上传和提交 Git。
- 实测 `duplicate-a-01` ↔ `phone-a-01`、`duplicate-a-02` ↔ `phone-a-02` 的 SHA-256、字节数和授权范围相同。未声明或授权无效的素材在读取前排除。
- 首次正式 CLI 批量运行退出 0，9 个输入产生 7 个 `IMPORTED` 和 2 个 `DUPLICATE`。第二次退出 0，9 个输入均为 `DUPLICATE`，全部复用原素材 ID，物理文件、逻辑素材和对象记录均无新增。逐项原件 SHA-256 和大小在导入前、首次导入后和复跑后均一致。
- 开发库 `coframe_dev` 使用独立真实验收 scope 与配套存储根。MySQL 8.0.46、UTC 会话、7 条逻辑素材、7 条元数据、7 个 `COMMITTED` 存储对象。7 个只读物理文件合计 26,740,303 字节。已有合成 scope 的 6 个对象和文件、6 条素材及 12 条运行记录保持原样。
- MySQL 记录 7 条真实 `COMMITTED`、11 条真实 `DUPLICATE` 和 1 条合成 `FAILED`。正式一致性 CLI 退出 0，缺失、无效、孤立对象均为 0，暂存区为 0 个文件。
- 保留至项目研发及竞赛均结束后 30 天，撤回时立即停止相关素材使用。负责人登记期限、接收撤回并指派本地数据管理员核对和清理项目副本、数据库引用与备份。重复项共享对象时先暂停该内容，再复核剩余授权。详细步骤见 `10-authorization-summary.md`。本轮无到期或撤回事件，清理未实测。

### FastAPI 与媒体兼容性

实际启动回环 FastAPI，`/health`、`/ready`、`/api/v1/media` 和 7 次真实 ID 详情请求全部返回 HTTP 200。`/ready` 实测数据库可用。列表与详情通过契约校验，逐项核对导入记录和源文件 SHA-256。实际响应通过隐私检查，未见绝对路径、私人标签、密钥或物理对象 Key。7 个唯一对象的视频流和各自 AAC 音轨完整解码退出码均为 0，状态均为 `FULLY_VALIDATED`。

| 真实素材 | 编码 | 编码尺寸 → 显示尺寸 | 旋转 | 帧率结构 | AAC |
| --- | --- | --- | ---: | --- | --- |
| `phone-a-01` | H.264 | 1280×720 → 720×1280 | −90° | 名义 CFR，首部异常 | 48 kHz 双声道 |
| `phone-a-02` | H.264 | 1280×720 → 1280×720 | 0° | 名义 CFR，首部异常 | 48 kHz 双声道 |
| `phone-b-01` | H.264 | 1280×720 → 1280×720 | 0° | VFR | 48 kHz 双声道 |
| `phone-b-02` | H.264 | 1280×720 → 720×1280 | −90° | 名义 CFR，首部异常 | 48 kHz 双声道 |
| `phone-c-01` | HEVC | 720×1280 → 720×1280 | 0° | VFR | 44.1 kHz 单声道 |
| `phone-c-02` | HEVC | 1280×720 → 1280×720 | 0° | VFR | 44.1 kHz 双声道 |
| `extra-long` | H.264 | 1280×720 → 1280×720 | 0° | 30 fps 严格 CFR，61.463220 秒 | 44.1 kHz 单声道 |

7 项均为 MP4，名义帧率为 30/1，平均帧率分数见 `06-api-detail.json`。C 组与长样本的 SDR 已确认，A/B 组色彩状态为 `UNKNOWN`。A/B 的原件来源确认继续有效，C 组和长样本的原始文件状态仍为 `UNKNOWN`。真实 MOV、HDR、无音轨和 1080p/更多编码分辨率未覆盖。长视频资源基准、取消、重试、恢复和最终输出兼容性待相应阶段验收。完整矩阵按 ADR-007 保持 `PARTIAL`。

### 损坏样本与工程复检

- 使用既有 65,536 字节合成截断夹具走正式 CLI 和 `MediaImportService`，退出 1，`MEDIA_PROBE_FAILED`。MySQL 新增 1 条 `FAILED` 运行，素材 ID 为空。永久文件、对象、素材及元数据数量一致，临时文件已清理。
- Python 与真实 MySQL 完整回归 89 passed、0 failed、0 skipped、1 warning，退出 0。保留既有 Starlette TestClient/httpx 迁移警告。开发库与测试库均为 `0002_phase021 (head)`，两次 `alembic check` 均退出 0，无 schema 漂移。
- Ruff lint、Mypy strict（36 个源文件）、Windows PowerShell 5.1（17 个脚本）均退出 0。附加 `ruff format --check .` 退出 1，报告 17 个已有文件存在格式差异，本轮仅整理验收材料，格式差异继续登记。Windows PowerShell 直接运行锁定 FFmpeg 单项检查与合成 smoke 均退出 0，smoke 25 条命令、18 项断言。初次经 Python 子进程启动 PowerShell 时无法解析 `Get-FileHash`，失败日志一并保留。
- Android 用既有 Gradle 9.6.0 离线复检，assemble 和 lint 退出 0，JVM 测试任务强制重跑，5 passed、0 failed、0 skipped，退出 0。初次 Wrapper 日志捕获未返回，已关闭并记录。Android 真机和远程 CI 本轮未复跑。

### 本地验收材料与 Git

- 项目报告更新为本文件。逐文件授权清单、复核脚本、本轮脱敏证据及 README 保存在 Git 忽略的 `.tools/` 下，证据目录为 `.tools/phase-02-1-acceptance/`。素材副本保存于配套存储根。证据索引包含来源、生成命令、退出码及手动复核入口。
- 与 `640ec13` 对比，118 项正式需求 ID 完整保留。Phase 02.1 归档提交为 `a69792f`；本地分支 `main`，无远程、无推送。Phase 02.1 已正式 `PASS`，Phase 02.2 已获单独授权；第 19 节之后保留的是归档前历史快照。

## 1. 补充验收前的建议状态

```text
PHASE_02_0_STATUS=PASS
TOOLCHAIN_STATUS=PASS
PHASE_02_1_ENGINEERING_STATUS=PASS
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=BLOCKED
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_1_STATUS=BLOCKED
PHASE_02_2_GATE=BLOCKED
REMOTE_CI_STATUS=NOT_RUN
```

Phase 02.1 的导入、探测、验证、存储、MySQL、API、CLI 和一致性工程链路已经实现并通过真实执行。合成素材端到端导入成功。

真实素材正式导入仍被授权门禁阻塞：项目负责人已确认内部研发/测试授权、参与者同意、三设备映射和保留期限，但拍摄者授权尚未逐文件明确。正式 CLI 对当前 9 个 manifest 条目全部在读取文件内容前排除。因此不能把 Phase 02.1 标为 `PASS_CANDIDATE`，也不能启动 Phase 02.2。

## 2. Phase 02.0 正式归档

项目负责人发送 Phase 02.1 正式研发指令，正式确认：

- Phase 02.0 PASS；
- 授权进入 Phase 02.1；
- 接受新增长视频实际为 1280×720，不要求重新采集。

授权和保留期限：

- 内部研发、测试和算法验证：AUTHORIZED；
- 参与者内部测试同意：GRANTED；
- 拍摄者授权：逐文件尚未明确，未知项必须排除；
- 保留：项目研发及竞赛结束后 30 天，或授权撤回时提前停止；
- 公开展示：未授权；
- 外部服务上传：禁止；
- Git 提交：禁止；
- 公开数据集分发：未经单独授权禁止。

Phase 02.0 的历史只读审计记录继续保留，但不自动构成 Phase 02.1 正式导入授权。

## 3. 实际实现范围

本阶段仅实现媒体导入与探测：

- 授权 manifest 解析和逐文件门禁；
- 本地受限媒体 scope；
- 流式复制和 SHA-256；
- 临时文件、fsync、内容寻址最终对象；
- 大小、配额、最低磁盘空间和复杂度限制；
- 锁定 FFprobe/FFmpeg 的安全子进程执行；
- 超时、输出上限和进程树清理；
- FFprobe 结构化元数据；
- Rotation、Display Matrix、CFR/VFR、HDR 状态；
- 视频和所有现有音频完整解码；
- MySQL 物理对象、逻辑素材、元数据和导入运行记录；
- 幂等重复导入、并发导入锁和事务失败处理；
- CLI 和本机只读 API；
- 数据库/文件系统只读一致性检查。

未实现：缩略图、代理、裁剪、拼接、MP4 导出、HTTP 上传、Worker 媒体任务、正式多人权限、HDR 转 SDR、自动 orphan 清理及四项核心算法。

## 4. 模块边界

| 模块 | 文件 | 职责 |
| --- | --- | --- |
| Runner | `backend/src/coframe_backend/media/runner.py` | 固定工具、参数数组、超时、输出限制、进程树清理 |
| Storage | `backend/src/coframe_backend/media/storage.py` | 源文件验证、流式复制、哈希、临时文件、原子提交、配额 |
| Probe | `backend/src/coframe_backend/media/probe.py` | FFprobe JSON 解析、流选择、时间/旋转/CFR/VFR/HDR |
| Validation | `backend/src/coframe_backend/media/validation.py` | 视频及音频全量解码 |
| Service | `backend/src/coframe_backend/media/service.py` | 授权、状态机、并发锁、文件/DB 编排和补偿 |
| Repository | `backend/src/coframe_backend/media/repository.py` | scope、asset、object、metadata、run、查询和一致性 |
| Manifest | `backend/src/coframe_backend/media/manifest.py` | 授权 manifest 与读取前排除 |
| API | `backend/src/coframe_backend/media/api.py` | 本机只读列表与详情 |
| CLI | `backend/src/coframe_backend/media/cli.py` | 授权批量/单条导入、查询、一致性检查 |
| Contracts | `contracts/src/coframe_contracts/media.py`、`time.py` | 版本化探测/API 契约和精确时间转换 |

本地 scope 与正式 Project 权限的分离决策见 [ADR-008](../adr/008-local-media-scope-and-import-consistency.md)。

## 5. 数据库

新增 Alembic：

```text
0002_phase021 (head)
down_revision=0001_phase01
```

新增表：

- `media_scopes`
- `storage_objects`
- `media_assets`
- `media_metadata`
- `media_import_runs`

关键约束：

- UUID 使用 `BINARY(16)`；
- SHA-256 使用 `BINARY(32)`；
- 物理对象唯一 `(scope_id, object_key)` 和 `(scope_id, sha256, kind)`；
- 逻辑素材唯一 `(scope_id, sha256, kind)`；
- scope、storage object、asset、metadata 外键完整；
- 素材状态、验证状态和导入状态有 CHECK；
- JSON 只保存探测和验证快照，不保存视频 BLOB；
- `media_import_runs` 保存 `STARTED/STAGED/PROBED/VALIDATED/COMMITTED/DUPLICATE/FAILED/EXCLUDED`。

验证：

- `coframe_dev`：`0002_phase021 (head)`；
- `coframe_test`：`0002_phase021 (head)`；
- `alembic check`：dev/test 均 `No new upgrade operations detected.`；
- 测试库验证 upgrade → downgrade → upgrade；
- 开发库只执行向前 upgrade，未执行破坏性 downgrade。

## 6. 文件与数据库一致性

导入顺序：

1. 检查 manifest 授权；
2. 校验源文件为普通本地文件，不是 symlink/reparse point；
3. 在同一存储域 advisory lock 下检查容量；
4. 流式复制到 `temp/` 并计算 SHA-256；
5. FFprobe；
6. 视频和所有现有音频全量解码；
7. 硬链接原子创建内容寻址对象；
8. MySQL 单事务写 storage object、asset、metadata；
9. 完成 import run。

失败处理：

- 探测或解码失败清理本项目 temp；
- 数据库提交失败不删除可能被其他请求使用的最终文件；
- 一致性检查报告 orphan 和缺失对象，本轮不自动删除；
- 已有同 scope/SHA-256 文件只保留一份；
- 同一存储根使用 MySQL advisory lock 防止跨请求容量绕过。

## 7. 时间与探测规则

- time_base、PTS、DTS 保持整数；
- 转换到微秒使用 half-away-from-zero 一次舍入；
- 非法 time_base、非有限值、int64 溢出显式失败；
- 负 DTS 不被判为损坏；
- 普通视频选择第一个非 attached-pic 流；
- MP4/MOV 依据容器 brand，不信任扩展名；
- CFR/VFR 依据实际 frame PTS；
- 仅开头异常时标记 `CFR_NOMINAL_WITH_STARTUP_ANOMALY`；
- 采样上限触发时 `UNKNOWN`，不冒充完整 CFR；
- HDR 仅由 transfer/primaries 等证据判断，缺失为 UNKNOWN。

详见[媒体时间模型](../development/media-time-model.md)和[媒体探测指南](../development/media-probe-guide.md)。

## 8. API 与 CLI

只读 API：

- `GET /api/v1/media?limit=1..100&offset=0..1000000`
- `GET /api/v1/media/{media_id}`

安全边界：

- 只接受回环客户端；
- production 环境禁用；
- 无 HTTP 上传或任意服务器路径入口；
- 不返回绝对路径、对象 Key、原始私人标签或下载地址。

CLI：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 import-batch --media-root "<root>" --manifest "<manifest>" --output "<result>"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 import --media-root "<root>" --manifest "<manifest>" --asset-id "<id>"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 list --limit 20
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 show --media-id "<uuid>"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\import_media.ps1 check-consistency
```

## 9. 合成素材端到端结果

使用明确标注 `SYNTHETIC` 的 6 个文件：

- MP4/H.264/AAC 720p CFR；
- MP4/H.264/AAC 1080p CFR；
- MP4/H.264 无音轨；
- MOV/H.264/AAC；
- MP4/H.264 VFR；
- MP4/H.264 带 90° Display Matrix。

开发库导入：

- 首次：6 `IMPORTED`；
- 重复：6 `DUPLICATE`；
- 最终逻辑素材：6；
- 物理 storage objects：6；
- 物理文件：6；
- 存储占用：4,143,995 bytes；
- 重复执行未新增永久文件，避免再次占用同一 4,143,995 bytes；
- import runs：6 COMMITTED + 6 DUPLICATE；
- 一致性：`consistent=true`，无缺失、无效或 orphan 对象。

被测元数据示例：

- 1080p 合成文件：1920×1080、H.264、CFR、`FULLY_VALIDATED`；
- MOV 合成文件：MOV 容器、H.264、AAC；
- 无音轨文件：`audio_stream_count=0`；
- VFR 合成文件：实际帧间隔变化，cadence=VFR；
- 旋转合成文件：编码 640×360、显示 360×640、rotation=90°。

该结果只证明正式导入引擎，不是真实手机素材兼容结论。

## 10. 真实素材授权门禁

使用包含 9 个物理文件的本地 manifest 执行正式 CLI：

- 内部研发授权：true；
- 参与者同意：GRANTED；
- 拍摄者授权：UNKNOWN；
- 结果：9/9 `EXCLUDED`；
- Reason：`PHOTOGRAPHER_AUTHORIZATION_NOT_CONFIRMED`；
- 存入测试库的 media assets：0；
- 存入的 storage objects：0；
- 写入媒体根的文件：0；
- 文件内容未读取、未哈希、未探测、未解码。

因此真实素材导入状态为：

```text
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=BLOCKED
```

需要负责人提供逐文件明确授权后才能重跑正式导入。

## 11. 测试结果

最终完整 Python + 真实 MySQL：

```text
89 passed, 0 failed, 0 skipped, 1 warning
```

分类：

- API/config/Phase01/Worker/算法边界回归：PASS；
- Media runner/probe：PASS；
- Storage：PASS；
- Media authorization manifest：PASS；
- Media time conversion：PASS；
- Media MySQL integration：PASS；
- Media audit reproducibility：PASS。

关键真实测试：

- H.264、HEVC、MP4、MOV、720p、1080p；
- CFR、VFR、首部时间戳异常；
- 无音轨；
- attached picture 与普通视频流选择；
- 90° 旋转；
- 空文件、伪造扩展名、截断、仅音频、无视频和 unsupported codec；
- 超时、进程树终止和输出上限；
- 中文加空格及命令式文件名；
- quota、最低空间、过大文件、路径逃逸、symlink/reparse 分支；
- 真实 MySQL upgrade/downgrade/upgrade；
- 幂等导入、并发导入、事务失败回滚和一致性检查；
- API 列表/详情/404/分页边界；
- CLI 导入、列表、详情和一致性检查。

质量检查：

- Ruff：PASS；
- Mypy strict：PASS；
- PowerShell 5.1：17 scripts parsed；
- Android assemble/lint/JVM：PASS，5 JVM tests；
- FFmpeg/FFprobe 工具链检查：PASS；
- 合成媒体 smoke：25 commands，18 assertions PASS。

## 12. 性能

6 个合成文件的首次导入：

| 阶段 | 实测范围 |
| --- | ---: |
| copy + SHA-256 | 5—8 ms |
| FFprobe 三组调用 | 269—313 ms |
| 全流解码验证 | 101—234 ms |
| MySQL 写入 | 4—11 ms |
| 单文件总计 | 463—618 ms |

由于文件仅 0.24—1.95 MB，这些数据不构成正式生产性能基准。CPU、峰值内存和并发吞吐未做完整采样，标为 `NOT_MEASURED`。

## 13. 失败与修复

1. 迁移 downgrade 先删被 FK 使用的索引导致 MySQL ERROR 1553：改为先删表，由表删除同时清理索引/约束。
2. `alembic check` 把自定义 BINARY 和 MySQL composite unique index 识别为漂移：增加精确 type comparator，并以显式唯一 Index 对齐模型。
3. advisory lock 占用连接池时嵌套事务耗尽 pool：锁使用独立 NullPool engine。
4. 并发首次创建 scope 冲突：捕获唯一键冲突后重新读取既有 scope。
5. 重复导入在 session 未关闭时更新 run 导致连接池耗尽：先关闭只读 session，再做状态更新。
6. Windows symlink 创建权限导致测试无法直接建链：保留路径逃逸实测，并用受控 path 检查覆盖 symlink 拒绝分支。
7. 测试初始临时目录在受限用户 Temp：迁移到项目 `.tools` 内临时目录。
8. 仅音频 M4A 被容器门禁拒绝：改用 MP4 容器仅音频样例，明确验证 `NO_VIDEO_STREAM`。
9. `MediaError` 的 dataclass 未初始化 Exception message：在 `AppError.__post_init__` 初始化，恢复正确异常文本。
10. manifest 路径在存储层 symlink 检查前被 `Path.resolve()` 跟随：改为先做词法边界检查，再由存储层检查原始路径组件，避免 symlink/reparse point 绕过。
11. 首末 packet 仅保存微秒值：FFprobe 同时提取原始整数 PTS/DTS，并在契约中同时保留 tick 与微秒。
12. 授权 manifest 的逐文件 `evidence_reference` 未进入持久化引用：数据库引用现包含 dataset、manifest 摘要、asset ID 和 evidence reference。
13. 采样上限下的 cadence 帧数可能被误作总帧数：只有容器声明值或完整序列可用时记录总帧数。
14. 非法媒体时间字段可能以普通 `ValueError` 绕过结构化错误：统一转换为 `INVALID_MEDIA_TIME`。

## 14. 安全与隐私

- 不依赖 PATH 中的 FFmpeg；
- 每次 Runner 构造验证锁哈希；
- 参数数组、无 shell；
- `-protocol_whitelist file`；
- 不提供客户端任意参数；
- 文件大小、流数、像素、时长、超时和输出上限；
- 不允许 symlink/reparse source；
- 不将原文件名作为路径；
- API 不返回物理路径或存储 Key；
- 真实素材、审计 JSON 和生成测试媒体均在 Git 忽略目录；
- 9 个授权不明真实文件未读取内容。

## 15. Git

- 基线提交：`640ec13 chore: finalize Phase 02.0 media acceptance`
- Phase 02.1 变更尚未提交，等待本轮检查完成后创建本地归档提交；
- 不创建远程仓库、不 push、不公开素材；
- 118 项原需求保留，无新增或删除需求 ID。

## 16. 手动验收命令

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\check_ffmpeg.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test_ffmpeg_smoke.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\tests\test_powershell51.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_backend_tests.ps1 -Integration
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_android.ps1
```

CLI 必须以负责人最终确认的授权 manifest 运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts\import_media.ps1 import-batch `
  --media-root "<authorized-media-root>" `
  --manifest "<authorized-manifest.json>" `
  --output ".tools\media-import-result.json"
```

不要将当前 `PHOTOGRAPHER_AUTHORIZATION=UNKNOWN` 清单改成 GRANTED，除非负责人逐文件明确确认。

## 17. 仍需负责人完成

1. 逐文件确认拍摄者授权；无法确认的文件继续排除。
2. 明确哪些原始文件允许进入 Phase 02.1 内部测试。
3. 对获授权文件重新生成授权 manifest。
4. 使用正式 CLI 完成真实导入、重复导入和 API 查询。
5. 确认保留期限执行方式与到期清理责任。
6. 验收通过后再授权 Phase 02.2。

## 18. 最终建议

```text
PHASE_02_1_STATUS=BLOCKED
```

阻塞原因不是导入引擎代码失败，而是当前没有逐文件明确拍摄者授权的正式真实素材集。负责人补齐授权清单后才能完成 Phase 02.1 最终真实素材验收。

## 19. 建议提交的本地证据

Git 忽略目录中的验收文件：

- `.tools/phase-02-1-synthetic-import.json`
- `.tools/phase-02-1-synthetic-import-repeat.json`
- `.tools/phase-02-1-db-inspection.json`
- `.tools/phase-02-1-consistency.json`
- `.tools/phase-02-1-cli-list.json`
- `.tools/phase-02-1-cli-show.json`
- `.tools/phase-02-1-api-list.json`
- `.tools/phase-02-1-api-detail.json`
- `.tools/phase-02-1-real-auth-batch-final.json`
- `.tools/phase-02-1-authorization.json`
- `.tools/phase-02-1-synthetic.json`
- `.tools/phase-02-1-validation-fixtures/`

建议负责人截图：

1. Swagger `/docs` 中的 `GET /api/v1/media` 和详情接口；
2. API 列表/详情 JSON，确保无服务器路径；
3. MySQL `media_assets`、`storage_objects`、`media_import_runs` 的脱敏记录；
4. 开发/测试媒体根文件树，不展示真实媒体内容；
5. 授权门禁批处理的 9 个 `EXCLUDED` 输出；
6. Alembic `0002_phase021 (head)` 和 `alembic check` 输出。

不要截图真实视频画面、账号密码、完整连接字符串、`.env`、原始私人路径或未脱敏数据库凭据。

归档复检已在 17 个文件上执行 Ruff 格式整理。Ruff lint、format check（115 个文件）、Mypy strict（36 个源文件）及真实 MySQL 全量回归均退出 0，89 passed、1 warning。
