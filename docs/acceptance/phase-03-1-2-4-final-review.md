# CoFrame Phase 03.1.2.4 FINAL-01 阶段总体验收与风险评审

评审日期为 2026-12-06（Asia/Shanghai）。本轮只做已有成果核查、少量定向验证、风险登记和阶段门禁判断，没有修改 CoShot 源码、冻结配置、参考标签、原始素材、数据库结构或历史 ZIP，也没有启动 Phase 03.2。

## 负责人意见与本轮结论

当前负责人已给出的组件级意见为：

| 项目 | 负责人意见 |
| --- | --- |
| R6.1 | `PASS` |
| PERF-01 | `PASS` |
| REL-01 | `PASS`，仅限已测试范围 |
| DEVICE-01 | `PASS_WITH_SCOPE` |

这些意见没有自动等价为 Phase 03.1.2.4 整体 `PASS`。FINAL-01 结论为：

```text
PHASE_03_1_2_4_FINAL_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_1_2_4_STATUS=PARTIAL
PHASE_03_1_STATUS=PARTIAL
NEXT_PHASE_AUTHORIZATION=NOT_GRANTED
```

当前候选决策是 `PASS_WITH_APPROVED_SCOPE`，但尚未获得负责人批准。原因是原 Phase 03.1 关闭条件仍要求独立人工/盲测证据，而当前真实标签只有 `AI_ASSISTED_PROVISIONAL`，PASS1/PASS2 尚未由人员完成。FINAL-01 无权自行延期该原始门禁。

## 已有成果汇总

| 工作项 | 实际结论 | 证据边界 |
| --- | --- | --- |
| CoShot v0.2.3 | 自主实现、精确 PTS、硬切/渐变、闪光/曝光/遮挡/运动竞争解释、镜头区间契约 | `PASS` |
| 独立受控验证 | 硬切 F1 `0.909`、渐变区间 F1 `0.889`、Candidate F1 `0.900` | 14 段受控验证，多为合成/精确构造 |
| 旧困难控制件 | 硬切、渐变、Candidate F1 均为 `1.000` | 不是自然视频泛化 |
| 真实公开已知硬切 | 30 个已知切点命中 29 个，Recall `0.967`；B1 `1.000`、B3 `0.900`、B2 `0.833`、B4 `0.733` | 只有不完整区间参考，自然 P/R/F1 为 `NOT_APPLICABLE` |
| R2 AI 参考 | 45 条中匹配 41 条，一致率 `0.9111` | AI 辅助参考，不是独立人工真值 |
| 消融 | 完整模型受控硬切/渐变 F1 `0.909/0.889`；移除竞争融合后硬切 F1 `0.667`；关闭 transition 分支后渐变 F1 `0.000`（`TP=0, FN=5`） | `.tools/phase-03-1-2-4/ablation-results.json` 的直接记录；小样本只支持该配置分支在本验证集必要，不外推 |
| R5/R6/R6.1 | R5 公共/内部包与 R6 ZIP CRC、成员哈希和脱敏回执可读；R6.1 XML 脱敏最终 10/10 通过 | R6 不包含后续 PERF-01 优化源码，见“归档缺口” |
| PERF-01 优化对照 | 优化前中位数 `173.388 s`，优化后 `81.002 s`；均为 30 分钟、54,000 帧 | 原始性能优化 A/B，同机暖缓存，真实 30 FPS CFR 合成压力夹具 |
| DEVICE-01 设备复测 | 30 分钟、54,000 帧三轮墙钟 `81.094/80.083/84.830 s`，中位数 `81.094 s` | 独立于 PERF-01 A/B 的设备专项复测，同机暖缓存；不得写成优化前/后对照 |
| REL-01 | 17 个真实故障场景、真实 MySQL 8.0.46、独立 Worker 与完整回归通过 | Windows 与已测试故障范围，不外推到断电、长时间 MySQL 离线或 Linux |
| DEVICE-01 | 当前真实 16 GiB 物理机、CPU-only 进程视图、三轮完整帧、轻量 Worker 通过 | 非低端 CPU/低内存/物理无 GPU 设备 |

必须继续区分：

- 算法输出一致性：PERF 调整前后 44 个控制件/公开样例的 7,277 帧逐字段一致，差异 0。
- 合成/受控准确率：上表的 `0.909/0.889/0.900`。
- AI 辅助参考：`0.9111`，只能说明与历史 AI 参考一致。
- 独立人工 Ground Truth：`NOT_RUN`。
- 真实视频完整自然指标：`NOT_APPLICABLE`，因缺少完整独立标注。

## 本轮实际文件变更

永久规范与索引：

- `AGENTS.md`：追加永久质量、安全、算法、缺陷和最终交付规范，并加入 2026-12-06 状态覆盖说明；未删除既有条款。
- `docs/10-risk-register.md`：增加统一实现缺陷登记表入口。
- `docs/11-development-roadmap.md`：增加带日期的状态覆盖说明，保留原历史正文。
- `docs/acceptance/phase-00-report.md`、`phase-00-revision-01-report.md`、`phase-02-0-real-media-report.md`、`phase-02-0-final-review.md`：仅将本机用户名绝对路径替换为 `<LOCAL_PATH>`，技术结论、命令结构和指标不变。

FINAL-01 核心交付：

- `docs/acceptance/phase-03-1-2-4-final-review.md`
- `docs/acceptance/phase-03-1-2-4-final-status.json`
- `docs/acceptance/phase-03-1-2-4-deferred-issues.json`
- `docs/acceptance/phase-03-1-next-stage-gate.md`

定向诊断：

- `scripts/diagnose_phase03124_import_memory.py`
- `scripts/diagnose_phase03124_filename_paths.py`
- `docs/acceptance/evidence/phase-03-1-2-4-device-01/import-memory-stages-r1.json`
- `docs/acceptance/evidence/phase-03-1-2-4-final-01/evidence-integrity.json`
- `docs/acceptance/evidence/phase-03-1-2-4-final-01/diagnostic-retries.json`
- `docs/acceptance/evidence/phase-03-1-2-4-final-01/filename-path-diagnostic.json`

没有修改 CoShot 产品源码、冻结配置、阈值、人工参考标签、原始测试视频、MySQL schema 或历史 R5/R6 ZIP；没有执行 reset、clean、stash、add、commit 或 push。

## 本轮实际检查

- 全部新增 JSON 使用本地 JSON 解析器读取成功。
- 8 个 DEVICE/FINAL 支持脚本 Ruff check 与格式检查通过。
- 8 个同一范围脚本使用 Mypy strict 配置、`--follow-imports=skip` 检查通过；范围边界已单列。
- 统一缺陷登记表共 27 个唯一 ID，无重复；P0/P1/P2/P3 为 `0/5/17/5`。
- R5 公共、R5 内部、R6 ZIP 均通过 `python -m zipfile -t` CRC 检查。
- R5 内部包 SHA-256 与历史回执一致。
- PERF-01、REL-01、DEVICE-01 的关键 JSON、日志和 JUnit 路径均存在；缺失历史未补造。
- `git diff --check` 通过，仅有既有 CRLF 提示；最终 HEAD 仍为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，暂存区为空。

## 定向调查结果

### DEVICE-MEM-01

当前 `opencv-python 5.1.0.95` 的导入是 768 MiB commit limit 失败的直接阶段。新诊断在正常内存进程中记录：

| 阶段 | 工作集 | 私有提交 |
| --- | ---: | ---: |
| Python 启动 | 17.78 MiB | 10.04 MiB |
| 导入 `cv2` 后 | 35.78 MiB | 761.79 MiB |
| 导入全部评测模块后 | 55.70 MiB | 778.37 MiB |

`cv2` 导入在低工作集下造成约 751.75 MiB 私有提交增长。1024 MiB Job commit 可完整处理 18,000 帧；768 MiB 在 `import cv2` 时 `MemoryError`，处理帧数为 0。该实验是软件限制模拟，不是真实低内存电脑结论。处置阶段建议 Phase 12，不得直接把 768 MiB 设为产品目标。

### 文件名与路径

产品路径定向测试用 1 秒真实合成视频验证了：

- `CAM_01 中文 空格_长片 示例.mp4`、含空格、下划线、大写字母及大写扩展名的文件名均被产品 FFprobe 成功读取。
- `resolve_manifest_path` 拒绝 `../`、绝对路径和 NUL。
- 内部对象键为 SHA-256 分段路径，不包含原始 basename：`originals/26/c2/26c2...mp4`。
- 显示名只保留 basename 和可打印字符，不承担存储路径职责。

离线 CoShot catalog 的 `IndexedAsset.file` 仍限制为小写 ASCII、数字和连字符；用户式 basename 会在 manifest 模型校验阶段被拒绝。登记为 `DEVICE-COMPAT-01`，P2，建议在 Phase 03.6 通过稳定内部 ID/显示名分离解决。

### 跳过测试与硬链接失败

DEVICE-01 最终 CoShot JUnit 的唯一跳过身份是：

```text
tests.test_coshot_explain_fusion::test_compensation_preserves_persistent_new_state
原因：Prior control media is access-restricted in this environment
```

同一身份在 PERF-01 全量非 MySQL 回归中已通过。主环境的 B3 collection skip 由缺少主环境 `scenedetect` 导致；锁定 PySceneDetect 0.7.3 环境单独 `11/11 PASS`，没有被写成主环境通过。

DEVICE-01 第一次受限沙箱运行为 `36 passed, 31 failed, 1 skipped`。31 个失败全部停在测试夹具 `os.link` 的 `WinError 5`，没有进入算法断言；普通 Windows 最终重跑为 `67 passed, 1 skipped, 0 failed`。失败和成功 JUnit 都保留，登记为环境问题 `ENV-SANDBOX-LINK-01`，不是产品失败。

### 运动叠化与算法门禁

受控 `dissolve-motion` 仍为 `UNCERTAIN`，漏掉一个渐变区间；受控低对比度硬切也为 `UNCERTAIN`；一个擦除终点提前 `33.334 ms`，但 IoU `0.875`。整体受控渐变 F1 `0.889` 高于冻结门槛 `0.6`，因此可以保留为已知限制，不能宣称渐变已完整覆盖。

原始 Phase 03.1 关闭条件还明确要求 12 个以上分组盲测源和负责人对困难案例的人工核对。当前盲测标签未完成、未访问，真实自然 P/R/F1 不可计算。因此这些困难场景不只是后续优化项，也是原始证据门禁的一部分，延期必须由负责人书面批准。

### CoShot 与 TaskService

DEVICE-01 的 Worker 测试与 CoShot 测试是两条独立路径。真实 MySQL 已完成正常导入、三个连续媒体任务、取消、结果读取和服务重启查询；CoShot 没有经过 TaskService。`INT-COSHOT-WORKER-01` 为 P1，建议 Phase 03.6 解决，阻塞自动剪辑产品闭环，但不必阻塞 Phase 03.2 的纯算法关键帧开发——前提是负责人批准限定范围。

## 证据完整性

| 证据组 | 状态 |
| --- | --- |
| PERF-01 最终三轮 JSON、日志、JUnit、性能比较 | 存在且可解析；全量 406 项、0 失败、1 个 B3 collection skip |
| REL-01 比较 JSON、故障日志、完整 JUnit | 存在且可解析；441 项、0 失败、1 个 B3 collection skip |
| DEVICE-01 原始样本、失败/重跑 JUnit、资源报告 | 存在；失败原因和最终通过分开记录 |
| R5 内部包 SHA-256 | 实测 `ce8a038728d0f13d1f042a966498a385ba13c97bba4f8f88713ac354da960c0c`，与历史回执一致 |
| R5/R6 CRC | 三个 ZIP 均通过 `zipfile -t` |
| R6.1 脱敏 | 中间 9/1 失败保留，最终 10/10 通过 |

### 归档缺口

R6 ZIP 自身完整，但其 `fusion.py` 仍是旧摘要 `3cc1b8b1...`；当前优化后为 `2ec658fb...`，并且 R6 中没有 `core.py` 和 `measure_phase03124_perf01.py`。这不是 R6 自身损坏，而是 R6 早于 PERF-01 最终优化。登记为 `ARCHIVE-PERF-01`，P2；本轮不覆盖历史 ZIP，建议负责人批准后新建不可变归档修订。

Mypy 的最终新增脚本结果只覆盖 8 个 DEVICE/FINAL 诊断脚本，命令使用 `--follow-imports=skip`，8 个顶层文件 0 错误；这不等于对全部被导入实现完成传递类型检查。历史报告另有 139 个生产源码文件的 Mypy 通过，但本报告不把两者混为同一范围。

## 缺陷与阻塞

统一登记表见 [phase-03-1-2-4-deferred-issues.json](phase-03-1-2-4-deferred-issues.json)，共 26 项：P0 `0`、P1 `4`、P2 `17`、P3 `5`。

当前 P1：

- `EVAL-HUMAN-GT-01`：独立人工真值、盲测和自然指标缺失；原始门禁未满足。
- `EVAL-BLIND-COUNT-01`：冻结 blind 集只有 11 个资产/10 个来源组，自然真实部分只有 6 个资产/5 个组；未达到至少 12 个盲测源。
- `EVAL-MATCHING-01`：旧评分路径一度把渐变作为点事件并使用贪心比较；已改为冻结的一对一优先级，并用相同 14 个算法决策文件复核后关闭。
- `INT-COSHOT-WORKER-01`：CoShot 未接入正式 TaskService；阻塞产品闭环。
- `SEC-PROJECT-AUTH-01`：正式 Project/成员授权与撤回尚未实现；阻塞多人产品发布。

没有新复现 P0 数据丢失、未授权访问、任意命令执行或严重数据库不一致。实质性阻塞的准确含义是：**完整 Phase 03.1 正式验收受人工真值门禁阻塞；Phase 03.2 的无条件启动未获授权。** 当前已有 CoShot 工程成果并未被新 P0 推翻。

### 安全核查边界

| 项目 | 当前结论 |
| --- | --- |
| 本地路径穿越 | `PASS`：产品 manifest 拒绝 `..`、绝对路径、NUL；存储键只能位于受控根内 |
| 文件名命令注入 | `PASS`：既有命令样式文件名测试通过；FFmpeg 使用参数数组 |
| 符号链接/重解析点 | `PASS`：媒体源导入拒绝 symlink/reparse source |
| 超限、配额和磁盘空间 | `PASS`：有大小、时长、配额和最低空闲空间失败路径 |
| 并发领取、取消、租约、重复任务 | `PASS`：REL-01 已测范围 |
| 跨用户/项目认证与撤回 | `NOT_IMPLEMENTED`，`SEC-PROJECT-AUTH-01` P1，Phase 08 |
| XSS/CSRF/SSRF 的最终产品面 | `NOT_RUN`，Android/Web/API 产品面尚未形成最终形态 |
| 全依赖 CVE 扫描 | `NOT_RUN`，`SEC-DEPENDENCY-VULN-01` P2 |
| 历史报告本地路径 | 4 份既有 Phase 00/02 报告已做路径脱敏；命令、指标和结论保持，SHA-256 前后记录在证据中 |
| 本轮新增证据路径 | 已将仓库路径、用户目录替换为 `<REPO>/<LOCAL_PATH>`，未发现本地用户名残留 |

不得据此宣称最终产品安全。上述通过项仅覆盖本地已有模块和测试范围。

## 建议归档清单

负责人批准后可新建一个不可变 FINAL-01 归档修订；不得覆盖或重写 R5/R6。

建议纳入：

- CoShot 与基线源码：`algorithms/src/coshot*`、`algorithms/src/shot_baselines/`、对应测试。
- 评测实现与冻结配置：`evaluation/src/coframe_evaluation/`、`evaluation/configs/coshot/`、`evaluation/dependencies/`。
- PERF/REL/DEVICE 测量与诊断脚本，包括本轮两个 NEW diagnostic scripts。
- `docs/acceptance/phase-03-1-2-4-*`、`docs/algorithms/phase-03/coshot-*`、FINAL-01 四份核心文件及最终证据目录。
- PERF 三轮原始 JSON/日志/JUnit、REL 故障日志/JUnit、DEVICE 三轮监视样本/内存限制/Worker/路径诊断。
- 文件 SHA-256 清单、R5/R6 历史回执引用、当前 Git HEAD、失败/重跑记录和 `git diff --check` 结果。

建议排除：

- `.env`、`.env.test` 的实际值、任何密钥或数据库凭据。
- `.venv/`、包缓存、pytest 临时目录、Mypy/Ruff cache、数据库数据目录和进程日志中的可重建缓存。
- 私人原始视频、未授权素材、大型授权测试原片、临时兼容性视频副本和 MySQL 数据目录。
- 用户机器完整路径或其他敏感个人信息；必要路径应脱敏。
- R5/R6 历史 ZIP 的覆盖版本；历史归档只引用、不重建、不替换。

归档列表本轮只作为建议，没有生成新 ZIP、执行 `git add`、commit 或 push。

## 下一步与负责人决定

原路线没有定义或实现 `Phase 03.1.2.5`，本轮不凭空创建该编号。原定下一项是 Phase 03.2 代表性关键帧提取，但其正式前置是 Phase 03.1 验收与单独授权。

建议负责人逐项决定：

1. 是否批准 Phase 03.1.2.4 以 `PASS_WITH_APPROVED_SCOPE` 关闭工程范围。
2. 是否将独立人工 Ground Truth、自然盲测和 12 个以上分组盲测源正式延期到 Phase 13；未批准前该门禁保持未满足。
3. 是否将低端物理设备、冷缓存、长 VFR、Linux、断电、长 MySQL 离线和长时 Worker 延期到 Phase 12。
4. 是否将 CoShot 正式 Worker 集成、依赖打包和文件名兼容延期到 Phase 03.6。
5. 是否授权为 FINAL-01 新建包含 PERF 最终源码和证据的不可变归档，不覆盖 R5/R6。
6. 是否授权进入 Phase 03.2，并明确只以现有 `PROVISIONAL` 镜头输出为输入，不宣称自然准确率或生产稳定性。

```text
PHASE_03_1_2_4_FINAL_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_1_2_4_STATUS=PARTIAL
PHASE_03_1_STATUS=PARTIAL
NEXT_PHASE_AUTHORIZATION=NOT_GRANTED
```
