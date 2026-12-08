# CoFrame Phase 03.1.0-R1/R2/R3 VFR 定位、缓存完整性与浏览器竞态修复报告

日期：2026-12-03（Asia/Shanghai）

## 1. 修复结论

第二轮负责人只读审计发现，原人工镜头标注页在逐帧前进和后退时使用标称平均帧率，并通过 HTML 媒体元素的 `currentTime` 反推 PTS。该实现无法保证 VFR、非零起始 PTS、B 帧重排和浏览器 seek 误差场景下的显示帧身份。

R1 已改为以服务端 FFprobe 实际显示帧 PTS 索引为权威身份，以 FFmpeg 按目标 PTS 解码的 PNG 为逐帧预览。HTML 视频元素只用于播放、暂停和粗略定位，不再决定最终帧号或边界 PTS。

```text
R1_VFR_FRAME_ACCURACY_FIX=PASS_CANDIDATE
R2_FRAME_CACHE_INTEGRITY=PASS_CANDIDATE
R3_BROWSER_NAVIGATION_RACE=PASS_CANDIDATE
PHASE_03_1_0_OVERALL=PARTIAL
PHASE_03_1_1=NOT_STARTED
```

本结论只表示 VFR 精确定位缺陷已修复并通过当前合成与回环验证，不代表 Phase 03.1.0 已完成负责人验收。真实双人人工标注完成度仍为 `0/27`。

## 2. 原问题分析

原实现有三类无法由 `currentTime` 消除的不确定性：

1. 标称帧率只能描述平均关系。VFR 素材相邻显示帧的间隔不同，`frame_index ± 1` 不能换算成固定秒数。
2. 浏览器 seek 通常只保证落到可解码位置附近，不保证精确定位到指定显示帧；编码关键帧、B 帧重排和容器时间基会进一步影响结果。
3. `currentTime` 是浏览器播放时间，不是原始解码帧 PTS。即使 seek 后画面看似正确，导出 JSONL 时也无法证明其对应哪个原始显示帧。

因此，仅比较 `currentTime` 数值或在浏览器中按平均 FPS 加减时间，不能满足帧身份、原始 PTS 和可恢复时间戳要求。

## 3. 修复方案

### 3.1 真实显示帧索引

新增帧索引模块，对每个正式资产执行 FFprobe `-show_frames`，按实际显示帧顺序保存：

- `frame_index`；
- 原始整数 `pts`；
- 可用的 `best_effort_timestamp`；
- 有理数 `time_base_num/time_base_den`；
- 可读显示时间与整数微秒 `presentation_time_us`；
- 相对首显示帧的可读时间和整数微秒；
- 可用时的 `duration/pkt_duration`、关键帧和画面类型。

时间换算使用整数 PTS 与有理数时间基，不读取容器平均 FPS。遇到缺失原始 PTS、重复 PTS 或非严格单调 PTS 时，索引明确拒绝生成并返回错误，不做静默修正或猜测。

当前 52 个正式资产均已生成逐帧索引，共 127,711 个显示帧。索引以 JSONL 保存，manifest 记录源 SHA-256、时基、首末 PTS、帧数和索引 SHA-256。

### 3.2 FFmpeg 精确帧预览

逐帧操作不再把浏览器 seek 结果作为权威帧身份。服务端按 `frame_index` 查找真实 PTS，再从目标帧之前最近的已索引关键帧定位，使用 `-copyts` 和原始 PTS 条件解码目标帧。

每次预览均通过 `showinfo` 核验实际解码 PTS；只有解码 PTS 与索引 PTS 一致时才返回 PNG。PNG 与元数据缓存在 Git 忽略的 `.tools/`，元数据绑定资产源 SHA-256、帧号、源 PTS、实际解码 PTS 和图像 SHA-256。

“从播放位置取样”只把播放器的粗略相对时间作为查询输入。服务端在真实显示帧时间序列中二分查找最近帧，随后仍走同一 PTS 精确解码和核验路径。

### 3.3 标注 Schema v1.1

新增 `shot-annotation/v1.1`，同时保留 `coframe.shot-annotation/v1` 容器版本和旧 `shot-annotation/v1` 记录读取兼容。

v1.1 硬切保存：

- `asset_id`、匿名 `annotator_id`；
- `frame_identity_version`、`frame_index`；
- 原始整数 `pts` 和 `boundary_pts`；
- `time_base_num/time_base_den`；
- `presentation_time_us` 和可读 `presentation_time`；
- 标注事件类型、标注状态和 Schema 版本。

v1.1 渐变和区间保存起点与终点的同类帧身份，并用 `end_boundary_mode` 区分边界帧和最后包含帧。导出结果可由 `asset_id + frame_index + pts + time_base + frame_identity_version` 恢复到源显示帧，不以浮点秒数作为唯一时间依据。

### 3.4 导出校验

标注页导出前把完整 JSONL POST 到本机回环服务。服务端逐行校验 Schema、资产、帧号范围、原始 PTS、time base、可读时间和派生微秒是否与权威帧索引一致；校验通过后才允许浏览器下载。

旧 v1 标注仍可读取。新 v1.1 硬切缺少精确帧身份时会被拒绝，不能把近似播放时间写入新记录。

## 4. 修改文件清单

R1 修复位于尚未提交的 Phase 03.1.0 工作区，不能从 Git 历史拆出独立 R1 提交。主要修复点为：

```text
新增：
evaluation/src/coframe_evaluation/shot_dataset/frames.py
tests/test_frame_index.py
tests/test_viewer_race.py
tests/viewer_race.test.mjs
docs/acceptance/phase-03-1-0-r1-vfr-frame-accuracy-report.md

修改：
evaluation/src/coframe_evaluation/shot_dataset/__init__.py
evaluation/src/coframe_evaluation/shot_dataset/annotations.py
evaluation/src/coframe_evaluation/shot_dataset/cli.py
evaluation/src/coframe_evaluation/shot_dataset/models.py
evaluation/src/coframe_evaluation/shot_dataset/paths.py
evaluation/src/coframe_evaluation/shot_dataset/validation.py
evaluation/src/coframe_evaluation/shot_dataset/viewer.py
scripts/run_phase0310_checks.py
docs/algorithms/phase-03/shot-annotation-guidelines.md
docs/algorithms/phase-03/shot-dataset-specification.md
docs/acceptance/phase-03-1-0-report.md
evaluation/README.md
evaluation/templates/shot_annotation.example.json
evaluation/templates/shot_arbitration.example.json
```

没有修改 Phase 02 媒体引擎、Phase 03.0 归档、数据库迁移、原始媒体、冻结划分或评测阈值。

## 5. 新增与回归测试

R1 最初在 `tests/test_frame_index.py` 新增 12 项，R2 又增加 16 项，当前该文件共 28 项：

1. CFR 逐帧前进和后退；
2. VFR 非均匀 PTS 逐帧定位；
3. 非零起始 PTS；
4. B 帧重排后的显示帧身份；
5. 缺失 PTS 拒绝；
6. 重复 PTS 拒绝；
7. 非单调 PTS 拒绝；
8. JSONL 帧身份导出与重新读取；
9. 相邻帧区分；
10. 连续快速逐帧操作；
11. v1.1 缺失帧身份拒绝；
12. 旧 v1 兼容读取。

合成测试视频使用已知亮度的 8 个显示帧。测试不仅检查 `currentTime`，而是把服务端精确预览 PNG 与独立完整解码后按目标帧号提取的参考 PNG 做逐字节比较，并同时核验实际解码 PTS。

最近一次真实结果：

| 检查 | 结果 |
| --- | --- |
| Phase 03.1.0 + R1/R2 单元测试 | `45 passed`，0 failed |
| R3 Node 异步竞态状态机 | `10/10` 通过 |
| 完整 Python 回归 | `142 passed`，`27 skipped`，0 failed，1 warning |
| 统一命令 / 数据验证 | 12/12 命令、16/16 检查通过 |
| 文档与需求追踪 | 92 个 Markdown，0 warning，0 failure |
| 回环标注页冒烟 | 9/9 检查通过 |
| Ruff format check | 21 个目标文件通过 |
| Ruff check | 通过 |
| Mypy strict | 18 个源文件无问题 |

27 个跳过项全部是既有 MySQL 集成测试，因未设置隔离测试数据库环境变量而跳过；不能报告为通过，也不属于本次 VFR 浏览器定位测试。

## 6. CFR 与 VFR 逐帧验证

| 场景 | 验证目标 | 结果 |
| --- | --- | ---: |
| CFR 前进/后退 | 每步索引、PTS 与实际 PNG 一致 | 6/6 目标通过 |
| VFR 非均匀间隔 | 全部 8 个显示帧索引、PTS、PNG 一致 | 8/8 通过 |
| 非零起始 PTS | 原始 PTS 保留，相对时间从首帧归零，精确预览一致 | 通过 |
| B 帧重排 | 显示顺序索引稳定，抽样帧 PNG 与独立解码一致 | 5/5 通过 |
| 相邻帧 | 相邻 PTS 和图像 SHA-256 均不同 | 通过 |
| 连续快速操作 | 15 次前后移动逐次保持目标帧身份 | 通过 |
| JSONL 往返 | 帧号、PTS、time base、微秒和可读时间不丢失 | 通过 |

合成 CFR 与 VFR 的已执行目标帧匹配率均为 100%，帧身份与实际解码 PTS 对应率 100%。该结果证明测试覆盖的合成案例不含平均 FPS 推算或浏览器近似身份；不等同于对全部真实标注员操作完成了 100% 的浏览器自动化 UI 验证。

## 7. 修复前后对照

| 项目 | 修复前 | 修复后 |
| --- | --- | --- |
| 帧号来源 | 平均帧率与 `currentTime` 推算 | FFprobe 实际显示帧 PTS 序列 |
| 前后步进 | `currentTime ± 1/FPS` | `frame_index ± 1` 后按目标 PTS 解码 |
| 帧身份 | 浏览器播放时间 | 原始 PTS、有理时基和帧号 |
| VFR | 不可靠 | 使用逐帧非均匀 PTS |
| B 帧 | 浏览器 seek 结果不确定 | 显示顺序索引并按目标 PTS 核验 |
| 导出时间 | 浮点秒或派生 PTS | 整数 PTS、time base、微秒和可读时间 |
| 导出校验 | 仅前端 JSONL | 导出前服务端逐行核验权威帧索引 |
| Schema | v1 | v1.1，并保留 v1 读取兼容 |

## 8. 性能开销

帧索引一次构建 52 个资产、127,711 帧，总耗时约 200.573 秒，结果持久化供后续读取。3 个资产的导航基准共 9 个取样点：

- 冷启动精确预览中位数：`0.151641 s`，范围 `0.124924–0.371089 s`；
- 缓存命中预览中位数：`0.002589 s`，最大 `0.003265 s`；
- 现有索引加载中位数：`0.004557 s`；
- 9/9 取样点实际解码 PTS 与索引 PTS 一致。

主要开销是按关键帧起始的精确解码。缓存可显著降低重复访问延迟，但冷帧仍受关键帧间距、视频分辨率和磁盘性能影响。

## 9. R2 帧索引及预览缓存完整性

R2 修复了原缓存只检查首条记录 SHA-256 与帧号连续的问题。现在缓存命中前必须完成以下验证：

- `manifest.json` 顶层 Schema 和 `entries` 结构有效；
- 当前 `asset_id` 存在并通过 `FrameIndexSummary` 模型验证；
- 素材 SHA-256、JSONL 实际 SHA-256、帧数、首末 PTS、stream index 和 time base 与摘要一致；
- 全部记录属于同一资产、同一源 SHA、同一视频流和同一有理时基；
- `frame_index` 从 0 连续到 N-1，PTS 严格递增且无重复或缺失；
- `timestamp_provenance` 为 `SOURCE_PTS`；
- 每个 `presentation_time_us` 和 `relative_time_us` 都按原始整数 PTS 与 time base 重新计算；
- 对应可读时间字符串、duration 微秒和 manifest 摘要与实际 JSONL 完全一致。

任何缺失、损坏或不一致都会使缓存成为 MISS。此时重新调用 FFprobe，原子覆盖当前资产 JSONL，更新当前 manifest 条目及 `index_sha256`，随后再次执行同一套完整验证；第二次仍失败则明确返回 `CACHE_REBUILD_INVALID`，不会继续进入标注。更新单个资产时只保留其它结构有效的 manifest 条目，不清空全部索引。

预览缓存元数据现在额外绑定 `asset_id`、time base、源 PTS 和实际解码 PTS。旧版本或任一字段被篡改的预览会被重新解码并覆盖。正式 52 个资产和原始媒体未被改写。

新增 16 项 R2 合成测试，覆盖 manifest 缺失/损坏、索引哈希错误、JSONL 损坏、资产或源 SHA 错误、帧号断裂、重复/非单调 PTS、时基及两类时间计算错误、manifest 摘要错误、合法缓存零 FFprobe 命中，以及预览元数据和 time base 篡改。工作区 `--basetemp` 实跑 `28 passed`（含 R1 原有 12 项）。未使用 `--basetemp` 的首次尝试因系统临时目录中的沙箱 `#` 特殊路径导致 FFmpeg concat 无法打开相对图片，保留为环境失败后在工作区临时目录重跑通过。

## 10. R3 浏览器逐帧请求竞争条件

标注页内联脚本现在使用单一请求状态机：

- 使用单调递增 token 区分请求，并使用 `AbortController` 取消过期 HTTP 请求；
- 明确区分 `AUTO`、`EXPLICIT` 和 `NAVIGATION` 请求，主动导航不会被 pause/seeked 自动解析覆盖；
- pause 和 seeked 共用一个 120 ms debounce timer；
- 主动逐帧点击先取消待执行自动解析，并基于最后请求的 `requestedIndex` 连续加减，避免快速点击丢失；
- 旧请求完成后不能改写 `selectedFrame`、`status` 或新请求的 active 状态；
- `showFrame()` 更新 `currentTime` 前保存资产和秒目标，匹配的 `seeked` 事件被消费，不再依赖固定 250 ms 定时器；
- 用户主动 seek 在程序化目标不匹配时仍会触发自动解析；
- 切换素材会取消请求和 timer、清除程序化目标和导航状态，并拒绝旧素材响应。

项目当前没有 Playwright、Selenium 或 Puppeteer 依赖。未擅自引入大型依赖，而是使用 Node.js 24 直接执行从 `viewer.py` 提取的真实内联脚本，模拟 DOM、媒体事件、延迟响应和乱序完成，覆盖：播放中前后逐帧、快速连续前进/后退 5 次、pause 与 seeked 合并、自动解析试图覆盖主动导航、旧请求延迟返回、素材切换、程序化 seek 和用户 seek。

```text
NODE_ASYNC_RACE_TESTS=PASS (10/10)
REAL_BROWSER_AUTOMATION=NOT_RUN
MANUAL_BROWSER_VERIFICATION_THIS_ROUND=NOT_RUN
```

Node 状态机测试只证明页面脚本的异步状态转换，不等同于真实浏览器自动化。真实 Chromium/Firefox 的媒体事件时序、视觉帧呈现和人工操作仍需负责人环境复核。

## 11. 未解决风险

- 当前自动回环冒烟验证 API、真实帧 PTS、PNG、Range 和 JSONL 服务端校验；尚未把浏览器按钮点击与播放器视觉行为纳入长期浏览器 UI 自动化测试。此前的本机人工回环操作已通过，但不能替代持续 UI 回归。
- 冷精确预览约 0.12–0.37 秒，连续快速操作会受益于缓存；不同来源素材和较稀疏关键帧可能更慢。
- 精确 PNG 缓存尚无容量淘汰策略，长期人工标注会持续占用本地 Git 忽略目录磁盘。
- 真实双人标注仍为 `0/27`；本修复只保证工具定位权威性，不生成或补造 Ground Truth。
- 原始媒体中缺失、重复或非单调 PTS 的资产会被拒绝精确索引。当前 52 个正式资产均通过，但未来新资产若触发拒绝需人工决定转码或隔离策略。
- R3 真实浏览器自动化与人工浏览器验证本轮均为 `NOT_RUN`；Node 状态机测试不能替代真实媒体元素时序验证。

## 12. Git 变更范围与门禁

起始 HEAD 为 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`。当前改动仍未暂存、未提交、未推送。Git 安全范围应在最终检查中以 `git status --short --untracked-files=all`、`git diff --stat`、`git diff --name-only`、`git diff --check` 和 `git diff --cached --check` 复核。

本修复保持：

- Phase 02 核心媒体代码 0 变更；
- Phase 02 数据库迁移 0 变更；
- Phase 03.0 归档 0 变更；
- Android 与共享契约 0 变更；
- 原始媒体、许可记录和冻结数据集划分未修改；
- `.tools/` 下索引、预览、基准和失败记录不进入 Git。

Phase 03.1.0 总体仍为：

```text
PHASE_03_1_0_STATUS=PARTIAL
R1_VFR_FRAME_ACCURACY_FIX=PASS_CANDIDATE
R2_FRAME_CACHE_INTEGRITY=PASS_CANDIDATE
R3_BROWSER_NAVIGATION_RACE=PASS_CANDIDATE
PHASE_03_1_1=NOT_STARTED
```

完成后停止，等待负责人复核。
