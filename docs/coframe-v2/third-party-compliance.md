# 第三方代码、模型与素材许可审核

更新日期：2026-12-09

## 1. 总结

FreeCut 的主代码是 MIT，可以复用和二次开发，但“代码 MIT”不等于浏览器自动下载的模型、字体、音乐、模板、图标和品牌素材都可以商用。

R00.1 的发布结论：

- FreeCut 源码：`ACCEPTED_WITH_NOTICE`
- FreeCut 品牌与截图：仅开发审计使用；正式产品必须改用 CoFrame 品牌
- MusicGen Small：`BLOCKED_FOR_COMMERCIAL_RELEASE`；CoFrame 模式运行时、缓存、UI 和构建已隔离
- CLAP：`UNVERIFIED`；CoFrame 模式已禁用并降级
- LFM 2.5 VL：`POLICY_REVIEW_REQUIRED`
- Supertonic TTS：`UNVERIFIED`
- MOSS TTS：`UNVERIFIED`
- 其余已登记模型：按对应 Apache-2.0、MIT、CC BY 4.0 或项目自有许可保留 NOTICE

### 1.1 CoFrame 模式隔离回归

R00.1-R1 新增 `src/config/model-policy.ts`，并在模型服务入口、CLAP 评分、LFM worker/provider、TTS、场景模型选项和缓存控制处执行策略。Vite mode `coframe` 或 `VITE_COFRAME_RELEASE=true` 时，MusicGen、CLAP、LFM、Supertonic、MOSS 均不可下载、初始化或暴露；原版上游构建保持原行为。

最终构建验证：

- 生产文件 605；
- 权重文件仅 3 个 MIT Anime4K ONNX；
- 受限模型权重 0；
- 浏览器启动外部模型请求 0；
- 策略/执行回归 8/8 PASS。

证据：[r001-r1-model-isolation.json](evidence/r001-r1-model-isolation.json)。运行时隔离不改变许可证结论；正式商业发布仍须完成本文件后续阻断项。

## 2. npm 依赖

机器可读清单：[npm-package-licenses.json](evidence/npm-package-licenses.json)。

实际安装 425 个包，声明许可证缺失 0 个：

| 许可证类别 | 数量 | 处理 |
| --- | ---: | --- |
| MIT | 339 | 保留版权/NOTICE |
| ISC | 23 | 保留版权/NOTICE |
| Apache-2.0 | 18 | 保留 LICENSE/NOTICE，检查专利条款 |
| BSD-3-Clause | 18 | 保留版权/NOTICE |
| MPL-2.0 | 10 | 允许分发，但修改过的 MPL 文件需保留源码可用义务 |
| BlueOak-1.0.0 | 7 | 保留通知 |
| BSD-2-Clause | 2 | 保留版权/NOTICE |
| MIT-0 | 2 | 保留通知 |
| 其他 | 6 | 逐项审查 |

需要单独跟踪：

- Mediabunny 及其 AAC/AC-3/MP3/ProRes 模块为 MPL-2.0。
- `lightningcss`、`turbores` 为 MPL-2.0。
- `@img/sharp-win32-x64` 为 `Apache-2.0 AND LGPL-3.0-or-later`；正式分发前需确认原生动态库、替换方式和许可证材料。
- `caniuse-lite` 数据为 CC BY 4.0，需要署名。

软件包清单只覆盖 npm 声明。它不能代替原生二进制、模型权重、字体、媒体和服务的独立审查。

## 3. 模型权重

Hugging Face 元数据在 2026-12-09 通过只读 API 核对：

| 模型 | 固定 revision | 声明许可证 | 当前结论 |
| --- | --- | --- | --- |
| `Xenova/musicgen-small` | `6a8096dabfff72909ef5eae41461408e29ae20fd` | CC BY-NC 4.0 | **BLOCKED**：商业化版本不得下载或启用 |
| `onnx-community/Kokoro-82M-v1.0-ONNX` | `1939ad2a8e416c0acfeecc08a694d14ef25f2231` | Apache-2.0 | 可继续，保留 NOTICE |
| `Olicorne/parakeet-tdt-0.6b-v3-smoothquant-onnx` | `f005869a3306b471d234799717199cc0dfcf297e` | CC BY 4.0 | 可使用，需署名与变更说明 |
| `onnx-community/gemma-4-E4B-it-ONNX` | `2b6d2e26a962f70a33da8f7cd81e1afdd8d9cfb2` | Apache-2.0（模型卡） | 保留模型卡、商标和使用政策审查 |
| `LiquidAI/LFM2.5-VL-450M-ONNX` | `95c283d4497a56477a83177079fa6b7121abb1b1` | `other` | 未确认，标记 `POLICY_REVIEW_REQUIRED` |
| `Xenova/all-MiniLM-L6-v2` | `751bff37182d3f1213fa05d7196b954e230abad9` | Apache-2.0 | 可继续，保留 NOTICE |
| `Xenova/clip-vit-base-patch32` | `6b7c523703ae26e39be4b03774966f8571c7f523` | MIT | 可继续，保留 NOTICE |
| `Xenova/clap-htsat-unfused` | `c28f2883575e590e04d3146ff0713c2448d691ba` | 未返回许可证 | **UNVERIFIED**：发布前禁用或补齐证据 |
| `walterlow/RIFE_fp32_timestep` | `ee09066f9822f8b28b8477a1b4cc30f19d607590` | MIT | 可继续，保留 NOTICE |
| Supertonic 3 | 未固定 | 未确认 | `UNVERIFIED`，不得进入正式商业发布 |
| Anime4K CNN 2x (M) ONNX | FreeCut commit 内文件 | MIT | 已保留 bloc97 与 sb2702 的 NOTICE |
| MOSS TTS | 动态仓库 | 未完成逐文件核查 | `UNVERIFIED`，发布前阻断 |

模型远端仓库可能随后变化。正式构建必须固定 revision、下载清单、哈希、许可证原文和授权决策。

## 4. FFmpeg 与编解码器

本机旧 CoFrame 冻结工具为 FFmpeg/FFprobe 9.1 gyan.dev essentials build：

```text
configuration: --enable-gpl --enable-version3 ... --enable-libx264 --enable-libx265
license: GNU GPL v3 or later
```

R00.1 只把它作为独立测试进程使用。正式分发若包含该二进制，必须提供 GPLv3 合规材料、相应源码/构建信息和第三方许可；H.264/AAC 的商业分发义务仍为 `OPEN`。

MakeMyClip 的 `ffmpeg-static` 也独立采用 GPL/nonfree 构建，不能因为调用方 MIT 而忽略。

FreeCut 的普通浏览器导出使用 WebCodecs 和 Mediabunny，不自动携带系统 FFmpeg；这不免除容器、编解码器和专利许可审查。

## 5. 测试素材

R00.1 使用的真实输入来自原项目已登记授权清单：

- `hoian-market-*`：Poiana11, HoiAnMarket, CC0；
- `apsan-campus`：U.S. Army, public domain；
- `umgc-commencement`：U.S. Navy, public domain；
- `music-light-v2`：CoFrame Phase 07.1 项目自产音乐。

限制：

- Hoian 三个窗口来自同一公开录像，不是三个独立设备。
- 公开视频中的人员不能被当作获得肖像或商业代言授权。
- 所有原始媒体、派生 MP4 和 workspace 保持 Git 忽略，未上传。

## 6. 发布阻断项

1. 移除或关闭 MusicGen CC BY-NC。
2. 补齐 CLAP、LFM、Supertonic、MOSS 的许可证和权重固定。
3. 替换 FreeCut 品牌、截图和任何来源不明模板。
4. 为 MPL、LGPL、CC BY、Apache 和本项目自有组件生成统一 NOTICE/源码义务清单。
5. 决定 FFmpeg 发行包和编解码器专利策略。
