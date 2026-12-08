# CoFrame Phase 03.1.2.4 验收报告

2026-12-05（Asia/Shanghai）。本阶段交付 CoShot `coframe.coshot/v0.2.3` 定版候选，并完成运动淡出修复、独立控制件验证、R2 AI 参考复用、基线比较、消融、真实 30 FPS 长视频性能、取消与失败原子性检查以及证据归档。

最终阶段状态为 `PARTIAL`。原因是 30 分钟墙钟性能没有达到既有 `3 秒/媒体分钟` 预算，CoShot 尚未接入 Phase 02 MySQL 持久化任务队列，低端物理设备和人工 Ground Truth 尚未验证。本报告不把上述未运行项改写为通过，也不启动 Phase 03.1.2.5 或 Phase 03.2。

## 证据边界

R2 的 AI 自然素材参考沿用 Phase 03.1.2.3 已形成的参考事件，仅用于一致性比较。本阶段没有重跑 PASS1/PASS2、没有调用视觉 API、没有读取 `blind_test`，也没有把 AI 参考宣称为人工真值。历史 R1/R2 验证文件是历史证据，不是当前 Phase 03.1.2.4 验收回执。

当前阶段的新增证据来自冻结后的 `v0.2.3` 源码、冻结配置、独立合成分片、真实公开视频、原子发布测试、测试 JUnit 和当前修订 ZIP。最终修订 ZIP 使用 `r5` 文件名，`r4` 及其之前的历史归档均不被覆盖。

## 实现与结果

`v0.2.3` 在 v0.2.2 冻结实现之外增加运动感知淡出起点、突发曝光解释和完整镜头区间构造。旧 v0.1、v0.2.1 和 v0.2.2 结果文件没有被改写。

| 项目 | 结果 |
| --- | --- |
| fade-motion | `FADE_OUT [40,48)`，修复起点误判 |
| Collier 回归 | `FADE_OUT [1778,1784)`，PTS `[1779778,1785784)` |
| 旧困难回归硬切 / 渐变 / Candidate F1 | `1.000 / 1.000 / 1.000` |
| 新独立验证硬切 F1 | `0.9091` |
| 新独立验证渐变区间 F1 | `0.8889` |
| 新独立验证 Candidate F1 | `0.9000` |
| R2 AI 参考事件匹配率 | `0.911111`，45 条中匹配 41 条 |
| 真实公开硬切 Recall @100 ms | CoShot `0.967`，B1 `1.000`，B2 `0.833`，B3 `0.900`，B4 `0.733` |

新独立验收集包含硬切、短镜头、运动淡出、运动叠化、擦除、VFR、闪光、曝光、遮挡和快摇。硬切边界误差为 `0 ms`；剩余不足包括运动叠化漏检和一个擦除终点 `-33.334 ms`。R2 中 29 条未匹配预测只作为诊断候选，不能解释为真实误报。

消融在当前小集上显示竞争融合和渐变分支的必要性：移除竞争融合后开发集硬切 F1 从 `0.909` 降至 `0.667`，移除渐变分支后渐变 F1 为 `0.000`。其它模块没有在该小集形成可分离主指标差异，因此不宣称可以删除。

## 性能与可靠性

真实 720p CFR 30 FPS 压力夹具：

| 时长 | 显示帧 | 墙钟 | 吞吐 | 秒 / 媒体分钟 |
| ---: | ---: | ---: | ---: | ---: |
| 10 分钟 | 18,000 | 58.590 s | 307.243 FPS | 5.859 |
| 30 分钟 | 54,000 | 172.803 s | 312.494 FPS | 5.760 |

缓存配置和实测峰值均为 42 帧；Python 工作集约 70.3 MiB，FFmpeg 工作集约 28.6 MiB，进程树峰值提交约 790.4 MiB。内存门限通过，但 `LONG_VIDEO_PERFORMANCE=PARTIAL`。真实 Collier 59.99 秒公开视频和 Japan Rain 约 33 秒视频均完成低算力运行。

算法与文件发布层的取消、候选生成失败、暂存写入失败、原子发布前取消、重复执行和截断视频检查通过；`CANCELLATION=PASS`，`FAILURE_ATOMICITY=PASS`。生产 MySQL 持久化任务队列取消仍为 `NOT_RUN`。

## 测试

| 检查 | 实际结果 |
| --- | --- |
| 非 MySQL 全量 | `387 passed, 2 skipped, 27 deselected` |
| JUnit 记录 | `389` 项，0 失败，0 错误，2 跳过 |
| B1–B4 / 精确帧 | `148 passed` |
| CoShot 定向 | `60 passed, 1 skipped` |
| 单帧与空视频镜头区间 | 单元测试通过；单帧使用已知冻结时长，空视频返回空列表 |
| Node 查看器状态机 | `10/10 passed` |
| 真实浏览器 | `NOT_RUN` |
| Mypy | `139` 个源文件通过 |
| Ruff check / format | `363` 个文件通过 |
| pip check | `46` 个包兼容 |
| `git diff --check` | 通过，仅 CRLF 提示 |
| MySQL | `NOT_APPLICABLE`，本阶段无后端、迁移或任务队列改动 |

复现命令：

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
& .venv/Scripts/python.exe -B -m pytest -q backend/tests tests -m "not mysql" `
  --basetemp .tools/phase-03-1-2-4/pytest-regression-r4 `
  --junitxml .tools/phase-03-1-2-4/regression-junit-r4.xml
$coshotTests = Get-ChildItem tests/test_coshot*.py
& .venv/Scripts/python.exe -B -m pytest -q @($coshotTests.FullName) `
  --basetemp .tools/phase-03-1-2-4/pytest-coshot-r4 `
  --junitxml .tools/phase-03-1-2-4/coshot-junit-r4.xml
& .venv/Scripts/python.exe -B scripts/finalize_phase03124.py --revision r5
& .venv/Scripts/python.exe -B scripts/verify_phase03124_archive.py `
  .tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r5.zip `
  --internal .tools/phase-03-1-2-4/phase-03-1-2-4-acceptance-r5-internal.zip `
  --output .tools/phase-03-1-2-4/archive-independent-verification.json
```

## 数据与 Git 保护

45 个受保护对象的起止 SHA-256 一致；PASS1/PASS2、最终 AI 参考 JSONL、原片、历史 ZIP 和冻结配置均未被修改。Git HEAD 起止均为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。本阶段没有执行 commit、push、reset、clean、restore、checkout、stash 或 add。

## 证据包与最终状态

交付根目录 `.tools/phase-03-1-2-4/` 下保留历史 ZIP，并新增：

- `phase-03-1-2-4-acceptance-r5.zip`：最终脱敏公共证据包。
- `phase-03-1-2-4-acceptance-r5-internal.zip`：最终内部完整证据包。
- `archive-verification.json`：当前公共包真实 SHA-256、字节数、成员数、CRC 和逐成员哈希回执。
- `archive-independent-verification.json`：独立重读两个 ZIP 后的 CRC、清单和脱敏扫描结果。

```text
PHASE_03_1_2_4_STATUS=PARTIAL
COSHOT_RELEASE_CANDIDATE=PASS_WITH_LIMITATIONS
HARD_CUT_DETECTION=PASS
GRADUAL_TRANSITION_DETECTION=PASS_WITH_LIMITATIONS
LONG_VIDEO_PERFORMANCE=PARTIAL
MEMORY_CONTROL=PASS
CANCELLATION=PASS
FAILURE_ATOMICITY=PASS
PRODUCTION_PERSISTENCE_CANCELLATION=NOT_RUN
LOW_END_DEVICE_PHYSICAL_TEST=NOT_RUN
HUMAN_GROUND_TRUTH=NOT_RUN
NATURAL_PRECISION=NOT_APPLICABLE
NATURAL_RECALL=NOT_APPLICABLE
NATURAL_F1=NOT_APPLICABLE
BLIND_TEST=NOT_ACCESSED
DATA_INTEGRITY=PASS
EVIDENCE_PACKAGE=PASS
NEW_EXTERNAL_API_COST=0
```

本阶段只完成到负责人验收门口，不自动开始下一阶段。
