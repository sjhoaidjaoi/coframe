# CoFrame Phase 02.3 验收报告

## 1. 状态与结论

```text
PHASE_02_1_STATUS=PASS
PHASE_02_2_STATUS=PASS
PHASE_02_3_ENGINEERING_STATUS=PASS
PHASE_02_3_REAL_RENDERING_STATUS=PASS
PHASE_02_3_STATUS=PASS
OWNER_FORMAL_ACCEPTANCE=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
REMOTE_CI_STATUS=NOT_RUN
PHASE_02_4_GATE=AUTHORIZED_AFTER_ARCHIVE
```

Phase 02.3 已实现版本化剪辑计划、渲染前验证、统一 CFR 时间线、真实解码裁剪、画面/音频标准化、多素材顺序拼接、H.264/AAC MP4、MySQL 持久化、来源映射、CLI 和本机只读 API。7 个真实授权素材已完成单片段、三设备、横竖屏、长视频、1080p、全来源和重复/重排计划验收。

负责人于 2026-12-02 在 Phase 02.4 正式研发指令中确认功能验收通过，并授权独立归档后启动 Phase 02.4。技术自检时的 `PASS_CANDIDATE` 为历史状态。

## 2. Phase 02.2 归档

Phase 02.2 独立归档提交：

```text
e219811 Archive Phase 02.2 derivative media engine and owner acceptance
```

负责人手动验收记录已写入 [Phase 02.2 报告](phase-02-2-report.md)。性能证据已修正：

- 7 个原件共 `26,740,303` 字节，即 `26.740303 MB` / `25.501540 MiB`；
- 7 个 Proxy 360 共 `18,517,825` 字节，即 `18.517825 MB` / `17.659974 MiB`；
- 总体积降低 `8,222,478` 字节，`30.7494%`；
- 只有 C-01、C-02 两个 HEVC 输入的 H.264 代理大于原件；
- 首次生成总墙钟、强制重建、CPU 利用率和峰值内存缺少可靠证据的项目明确为 `NOT_MEASURED`，不再把缓存命中耗时冒充首次编码。

## 3. 实现架构

| 职责 | 实现 |
| --- | --- |
| 剪辑计划契约 | `contracts/src/coframe_contracts/edit.py` |
| 计划验证 | `backend/src/coframe_backend/media/edit_validator.py` |
| 共享源授权/完整性 | `backend/src/coframe_backend/media/access.py` |
| 全局帧网格和映射 | `backend/src/coframe_backend/media/timeline.py` |
| FFmpeg filtergraph 与结果验证 | `backend/src/coframe_backend/media/edit_engine.py` |
| 持久化编排与缓存 | `backend/src/coframe_backend/media/renders.py` |
| CLI | `backend/src/coframe_backend/media/render_cli.py`、`scripts/render_edit.ps1` |
| 本机只读 API | `backend/src/coframe_backend/media/render_api.py` |
| MySQL 迁移 | `backend/migrations/versions/0004_phase023_edit_render.py` |

现有 `MediaToolRunner`、`MediaProbe`、`MediaValidation`、`MediaStorage`、FFmpeg 锁和 media scope 全部复用，没有建立第二套媒体服务。详细决策见 [ADR-010](../adr/010-phase-023-single-pass-render.md)。

## 4. 剪辑计划与验证

`coframe.edit-plan/v1` 包含：

- 不可变 `plan_id/plan_version`、media scope、有序片段、输出 Profile、音频策略、总时长和当前授权引用；
- 每个片段包含稳定 ID、素材 ID、视频/音频流索引、左闭右开源区间、顺序、原声与音量；
- 输出限定为横/竖 720、横/竖 1080，H.264、`yuv420p`、AAC 48 kHz、明确帧率和 FIT。

验证阶段拒绝非法区间、重复 ID、错误 ordinal、不存在的素材/流、超范围、授权到期/撤回、跨 scope、哈希不一致、HDR、宽色域、复杂 Display Matrix、非法 Profile、过长计划、过多片段和容量不足。错误包含结构化错误码与可理解原因，不会静默跳过错误片段。

示例和字段约束见 [剪辑计划契约](../development/edit-plan-contract.md)。

## 5. 时间线与选帧

计划片段按整数微秒累加。输出边界在统一全局 CFR 网格上只量化一次：

```text
output_frame = round_half_away(time_us * fps_num / (fps_den * 1_000_000))
```

片段首帧采用请求起点处已显示的源帧，片段内部按真实源 PTS 重采样，终点保持右开。VFR 不使用帧号除以名义帧率。极短到无法占一个输出帧的片段明确拒绝。

真实用例的全局时长误差均为 `0 µs`。正常请求边界都没有超过一个 30 fps 输出帧：

- 最大起点边界绝对误差 `30,578 µs`；
- 最大终点边界绝对误差 `32,522 µs`；
- 一个输出帧周期 `33,333 µs`。

每段保存请求/实际边界、首末源帧号/PTS、有理数时基、输出帧区间和误差。该记录允许从成片时间定位到具体原始素材片段，但明确不宣称任意微秒都存在源帧。

## 6. 画面与音频标准化

正式渲染采用单次 filtergraph。视频在解码后按真实 PTS 映射到 CFR；自动归一化旋转，以 SAR 计算显示像素，等比例 FIT 到目标画布，居中黑色补边，输出方形像素、`yuv420p` 和 0° 元数据。未实现 CROP、AI 构图、主体跟踪、复杂 Display Matrix 或 HDR tone-map。

音频与视频使用同一绝对源时段，保留相对起点；单声道上混为双声道，统一 AAC 48 kHz。无音轨或禁用原声会插入等长静音并记录，不冒充源原声。`audio_policy=NONE` 可生成无音轨 MP4。合成同步脉冲原计划在 0.500/2.500 秒，实测视频和音频起点均为 0.500/2.500 秒，内容同步误差 `0.0/0.0 ms`，实际采样数 `144,000`，满足初始 50 ms 目标。

## 7. 色彩策略

- 明确 SDR 和 UNKNOWN 可以进入 SDR/yuv420p 输出；
- UNKNOWN 不会在计划、结果或报告中改标为 BT.709；
- HDR、PQ、HLG、BT.2020 和超过 8 bit 输入在验证阶段拒绝；
- 合成 HDR 拒绝测试通过，不代表真实手机 HDR 已支持；
- 该限制保证不会静默把 HDR 错处理为 SDR 后报告成功。

## 8. 多素材与渲染

选择单次 filtergraph 正式编码，而非逐片段中间文件。原因是本阶段需要顺序硬切换、统一音画参数和可追溯 CFR 时间线，同步场景下单次编码可避免额外有损代际和临时音频边界。代价是当前不能复用已完成片段，失败后整次重试。

支持 H.264/HEVC、CFR/VFR、横竖屏、旋转、不同分辨率、非方形像素、单/双声道、44.1/48 kHz 和无音轨混合。相同原件可在计划中多次引用。没有对异构视频使用 concat demuxer + stream copy。

正式成片只读取原件，不使用 Proxy 360。导出前执行文件存在/大小/SHA-256、FFprobe、视频完整解码、音频完整解码、画布、编码、CFR 帧数、AAC 属性、采样数和全局时长检查。

## 9. MySQL、文件与缓存

开发库与测试库均为：

```text
0004_phase023 (head)
No new upgrade operations detected.
```

新增实体：

- `edit_plans`：8 条不可变真实/性能计划；
- `render_runs`：10 条执行记录，其中 8 条成功、2 条保留的历史失败；
- `render_clip_mappings`：22 条逐片段来源映射。

开发库另有 13 个逻辑素材和 35 个 Phase 02.2 派生对象，原有数据未丢失。`exports/` 有 8 个成功成片文件；一致性检查缺失、损坏、未授权和 orphan 均为 0。

缓存身份包含有序计划、源哈希、输出 Profile、引擎版本、锁定工具链版本和授权引用。重复 B 计划返回同一成片 ID 和 `cache_hit=true`；仅改变片段顺序产生新成片 ID。读取缓存仍重新验证素材授权与文件完整性。

## 10. 存储与安全

- 原件和代理不被修改，原始 7/7 SHA-256 前后一致；
- 输出先写 `temp/`，通过完整验证后以硬链接原子发布到 `exports/`；
- 不向 API 返回绝对路径或对象 Key；
- 客户端只提交逻辑素材 ID，不提交媒体路径、FFmpeg 参数、滤镜或协议；
- API 只接受回环请求，生产环境关闭；
- 计划、源授权、输出读取和缓存命中均检查当前 scope、授权引用与截止时间；
- 失败发布可能留下可检测 orphan，不会被报告为成功或静默删除。

## 11. CLI 与 API

CLI 实际执行通过：`validate`、`render`、`single-clip render`、`list`、`show`、`mapping`、`check`。具体命令见 [渲染指南](../development/render-guide.md)。

本机 API 实际运行于 `127.0.0.1:18723`：

```text
GET /api/v1/renders?limit=100&offset=0
GET /api/v1/renders/{render_id}
GET /api/v1/renders/{render_id}/mapping
GET /api/v1/renders/{render_id}/content
```

8 个成功成片的详情和映射均为 HTTP 200；8/8 Range 请求返回 206 和 32 字节；返回体不含绝对路径、对象 Key、密码或 Token。生产环境禁用或显式关闭测试 API。

## 12. 真实素材结果

验收 scope：`phase-02-1-real-acceptance-20261202`；媒体根：`.tools/phase-02-1-real-acceptance-20261202-media`。当前 manifest 授权和期限在执行前重新检查。

| 用例 | 成片 ID | 输出 | 帧数 | 时长 |
| --- | --- | --- | ---: | ---: |
| A A-01 2–8 s | `01a2353a-0442-7f9e-80b8-2fc8539d7ed6` | 720×1280 | 180 | 6.000 s |
| B A-01/B-01/C-01 | `01a2353a-916a-7481-a047-e0a5794cb9a0` | 1280×720 | 390 | 13.000 s |
| C A-01/B-02/C-02 | `01a2353a-f179-7c7f-b59e-56705c8676ae` | 720×1280 | 270 | 9.000 s |
| D 长视频 30–50 s | `01a2353b-344b-766a-baa7-570591fbbab8` | 1280×720 | 600 | 20.000 s |
| E 1080p 输出 | `01a2353b-8bf2-7085-94ee-4784bb9e7124` | 1920×1080 | 120 | 4.000 s |
| G 全 7 素材 | `01a2353b-e10b-715f-85b5-adf3fb590b8b` | 1280×720 | 315 | 10.500 s |
| F 三片段重排 | `01a2353c-6012-7041-929a-b3b71998c9c4` | 1280×720 | 390 | 13.000 s |

A 使用 A-01 `2–8 s`，保存真实竖屏方向与原声。B 混合 H.264、HEVC、横屏、竖屏和 VFR，输出顺序及边界正确。C 混合横竖屏并生成 720×1280，横屏片段上下补黑边，方向与比例正确。D 从 61.463 秒原件的 30–50 秒生成 20 秒输出。E 的 1920×1080 成片来自真实 1280×720 输入，真实 1080p 手机输入仍待验收。

F 的完全相同计划返回原成片；重排 A/B/C 后生成新成片。G 让全部 7 个唯一真实素材各出现一次。

## 13. 内容、哈希与一致性

对每个输出片段抽取首/中/末帧，并按源 PTS 映射抽取对应源帧。将两端归一化到同一画布后，比较 32×32 灰度签名：

- 最低相似度：`0.974931`；
- 所有用例均通过阈值；
- 每个用例的片段顺序与计划完全一致；
- 视觉接触表保存在 `.tools/phase-02-3-acceptance/frames/`；
- 真实 7 个原件 SHA-256 前后一致；
- 8 个成功成片与 MySQL 引用一致。

原验收 ZIP 中的 `12-consistency.json` 和 `verify-summary.json` 来自同一次早期检查，当时有 9 条渲染记录。随后独立性能实验以新计划首次编码，新增成功记录 `01a23542-5596-7a7b-b713-d9cea7a9aab7`，其后重复请求命中同一记录。最终 CLI 列表、数据库检查与负责人验收均为 10 条（8 条成功、2 条历史失败），含 8 个成片文件和 22 条片段来源映射。原快照保留。2026-12-02 归档时在已授权媒体域重新运行 `python -m coframe_backend.media.render_cli check`，退出码为 0。独立证据 `.tools/phase-02-3-acceptance/12-consistency-final.json` 确认 `render_count=10`、`consistent=true`，`missing`、`invalid`、`unauthorized`、`orphans` 均为空。

该指标用于确定性内容/顺序回归，不等同于感知画质评分或任意场景的视觉等价证明。

## 14. 性能

独立真实 A-01 首次生成：6 秒、180 帧、720×1280、输出 `2,313,911` 字节。

| 阶段 | 实测 |
| --- | ---: |
| 计划验证 | 770 ms |
| 文件准备 | 12 ms |
| FFmpeg 编码 | 3,417 ms |
| 输出完整验证 | 1,630 ms |
| 授权复核 | 716 ms |
| 原子发布 | 7 ms |
| MySQL 写入 | 2 ms |
| 总请求 | 6,608 ms |
| 同计划缓存命中 | 764 ms |

这是一台开发机的单次小样本，不是生产吞吐承诺。CPU 利用率与峰值内存本轮没有可靠采样，明确标为 `NOT_MEASURED`。

## 15. 自动化与工程回归

```text
Python + real MySQL: 113 passed, 0 failed, 0 skipped, exit 0
原有 Phase 02.2 104 项：保留
Phase 02.3 新增：9 项
Ruff format check: 142 files, exit 0
Ruff lint: exit 0
Mypy strict: 49 source files, exit 0
PowerShell 5.1: 18 scripts parsed, exit 0
FFmpeg lock/capability: PASS, exit 0
FFmpeg synthetic smoke: PASS, exit 0
Android assembleDebug/lintDebug: BUILD SUCCESSFUL, exit 0
Android JVM: 5 passed, 0 failed, 0 skipped
MySQL dev/test: 0004_phase023, no schema drift
Requirements: 118/118, missing 0, extra 0
Secret scan: no tracked .env or obvious credential assignment
Git diff --check: exit 0
```

既有 `StarletteDeprecationWarning` 保留。此前历史文档检查在工作树上因 Phase 00 的空业务目录断言退出 1。归档新增 `scripts/check_docs.ps1` 作为持续检查入口，保留文件、Markdown 本地链接、需求追踪、官方材料哈希和设计检查。原 `scripts/check_phase00_docs.ps1` 默认仍执行 Phase 00 快照的空目录检查。

归档复跑 `scripts/run_backend_tests.ps1 -Integration -v` 在隔离的真实 MySQL 测试库通过 113 项、1 条既有警告，退出 0。完整日志和退出码保存在本机 `.tools/phase-02-3-acceptance/archive-pytest-retry.txt`。首次受限环境无法读取本机测试配置，退出 2，对应日志同目录下的 `archive-pytest.txt`。归档复跑 Ruff lint、Ruff format（142 个文件）和 Mypy strict（49 个源文件）均退出 0。

## 16. 边界与失败测试

已实际覆盖：

- CFR/VFR、非零起点、首部异常、负 DTS、非关键帧范围；
- 极短片段拒绝、临近末尾范围、同素材重复和非连续范围；
- H.264/HEVC 混合、横竖屏、0/90/-90/180 旋转、SAR/FIT；
- 单/双声道、44.1/48 kHz、无音轨补静音、音画脉冲同步；
- MOV、合成 1080p 输入和真实 720p→1080p 输出；
- HDR 拒绝、损坏源、损坏成片、跨 scope、到期、隔离和错误流；
- 非法契约、版本冲突、超时、数据库发布失败、orphan 检测和并发生成；
- HTTP 范围读取与浏览器播放/拖动。

## 17. 已知限制与风险

- 同步渲染在存储锁和数据库事务边界内执行，不提供 Phase 02.4 所需的异步租约、进度、取消和分段恢复。
- 当前只支持单主视频轨、硬切换、基础原声和 FIT；不支持字幕、复杂转场、多轨混音或智能构图。
- 真实 HDR、真实 MOV、真实无音轨和真实 1080p 手机素材仍未覆盖；合成测试不能替代真实设备矩阵。
- 浏览器 Chromium 播放已经通过，但 Android Media3 真机和两端视口/seek 一致性属于 Android 阶段。
- 灰度首/中/末帧核验是内容顺序回归指标，不是通用画质或语义正确性证明。
- 本地 media scope 不是正式项目权限体系；Phase 08 必须接入 Project、成员和撤回传播。
- 未运行远程 CI、Linux/Docker；FFmpeg GPL/source offer、H.264/AAC 专利与公开发行策略仍待后续审查。

## 18. 变更文件

新增：

- `contracts/src/coframe_contracts/edit.py`
- `backend/src/coframe_backend/media/access.py`
- `backend/src/coframe_backend/media/edit_engine.py`
- `backend/src/coframe_backend/media/edit_validator.py`
- `backend/src/coframe_backend/media/reference.py`
- `backend/src/coframe_backend/media/renders.py`
- `backend/src/coframe_backend/media/timeline.py`
- `backend/src/coframe_backend/media/render_api.py`
- `backend/src/coframe_backend/media/render_cli.py`
- `backend/migrations/versions/0004_phase023_edit_render.py`
- `backend/tests/test_edit_plan.py`
- `scripts/render_edit.ps1`
- `scripts/check_docs.ps1`
- `docs/adr/010-phase-023-single-pass-render.md`
- `docs/development/edit-plan-contract.md`
- `docs/development/exact-render.md`
- `docs/development/render-guide.md`
- `docs/acceptance/phase-02-3-report.md`

修改：

- `AGENTS.md`、`README.md`
- `backend/src/coframe_backend/config.py`
- `backend/src/coframe_backend/db/models.py`
- `backend/src/coframe_backend/errors.py`
- `backend/src/coframe_backend/main.py`
- `backend/src/coframe_backend/media/derivatives.py`
- `backend/src/coframe_backend/media/runner.py`
- `backend/src/coframe_backend/media/storage.py`
- `backend/tests/test_media_mysql_integration.py`
- `contracts/src/coframe_contracts/__init__.py`
- `docs/04-system-architecture.md`
- `docs/05-database-design.md`
- `docs/06-data-contracts.md`
- `docs/07-media-pipeline.md`
- `docs/08-technology-selection.md`
- `docs/09-privacy-and-licensing.md`
- `docs/10-risk-register.md`
- `docs/11-development-roadmap.md`
- `docs/12-testing-strategy.md`
- `docs/14-requirements-traceability.md`
- `scripts/check_phase00_docs.ps1`

`.tools/phase-02-3-acceptance/` 全部被 Git 忽略，不进入提交。

## 19. 负责人手动验收

负责人核验了报告、29 份 ZIP 证据、真实成片、API、CLI 和 Git 记录，确认以下结果。

1. A 的 2–8 秒裁剪生成 6 秒竖屏成片，声音正常。
2. B 的三设备成片长 13 秒，顺序和声音正确，拖动到 5 秒及 10 秒可继续播放。两份接触表检查通过，映射区间依次为 0–4、4–9、9–13 秒且帧区间连续。Range 请求返回 HTTP 206 和 32 字节。
3. C 的 9 秒竖屏成片中，横屏片段上下补边，方向和比例正确。
4. D 的 30–50 秒裁剪生成 20 秒成片，内容和声音正常。
5. E 的 1920×1080、4 秒成片播放正常。
6. G 的 10.5 秒成片顺序正确，7 个真实素材均出现。
7. 8 个成片详情、映射和 Range 请求均通过；最终 CLI 一致性及 Git 历史通过。

本机复验入口见 [渲染指南](../development/render-guide.md)。真实画面和授权清单继续在本地保管。

## 20. 正式结论

Phase 02.3 负责人功能验收状态为 `PASS`。完整真实媒体兼容性仍为 `PARTIAL`。0 ms 音画同步误差仅适用于有已知脉冲基准的合成测试。CPU 和峰值内存仍为 `NOT_MEASURED`。
