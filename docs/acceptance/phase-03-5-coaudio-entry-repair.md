# Phase 03.5 CoAudio 入场修复

2026-12-07，Asia/Shanghai

```text
PHASE_03_4_STATUS=PASS_WITH_APPROVED_SCOPE
PHASE_03_5_AUTHORIZATION=APPROVED
```

负责人已书面审查 Phase 03.4 公共 R4 并授予条件启动权限。CoAudio 发布补丁
`coframe.coaudio/v0.1.1`。原 v0.1 配置、实验文件及 R4 ZIP 保留原 SHA-256。

- 匹配按左右 PCM 运行段和全局采样锚点构造一对一证据。最低投票、双方锚点数、匹配支持覆盖及比较预算均为门禁。关闭歧义拒绝的消融只返回实验诊断。
- 相对时间全程使用有理数，在与已经绑定源身份的视频原点相减后按共享半远离零规则舍入。全局 PCM 样本从零连续，记录正向缺口、重复、回退与重叠。冲突运行段隔离，保留解码时长、媒体跨度与有效音频时长。
- 指纹 v2 有双端采样索引、峰频率 bin 和相对时间，按有符号整秒控制密度，按真实样本数限制总量。按运行段二分目标范围、固定上限选取，并支持取消与比较预算。旧 v1 可以读取，需要按 v2 重新分析后才可参与可靠匹配。
- 解码在 FFmpeg 滤镜图中显式设置 `asettb=1/16000`，在其后读取 `ashowinfo` PTS 并核对 PCM 格式、帧序与字节数。已有可信帧索引时核对索引摘要、源摘要、流、时间基及首帧 PTS。 [FFmpeg 滤镜文档](https://ffmpeg.org/ffmpeg-filters.html)

## 实测

- CoAudio、CoQuality 和 CoKey 定向及集成测试 71/71 通过，退出码 0。原始初跑 17 通过、1 失败，失败夹具截取了首段的前五块却把下一段设为完整 1 秒后的全局样本索引。本轮纠正合法缺口夹具，并保留单独的错误索引拒绝反例。见 `.tools/phase-03-4-coaudio/entry-initial.junit.xml` 和 `.tools/phase-03-4-coaudio/entry-v011-targeted.junit.xml`。
- 17 个授权来源、11 条音轨、6 个无音轨、1 个静音。9 个来源可提供有时间依据的指纹，共 219,519 个峰及 17,746 条指纹。原烟花样例有 3 次重叠 PTS，4 段均隔离。独立验证逐条检查样本位置、时间、哈希、ID、密度和预算。
- 17 个受控文件、15 个对照，沿用历史预期 14/15。0.3% 变速对照在 0 ms 与 −32 ms 两个偏移上分别有 22 和 20 个独立支持锚点，主次差 9.1%，低于冻结门禁。返回 `AMBIGUOUS`，保留 0 ms 候选，可靠偏移为空。未降低门槛。4 个受控负例或歧义例、6 个作为工程检查的跨来源探针对均未报告可靠匹配。
- 工程运行退出码 0，历时 65.58 s，进程工作集期末约 865 MiB，涵盖所有聚合对象。上轮 R4 331.11 s 与本轮自然分析 26.18 s 属不同运行，保留原数值和配置，未作为严格独立计时基准。
- Ruff、格式和限定范围 mypy 通过。全仓测试、自然同事件多设备准确率、物理低资源设备、Worker、MySQL、FFmpeg 完整发行审计仍未验证。

## 复现

```powershell
.venv/Scripts/python.exe scripts/run_phase034_coaudio.py .tools/phase-03-4-coaudio/entry-v011
.venv/Scripts/python.exe scripts/verify_phase034_coaudio.py .tools/phase-03-4-coaudio/entry-v011 --output .tools/phase-03-4-coaudio/entry-v011-verification.json
.venv/Scripts/pytest.exe -q tests/test_coaudio.py tests/test_coquality.py tests/test_coquality_integration.py tests/test_cokey.py tests/test_cokey_integration.py --junitxml=.tools/phase-03-4-coaudio/entry-v011-targeted.junit.xml
```
