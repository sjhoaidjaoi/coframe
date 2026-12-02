# CoFrame Phase 02.0 真实素材验收报告

## 1. 状态

```text
AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=PASS
REAL_MEDIA_FULL_MATRIX_STATUS=PARTIAL
PHASE_02_1_GATE=AUTHORIZED
```

> Phase 02.1 新增逐文件拍摄者授权门禁。本报告保留 Phase 02.0 历史只读审计事实；在新门禁下，拍摄者授权未知的文件不得进入正式导入，因此当前导入基线另见 [Phase 02.1 验收报告](phase-02-1-report.md)。

本轮在首轮 6 个唯一真实文件基础上，重新扫描负责人补充素材，新增 1 个唯一长视频。当前共 9 个物理 MP4、7 个 SHA-256 唯一文件。7 个视频流和 7 个现有音轨全部完整解码成功，所有原文件在分析前后哈希不变。

授权真实素材基线满足 Phase 02.1 启动基础条件；MOV、HDR、无音轨和不同编码分辨率等完整兼容场景仍需后续阶段补齐。

## 2. 授权、来源和使用边界

| 项目 | 负责人确认 | 本报告状态 |
| --- | --- | --- |
| 设备映射 | A/B/C 为三台独立手机 | CONFIRMED |
| A/B 处理状态 | 原始文件 | CONFIRMED |
| 拍摄者授权 | 未逐文件明确；未知素材必须排除 | PARTIAL / PER-ASSET REQUIRED |
| 参与者同意 | 已获得内部测试同意 | GRANTED |
| 内部研发/测试授权 | 已获得 | GRANTED |
| 公开展示 | 未提供授权，且要求不擅自公开 | NOT_GRANTED_IN_THIS_RECORD |
| 公开数据集分发 | 未提供授权，且禁止外部上传/提交 Git | NOT_GRANTED_IN_THIS_RECORD |
| 保留期限 | 项目研发及竞赛结束后 30 天，授权撤回时提前停止 | CONFIRMED |

允许用途仅为内部研发和测试。没有把负责人对内部使用的授权扩大成公开展示或公开数据集分发授权。

`Phone_A/B/C` 为匿名设备标签，不代表序列号、型号、账号或可识别个人。`extra/d74...` 新增长视频未映射到 A/B/C，登记为 `UNMAPPED`。

## 3. 文件扫描与去重

扫描目录：

```text
C:\Users\wangiii\Desktop\coframe-test-media
```

| 项 | 结果 |
| --- | ---: |
| 物理文件数 | 9 |
| SHA-256 唯一数 | 7 |
| 扩展名 | `.mp4` × 9 |
| 物理总大小 | 33,526,005 bytes |
| 唯一文件总大小 | 26,740,303 bytes |
| manifest 授权文件 | 9 |
| manifest 外文件 | 0 |

### 3.1 匿名编号映射

| 素材 ID | 相对路径 | 设备 | 原始状态 |
| --- | --- | --- | --- |
| REAL-PHONE_A-01 | `Phone_A/a151149fdc453733694d4f1b87356296.mp4` | PHONE_A | OWNER_CONFIRMED_ORIGINAL |
| REAL-PHONE_A-02 | `Phone_A/f71940080bb2d41aa2d351235573fd8e.mp4` | PHONE_A | OWNER_CONFIRMED_ORIGINAL |
| REAL-PHONE_B-01 | `Phone_B/45484fdeca229522755ad88586645963.mp4` | PHONE_B | OWNER_CONFIRMED_ORIGINAL |
| REAL-PHONE_B-02 | `Phone_B/ab1df4f579650f5ce02a570ff510ab54.mp4` | PHONE_B | OWNER_CONFIRMED_ORIGINAL |
| REAL-PHONE_C-01 | `Phone_C/24e05920b9704ef61c528b991c2a9b1f.mp4` | PHONE_C | UNKNOWN |
| REAL-PHONE_C-02 | `Phone_C/ff974a0cd08fe1fe02279ed73139fe28.mp4` | PHONE_C | UNKNOWN |
| REAL-EXTRA-01 | `extra/d74a919fd95a900e2761218e7c606c9d.mp4` | UNMAPPED | UNKNOWN |

### 3.2 重复文件

以下 `extra/` 文件分别与 `Phone_A/` 文件字节一致，不重复计入唯一覆盖：

- `extra/a151149fdc453733694d4f1b87356296.mp4`
- `extra/f71940080bb2d41aa2d351235573fd8e.mp4`

## 4. 文件与编码属性

| 素材 ID | 大小 bytes | SHA-256 | 容器 | 视频 | 音频 |
| --- | ---: | --- | --- | --- | --- |
| REAL-PHONE_A-01 | 3,382,428 | `d28401f91b308f9a40ecebaa55fea069b68841d027ad11b5714dbc9b662eaa54` | MP4 | H.264 High | AAC |
| REAL-PHONE_A-02 | 3,403,274 | `9b7dad2b6ed970017065edb848af83a98b286011d40e1ef3c9a6aee90d930af1` | MP4 | H.264 High | AAC |
| REAL-PHONE_B-01 | 3,359,655 | `e793238a9809a48836f94c5bbf32d3bddcc7a4931cce09c57c13be2f7a61147d` | MP4 | H.264 High | AAC |
| REAL-PHONE_B-02 | 3,392,460 | `86d4ea8ef549d35a4031451178044aefbe89bb7ad2ed956a54a32a28469cd886` | MP4 | H.264 High | AAC |
| REAL-PHONE_C-01 | 1,659,850 | `17c36115f0bbea13da7c7cecdeb6af7e84d174fa65623905efcac58d00be7e91` | MP4 | HEVC Main | AAC |
| REAL-PHONE_C-02 | 1,820,438 | `36b66978a290d1bf66589765017505b8a8b7b54db916845b0d5f3336c0d5d55d` | MP4 | HEVC Main | AAC |
| REAL-EXTRA-01 | 9,722,198 | `15cdac0a3176d879e7b358e8e8d6c048a83739dcef5ef13216970707767544ef` | MP4 | H.264 High | AAC |

所有文件的 major brand 为 `isom` 或 `mp42`，因此是 MP4；没有真实 MOV 文件。

## 5. 分辨率、方向和 Display Matrix

| 素材 ID | 编码分辨率 | Rotation | Display Matrix | 显示尺寸/方向 |
| --- | --- | ---: | --- | --- |
| REAL-PHONE_A-01 | 1280×720 | -90° | 有 | 720×1280 竖屏 |
| REAL-PHONE_A-02 | 1280×720 | 0° | 无 | 1280×720 横屏 |
| REAL-PHONE_B-01 | 1280×720 | 0° | 无 | 1280×720 横屏 |
| REAL-PHONE_B-02 | 1280×720 | -90° | 有 | 720×1280 竖屏 |
| REAL-PHONE_C-01 | 720×1280 | 0° | 无 | 720×1280 竖屏 |
| REAL-PHONE_C-02 | 1280×720 | 0° | Ambient viewing environment，无 Rotation | 1280×720 横屏 |
| REAL-EXTRA-01 | **1280×720** | 0° | 无 | 1280×720 横屏 |

编码分辨率和显示方向已分开处理。A-01、B-02 是横向编码像素配合 -90° Display Matrix 显示为竖屏。

负责人已确认接受新增长视频实际为 **1280×720**，不要求重新采集。本报告严格记录实际值，`1920×1080` 仍为 `NOT_COVERED`，并进入 Phase 02.4 的多分辨率和长视频验收。

## 6. 时间、PTS、DTS 和 Cadence

| 素材 ID | 时长 s | 帧数 | avg/r fps | 视频 time_base | 音频 time_base | Cadence |
| --- | ---: | ---: | --- | --- | --- | --- |
| REAL-PHONE_A-01 | 16.298 | 490 | 30.070963 / 30 | 1/90000 | 1/48000 | 名义 CFR* |
| REAL-PHONE_A-02 | 16.405 | 493 | 30.070571 / 30 | 1/90000 | 1/48000 | 名义 CFR* |
| REAL-PHONE_B-01 | 15.7049 | 472 | 30.054314 / 30 | 1/90000 | 1/48000 | VFR |
| REAL-PHONE_B-02 | 16.234 | 487 | 30.072454 / 30 | 1/90000 | 1/48000 | 名义 CFR* |
| REAL-PHONE_C-01 | 15.633333 | 468 | 29.936034 / 30 | 1/600 | 1/44100 | VFR |
| REAL-PHONE_C-02 | 15.5 | 462 | 29.806452 / 30 | 1/600 | 1/44100 | VFR |
| REAL-EXTRA-01 | 61.46322 | 1843 | 30 / 30 | 1/90000 | 1/44100 | 严格 CFR |

`*` A-01、A-02、B-02 的首帧时间戳出现约 11µs 极小间隔；排除该预卷/重复时间戳后其余间隔稳定。该情况不冒充严格 CFR。

首末 PTS/DTS：

| 素材 ID | 首帧 PTS | 末帧 PTS | 首包 DTS | 末包 DTS |
| --- | ---: | ---: | ---: | ---: |
| REAL-PHONE_A-01 | 0.0 | 16.261456 | 0.0 | 16.261456 |
| REAL-PHONE_A-02 | 0.0 | 16.361433 | 0.0 | 16.361433 |
| REAL-PHONE_B-01 | 0.0 | 15.670422 | 0.0 | 15.670422 |
| REAL-PHONE_B-02 | 0.0 | 16.160889 | 0.0 | 16.160889 |
| REAL-PHONE_C-01 | 0.0 | 15.600000 | -0.100000 | 15.500000 |
| REAL-PHONE_C-02 | 0.0 | 15.466667 | -0.133333 | 15.333333 |
| REAL-EXTRA-01 | 0.0 | 61.400000 | -0.100000 | 61.300000 |

所有容器和流起点时间为 0；负 DTS 来自 B 帧重排，不是负显示起点。

实际新增长视频帧间隔为 0.033333—0.033334 秒，共 1843 帧，无异常间隔，因此是真实严格 CFR 覆盖。

## 7. 像素格式、色彩和 HDR

| 素材 ID | Pixel/位深 | Range | Color Space | Transfer | Primaries | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| REAL-PHONE_A-01 | yuv420p/8 | tv | bt470bg | UNKNOWN | UNKNOWN | UNKNOWN |
| REAL-PHONE_A-02 | yuv420p/8 | tv | bt470bg | UNKNOWN | UNKNOWN | UNKNOWN |
| REAL-PHONE_B-01 | yuv420p/8 | tv | bt470bg | UNKNOWN | UNKNOWN | UNKNOWN |
| REAL-PHONE_B-02 | yuv420p/8 | tv | bt470bg | UNKNOWN | UNKNOWN | UNKNOWN |
| REAL-PHONE_C-01 | yuv420p/8 | tv | bt709 | bt709 | bt709 | SDR |
| REAL-PHONE_C-02 | yuv420p/8 | tv | bt709 | bt709 | bt709 | SDR |
| REAL-EXTRA-01 | yuv420p/8 | tv | bt709 | bt709 | bt709 | SDR |

判定规则优先检查 PQ/HLG transfer，再结合 primaries、位深和色彩范围。A/B 色彩关键字段缺失，保留 `UNKNOWN`；没有把 8-bit 自动冒充 SDR。本批无确认 HDR。

## 8. 音频

| 素材 ID | 编码 | 采样率 | 声道 | 音频时长 |
| --- | --- | ---: | ---: | ---: |
| REAL-PHONE_A-01 | AAC | 48,000 | 2 stereo | 16.298 |
| REAL-PHONE_A-02 | AAC | 48,000 | 2 stereo | 16.405 |
| REAL-PHONE_B-01 | AAC | 48,000 | 2 stereo | 15.680 |
| REAL-PHONE_B-02 | AAC | 48,000 | 2 stereo | 16.234 |
| REAL-PHONE_C-01 | AAC | 44,100 | 1 mono | 15.600 |
| REAL-PHONE_C-02 | AAC | 44,100 | 2 stereo | 15.466667 |
| REAL-EXTRA-01 | AAC | 44,100 | 1 mono | 61.463220 |

7 个唯一素材均有音轨；本批没有真实无音轨样本。

## 9. 完整解码与哈希一致性

命令：

```powershell
ffmpeg -hide_banner -nostdin -v error -xerror -i <file> -map 0:v:0 -f null -
ffmpeg -hide_banner -nostdin -v error -xerror -i <file> -map 0:a:<index> -f null -
```

| 素材 ID | 视频退出码/耗时 | 音频退出码/耗时 | stderr | 原哈希不变 |
| --- | --- | --- | --- | --- |
| REAL-PHONE_A-01 | 0 / 323ms | 0 / 96ms | 无 | PASS |
| REAL-PHONE_A-02 | 0 / 194ms | 0 / 80ms | 无 | PASS |
| REAL-PHONE_B-01 | 0 / 226ms | 0 / 95ms | 无 | PASS |
| REAL-PHONE_B-02 | 0 / 252ms | 0 / 103ms | 无 | PASS |
| REAL-PHONE_C-01 | 0 / 290ms | 0 / 92ms | 无 | PASS |
| REAL-PHONE_C-02 | 0 / 275ms | 0 / 98ms | 无 | PASS |
| REAL-EXTRA-01 | 0 / 481ms | 0 / 102ms | 无 | PASS |

7 个视频和 7 个现有音轨均完整解码，无超时或错误。该结果不代替正式 API、Worker、代理、裁剪、拼接或导出链路验收。

## 10. 覆盖矩阵

| 场景 | 状态 | 说明 |
| --- | --- | --- |
| H.264 | PASS | 5 个唯一真实文件 |
| HEVC | PASS | 2 个唯一真实文件 |
| MP4 | PASS | 7 个唯一真实文件 |
| MOV | NOT_COVERED | Phase 02.4 前补充 |
| 横屏 | PASS | 4 个唯一文件 |
| 竖屏 | PASS | 3 个唯一文件 |
| Rotation/Display Matrix | PASS | A-01、B-02 为 -90° |
| 严格 CFR | PASS | REAL-EXTRA-01 实测 |
| VFR | PASS | B-01、C-01、C-02 实测 |
| 名义 CFR | PARTIAL | 3 个样本只排除开头时间戳异常后稳定 |
| SDR | PASS | C-01、C-02、EXTRA-01 |
| HDR | NOT_COVERED | Phase 02.2 制定支持和降级策略 |
| 有音频 | PASS | 7 个唯一文件 |
| 无音频 | NOT_COVERED | 现有合成无音轨测试继续有效 |
| 多设备 | PASS | 负责人确认三台独立手机 |
| 原始相机文件 | PARTIAL | A/B 确认原始；C/EXTRA 为 UNKNOWN |
| 不同编码分辨率 | NOT_COVERED | 只有 720p 级编码尺寸 |
| 1080p | NOT_COVERED | 新增长视频实际为 1280×720 |
| 1—3 分钟长视频 | PASS | 新增 61.463 秒真实长视频 |
| 正式媒体引擎 | NOT_IMPLEMENTED | 不属于 Phase 02.0 |

## 11. 来源标记说明

A/B 文件的 MP4 `encoder` 标签为 `Lavf58.20.100`。该标签可能表示重新封装或处理，但单凭它不能证明视频必然重新编码。负责人已明确确认 A/B 文件为原始文件；本报告保留这一确认，同时保留容器标签作为审计事实。

C 与新增 extra 文件没有负责人明确的“原始文件”声明，因此 `original_status=UNKNOWN`，不把它们冒充原始相机输出。

## 12. 实际命令与退出码

本轮通过 Windows PowerShell 5.1 调用项目审计 wrapper：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts/media_audit/audit_media.ps1 `
  -MediaRoot "C:\Users\wangiii\Desktop\coframe-test-media" `
  -Manifest ".tools/real-media-audit/manifest-authorized.json" `
  -Output ".tools/real-media-audit/phase-02-0-authorized-20261201T112142Z.json"
```

退出码：0。

审计内部命令：

- 7 × base FFprobe：退出码 0；
- 7 × frame-timestamp FFprobe：退出码 0；
- 7 × packet/PTS FFprobe：退出码 0；
- 7 × 视频完整解码：退出码 0；
- 7 × 音频完整解码：退出码 0；
- 总计 35 个媒体工具命令，全部退出码 0。

参数安全测试：

- 输出放在只读媒体根内：退出码 1，未创建文件；
- 缺少 `-MediaRoot`：退出码 1，未运行。

完整参数、耗时、stderr、哈希和逐帧时间间隔摘要保存在 Git 忽略的审计 JSON。

## 13. 阶段门禁与后移测试

负责人已批准拆分门禁，详见 [ADR-007](../adr/007-phase-02-acceptance-gates.md)。

Phase 02.1 基础条件已满足：

- 工具链 PASS；
- 合成 smoke PASS；
- 工程回归 PASS；
- 来源明确且获内部授权；
- 真实导入探测和完整解码 PASS；
- A/B 原始视频通过；
- 存储、配额和内研许可边界明确。

因此：

```text
PHASE_02_1_GATE=AUTHORIZED
```

后续必补：

| 场景 | 负责阶段 |
| --- | --- |
| 真实 MOV、1080p/多分辨率、正式长视频处理 | Phase 02.4 |
| HDR 支持/限制/拒绝策略 | Phase 02.2 |
| 真实/派生无音轨 | Phase 02.1/02.2 |
| 严格 CFR 算法和更多真实 cadence | Phase 02.1/02.4 |
| 多设备独立性、来源和可靠时间参考 | Phase 04 |

## 14. 风险

- 拍摄者授权尚未逐文件明确，Phase 02.1 不得读取未知授权素材；
- C 和 extra 原始状态未知；
- 负责人已接受新增长视频实际为 720p；1080p 仍不属于本轮覆盖；
- MOV、HDR、无音轨、1080p 和多分辨率未覆盖；
- 完整解码不代表媒体 API/Worker/代理/裁剪/拼接/导出已实现；
- 真实基线 PASS 不代表完整兼容矩阵 PASS。

项目负责人已通过 Phase 02.1 正式指令完成授权。真实素材仍不得公开、上传外部服务或提交 Git，且拍摄者授权未知项不得进入 Phase 02.1 导入。
