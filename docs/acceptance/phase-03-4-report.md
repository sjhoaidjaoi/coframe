# 同幕 CoFrame Phase 03.4 CoAudio 工程验收报告

日期：2026-12-06  
算法版本：`coframe.coaudio/v0.1`  
状态：`OWNER_REVIEW_REQUIRED`  
Phase 03.5：`NOT_GRANTED`

## 1. 范围与结论

Phase 03.4 已实现自主 CoAudio 音频特征与鲁棒局部时间指纹：

- 有界 FFprobe/FFmpeg 音频探测与 16 kHz 单声道 PCM 解码；
- 每个连续 PCM 运行段的精确有理 PTS 与真实样本索引映射；
- 短时 RMS、峰值、静音、削波、过零率、谱质心、带宽、通量、平坦度和频带能量；
- 自适应噪声底、局部时频显著峰、频带配额、确定性哈希、密度和重复抑制；
- 局部共同哈希偏移投票、主次候选、有效重叠、覆盖和周期歧义；
- 真实授权音频普查、受控鲁棒性、基线与消融、异常/取消/资源测试；
- 版本化 `AudioFeature`、`PcmClockRun`、指纹对象与匹配诊断。

工程结论为 `PASS_WITH_RECORDED_LIMITATIONS`。这不代表自然多设备同步准确率、自然事件关系或产品 Worker/MySQL 集成已经完成。

## 2. 精确时间映射

默认输出为 16 kHz、单声道、`s16le`。保留：

- asset/source SHA-256、音轨索引、原始 codec/采样率/声道/layout；
- 源流首 PTS、时基、`start_time`、容器起始时间；
- 第一个音频 packet PTS/DTS 和 packet 时基；
- 第一个真实解码样本 PTS；
- 视频首 PTS、时基与统一视频原点；
- PCM 运行段 ID、首/末样本索引、相对时间及缺口前状态；
- 重采样、下混、AAC priming 和 edit-list/容器偏移证据。

每个运行段采用

```text
time(k) = pcm_start_pts * pcm_time_base + (k - k0) / 16000
```

不假定音频从 0 秒开始，不用裸管道累计样本数替代源 PTS。PTS 不连续时开新运行段，STFT 和指纹目标配对不跨段。负相对时间合法；缺口不填零。

## 3. 自主指纹与匹配

默认窗长 1024、hop 256。对数功率谱使用局部稳健中位数噪声底和白化显著性；每个 8 频带至多两个峰。锚点与 200–1600 ms 内目标配对，量化频率和 hop 时间差，并以版本、锚/目标频带和频率差共同计算 SHA-256 前 64 bit。

密度上限 60 fingerprints/s。生成时先收集每秒候选，再在该秒内均匀抽样；重复哈希有限制。局部匹配把共同哈希左右锚点时间差投到 20 ms 桶，输出投票、唯一锚点、覆盖、主次差异和可靠性。

`MATCHED` 只表示局部偏移证据；`event_relationship_claim` 固定为 `NOT_EVALUATED`。周期声、同背景音乐、低覆盖和竞争偏移返回 `AMBIGUOUS`。

## 4. 真实授权音频普查

结果：`.tools/phase-03-4-coaudio/run-r4/summary.json`

| 项 | 数量 |
| --- | ---: |
| 既有授权来源 | 17 |
| 可解码音轨来源 | 11 |
| 无音轨 | 6 |
| 可解码但数字静音 | 1 |
| 有效指纹来源 | 10 |
| 自然分析窗 | 41,342 个 16 ms STFT 窗 |
| 实际 PCM 样本 | 10,593,656 |
| 自然时频峰 | 241,455 |
| 自然指纹 | 19,740 |
| 自然算法/解码累计时间 | 331.110 s |

Hoian 虽有 Vorbis 音轨，但完整 PCM 为数字静音，因此明确返回 `SILENCE`，未生成虚假指纹。6 个来源无音轨，返回 `NO_AUDIO`。

现有冻结 manifest 只有文件级影音许可，没有每首音乐或第三方声音的独立署名字段。10 个来源只按文件级许可进行本地工程实验；公开再分发结论仍为 `AUDIO-RIGHTS-TRACK-CREDIT-01` OPEN。

未找到可信同事件、多设备原始公开录音。没有把同一原音加工件冒充多设备实验；自然多设备准确率为 `NOT_CLAIMED`。

## 5. 受控鲁棒性

合法基础：`pub-commons-maasai-market` 的 30 秒授权音频。全部由 FFmpeg 生成并重新以 CoAudio 解码，记录实际源 codec、采样率、声道、首样本 PTS 和新指纹数量。全部标记为 `CONTROLLED_AUDIO_VARIANT`，不是自然多设备素材。

受控文件 17 个，覆盖：

- 相同输入、负增益、正偏移、裁剪；
- EQ、混响、加性噪声；
- 22.05 kHz 单声道重采样、AAC 96 kbps；
- 1 秒缺失、轻微 1.003× 变速；
- 数字静音、无关噪声、周期机械声、相同背景音乐不同片段。

15 个比较对全部通过。10 个已知应匹配对的偏移/状态全部正确：

| 变换 | CoAudio 状态 | 偏移 | 绝对误差 |
| --- | --- | ---: | ---: |
| 相同 | MATCHED | 0 ms | 0 |
| -12 dB | MATCHED | 0 ms | 0 |
| +3.25 s | MATCHED | 3248 ms | 2 ms |
| EQ | MATCHED | 0 ms | 0 |
| 混响 | MATCHED | 0 ms | 0 |
| 1.003× | MATCHED | 0 ms | 0 |
| -5 s 裁剪 | MATCHED | -5008 ms | 8 ms |
| 重采样 | MATCHED | 0 ms | 0 |
| AAC | MATCHED | 0 ms | 0 |
| 加性噪声 | MATCHED | 0 ms | 0 |

1 秒缺失输入得到主偏移 0 ms，同时暴露片段内部竞争偏移；数字静音为 `NO_FINGERPRINT`；无关噪声为 `AMBIGUOUS/INSUFFICIENT_LOCAL_SUPPORT`，未虚假 `MATCHED`；周期声和同背景音乐不同片段均为 `AMBIGUOUS`。负/歧义样例的未支持匹配声明数为 0。

证据：`.tools/phase-03-4-coaudio/run-r4/controlled-results.json`

## 6. 基线与消融

同输入、相同 PCM 和时间映射下实现：

- RMS 能量相关；
- 频带谱向量相关；
- 固定绝对峰值阈值配对；
- 自适应噪声底开关；
- 每频带峰数限制开关；
- 重复哈希抑制开关；
- 歧义拒绝开关。

100 ms 级别的已知偏移上，三个基线与 CoAudio 均成功；周期、同背景音乐和无关声场景中三者均不能单独消除事件关系歧义。CoAudio 的工程作用是保留局部源时间、显著峰/哈希结构、竞争偏移和拒绝理由，而不是通过刻意弱化基线获得优势。未观察到对所有信号质量都占优的证据。

## 7. 边界、取消与资源

定向测试覆盖：

- 无音轨、纯静音、全零、极短音频；
- 双音轨选择、原始采样率/声道、AAC priming、edit-list 信息；
- 音视频首 PTS 不同、负相对时间、重采样；
- PCM 缺口、重复/异常 PTS、不跨运行段；
- 密度上限、确定性、相同/无关音频、周期歧义、短/长重叠；
- 配置不一致、非有限浮点、错误/损坏媒体、未授权音轨；
- 有界缓冲与解码取消后 FFmpeg 子进程释放。

最终 17 源与受控工程进程墙钟约 531.537 s；进程工作集 60,100,608 B → 938,532,864 B。该聚合值包含同时保留的 19,740 个自然指纹和受控对象，不是单流 PCM/STFT 缓冲量。物理低端 CPU、长时和并发内存在 Phase 12 验证。

## 8. 独立验证

验证文件：`.tools/phase-03-4-coaudio/verification-r4.json`

```text
status=PASS
inventory_sources=17
audio_tracks=11
no_audio_sources=6
digital_silence_sources=1
natural_audio_results=11
natural_peaks=241455
natural_fingerprints=19740
controlled_files=17
controlled_pairs=15
controlled_pairs_failed=0
```

验证逐指纹检查：

- PCM clock run 样本范围；
- 峰值源样本索引与 PTS 相对时间；
- 指纹锚点运行段；
- 全段 60/s 密度；
- 受控文件 SHA-256；
- 负面/歧义结果无 `MATCHED`；
- Phase 03.3 R4 归档未改变。

定向回归为 81 passed、0 failed、0 skipped，原始 JUnit 和脱敏 JUnit 均保留。全仓收集到 573 项，但一次完整运行超过 8 分钟仍无阶段输出，已终止；该项记为 `NOT_RUN`，不据此宣称全仓回归通过。Ruff 全仓检查、Ruff 格式检查和 32 个受影响源码范围 Mypy 均为 `PASS`。

## 9. 失败迭代与修复记录

保留目录：

- `run-r1`、`run-r2`：FFmpeg `lavfi` 白名单生成失败；
- `run-r3`：密度策略按秒消耗秒首预算，真实 +3.25 秒偏移被伪相关峰淹没；
- `run-r4`：改为秒内均匀抽样、增强哈希上下文、以唯一哈希多样性判断周期歧义，受控 15/15 通过。

该缺陷登记为 `COAUDIO-HASH-DENSITY-01`，已有反例和真实受控回归后才关闭。

## 10. 未验证与停止条件

- 无自然可信多设备原始录音，自然多设备偏移召回/误匹配率 `NOT_CLAIMED`；
- 无 ASR、说话人身份、音乐识别或语义事件图；
- 无 Worker/MySQL 持久化、撤回传播、Android 音频页面；
- 无物理低端 CPU/内存、长时浸泡或最低配置认证；
- 独立音轨/音乐署名与公开再分发仍需审查；
- FFmpeg 完整静态依赖与发行许可审计继续 `OPEN/BLOCKED`。

```text
PHASE_03_3_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_4_AUTHORIZATION=APPROVED
PHASE_03_4_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_5_AUTHORIZATION=NOT_GRANTED
```

不自行启动 Phase 03.5。

## 11. 公共审查归档

```text
ZIP=.tools/phase-03-4-coaudio/phase-03-4-coaudio-public-r4.zip
HASH_SIDECAR=.tools/phase-03-4-coaudio/phase-03-4-coaudio-public-r4.zip.sha256
MANIFEST=SHA256-MANIFEST.json
```

容器摘要写入容器外 sidecar，避免文档引用自身 ZIP 导致摘要递归变化。ZIP 含 66 个清单文件和清单自身，不含 `.wav/.m4a/.webm/.mp4/.mov/.jpg/.png/.flac/.ogg`、原始媒体、联系表、`__pycache__`、用户目录或本机名。ZIP 内每个文件均按清单重新计算 SHA-256 通过。

早期 r1 因目标父目录未建立而缺少 CoKey 契约；r2/r3 因在文档最终收口前生成而过期。三者均明确排除，不作为验收件。
