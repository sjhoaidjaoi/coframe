# CoFrame 开源项目采用与致谢

- 文档编号：COFRAME-OSS-ADOPTION
- 版本：v1.0（2026-12-11）
- 状态：事实清单（V0.1-PRE-01 任务 C 交付物）
- 配套文件：根目录 `THIRD_PARTY_NOTICES.md`
- 核查方式：读取本机实际安装目录的 `package.json` / `LICENSE` / `pyproject.toml`，
  核对锁文件与登记表；未集成的项目**不写入“已采用”**

---

## 0. 分类口径（避免“参考即采用”的误导）

| 分类 | 定义 | 本仓库示例 |
| --- | --- | --- |
| **A. 已采用：运行时/源码底座** | 实际运行、参与产品输出 | FreeCut、FFmpeg、mediabunny |
| **B. 已采用：库依赖** | 被代码 import，随产品分发 | FastAPI、SQLAlchemy、PySceneDetect 等 |
| **C. 候选集成** | 已评估、未接入，有明确接入计划 | faster-whisper、OpenTimelineIO |
| **D. Reference Only** | 只参考设计/协议语义，不复制代码 | auto-editor、OpenShot |

“参考设计思路”不等于“采用代码”；“已下载源码”不等于“已集成”。

---

## 1. A 类：已采用（运行时/源码底座）

### 1.1 FreeCut

| 项 | 内容 |
| --- | --- |
| 官方地址 | https://github.com/walterlow/freecut |
| 许可证 | MIT（根 `LICENSE`，Copyright (c) 2025 FreeCut） |
| 固定版本 | commit `5ceeeb388eef5423640b7db157706274bf1b8165`（2026-10-29） |
| 本地位置 | `.tools/freecut-upstream/`（被 `.gitignore` 忽略，不入库） |
| 产品用途 | 唯一权威可写时间线 + 可视化编辑工作台 + 预览 + MP4 导出 |
| 对应代码路径 | `workbench/src/freecut-bridge.mjs`、`workbench/src/executor.mjs`、`workbench/src/op-plans.mjs` |
| 是否修改源码 | **否**。以固定 commit 隔离部署，通过 `window.freecut.editProject` 驱动 |
| 许可证保留 | 根 `LICENSE` 原样保留；`THIRD_PARTY_NOTICES.md` 登记；README 致谢 |
| 风险 | 上游为 Beta（`0.0.0`）；每次升级必须重跑融合矩阵与命令层回归 |

> 事实澄清：FreeCut **不是**被复制进 CoFrame 仓库的源码，而是固定 commit 的外部底座。
> 这样做满足 MIT 的保留声明义务，同时避免把上游快照混入本项目历史。

### 1.2 FFmpeg

| 项 | 内容 |
| --- | --- |
| 官方地址 | https://ffmpeg.org/ ；Windows 构建 https://www.gyan.dev/ffmpeg/builds/ |
| 实际版本 | `ffmpeg version 9.1-essentials_build-www.gyan.dev` |
| 本地位置 | `.tools/ffmpeg/9.1/bin/ffmpeg.exe`、`ffprobe.exe` |
| 实际构建配置（本次核验） | `--enable-gpl --enable-version3 --enable-static --enable-libx264 --enable-libx265 --enable-libvpx --enable-libaom --enable-libopus --enable-libmp3lame --enable-libass --enable-libfreetype ...` |
| 许可证结论 | **GPL v3 or later**（`--enable-gpl` + `--enable-version3` + x264/x265 等 GPL 组件） |
| 产品用途 | 独立进程：探测、代理/缩略图、渲染、导出；参数数组调用，不拼接字符串 |
| 对应代码路径 | `backend/src/coframe_backend/media/probe.py`、`.../media/edit_engine.py`、`.../storyrender/engine.py`、`workbench/src/...`（导出通过 FreeCut 的 mediabunny/FFmpeg 路径） |
| 是否修改源码 | 否 |
| 分发义务 | 若对外分发含该二进制的安装包，必须提供 GPLv3 合规材料：许可证全文、对应源码/构建信息、修改说明；H.264/AAC 商业分发义务仍为 `OPEN` |
| 当前边界 | 仅作为独立测试/渲染进程使用；**不把 FFmpeg 代码链接进 CoFrame 源码**；不复制 GPL 源码进仓库 |

> 重要：`--enable-gpl` 使整个二进制按 GPLv3 分发。CoFrame 自身代码不因此变成 GPL，
> 因为当前是“独立进程调用”，不是链接/派生。但**分发**时必须履行 GPL 义务，
> 这一点在正式发布前必须由负责人确认，不得默认“MIT 项目所以没问题”。

### 1.3 mediabunny

| 项 | 内容 |
| --- | --- |
| 官方地址 | https://github.com/Vanilagy/mediabunny |
| 许可证 | **MPL-2.0**（`node_modules/mediabunny/package.json` 实测 `license: MPL-2.0`） |
| 实际版本 | `1.54.0`（FreeCut 依赖；`@mediabunny/aac-encoder|ac3|mp3-encoder|prores` 同为 1.54.0） |
| 产品用途 | 浏览器内解码/编码、导出 MP4/WebM 等 |
| 对应代码路径 | 通过 FreeCut 前端调用；CoFrame 不直接 import |
| 是否修改源码 | 否 |
| 义务 | MPL-2.0 为文件级 copyleft：修改其文件需公开该文件源码；未修改则保留 LICENSE 与声明即可 |
| 风险 | 与 GPL 不同，MPL 可与 MIT 共存；但分发时必须保留 `LICENSE`（16,726 字节） |

### 1.4 其他已采用库依赖（B 类，节选）

npm 侧（FreeCut 生产依赖，425 个已安装包，81 个直接依赖）：
许可分布见 `docs/coframe-v2/evidence/npm-package-licenses.json`：
MIT 339、Apache-2.0 18、BSD-3-Clause 18、ISC 23、MPL-2.0 10、BlueOak-1.0.0 7、
BSD-2-Clause 2、MIT-0 2、0BSD 1、CC0-1.0 1、CC-BY-4.0 1、Unlicense 1、
`Apache-2.0 AND LGPL-3.0-or-later` 1（`@img/sharp-win32-x64`，分发前需处理）。

Python 侧（`pyproject.toml`，实测版本）：
FastAPI 0.165.0、SQLAlchemy 2.1.9、Alembic 1.20.1、Pydantic 2.14.4、
PyMySQL 1.2.4、uvicorn 0.55.0、numpy 2.5.5、**PySceneDetect 0.7.3（BSD-3-Clause）**、
cryptography 50.0.2、uuid6 2025.0.1。

**PySceneDetect 的使用边界**：仅用于 `algorithms/src/shot_baselines/b3_pyscenedetect.py`
作为评测基线，**不是**产品默认镜头检测器（默认是自研 coshot）。因此它是“已采用依赖 +
评测用途”，不是“产品核心算法”。

---

## 2. C 类：候选集成（未接入，禁止写成已采用）

| 项目 | 地址 | 许可证 | 拟用途 | 当前状态 | 接入前置条件 |
| --- | --- | --- | --- | --- | --- |
| faster-whisper | https://github.com/SYSTRAN/faster-whisper | MIT | 本地语音转写 → 字幕 | **未安装、未接入** | 模型体积/CPU 性能实测；隐私评审；许可证与模型权重分离登记 |
| OpenTimelineIO | https://github.com/AcademySoftwareFoundation/OpenTimelineIO | Apache-2.0 | 时间线交换/互操作（导出 EDL/OTIO） | **未安装、未接入** | 明确是否真的需要互操作；避免仅为“看起来专业”增加依赖 |
| auto-editor | https://github.com/WyattBlue/auto-editor | Unlicense（公有领域） | 静音/空白段自动剪除的思路与 CLI 对照 | **Reference Only，未接入** | 若接入须自建调用层并评估其 FFmpeg 构建的 GPL 影响 |

**决策规则**：新依赖必须证明能提升真实成片质量或显著降低闭环成本；仅在 README 里
“看起来很完整”不构成引入理由。

---

## 3. D 类：Reference Only（只参考，不复制代码）

| 项目 | 地址 | 许可证 | 参考内容 | 明确不做 |
| --- | --- | --- | --- | --- |
| OpenShot | https://github.com/OpenShot/openshot-qt | GPL-3.0 | 时间线 UI 组织、轨道/片段交互思路 | 不复制源码、不合并代码、不链接其库 |
| OpenCut（新版） | https://github.com/OpenCut-app/OpenCut | MIT | 插件/API/MCP 方向、编辑器信息架构 | 上游编辑器尚未实现，不采用 |
| OpenCut Classic | https://github.com/OpenCut-app/opencut-classic | MIT | 命令历史/动作层、120,000 ticks/s 时间基 | 仅语义对照，CoFrame 侧重新实现 |
| MakeMyClip Editor | https://github.com/MakeMyClip/editor | MIT | op log 与 revision CAS 语义 | 不双编辑器合并，不复制实现 |

> Reference Only 项目**不得**出现在“已采用/致谢的技术底座”段落中，
> 只能在“设计参考”段落出现，并标注 Reference Only。

---

## 4. 许可证兼容性结论

| 组合 | 结论 | 说明 |
| --- | --- | --- |
| MIT（CoFrame/FreeCut）+ MPL-2.0（mediabunny） | 兼容 | 文件级 copyleft，保留 LICENSE 即可 |
| MIT + Apache-2.0 | 兼容 | 保留 LICENSE/NOTICE，注意专利条款 |
| MIT + BSD-3-Clause | 兼容 | 保留版权与免责声明，不得用作者名背书 |
| MIT 代码 + GPLv3 二进制（FFmpeg，独立进程） | 可分发但**有义务** | 需 GPL 合规材料；不得把 GPL 代码并入 MIT 源码 |
| 复制 GPL 源码进 CoFrame | **禁止** | 未经许可证兼容性审查不得合并；OpenShot 仅 Reference Only |
| CC BY-NC 模型（如 musicgen-small） | **BLOCKED** | 商业化版本不得下载或启用（见 `docs/coframe-v2/third-party-compliance.md`） |

---

## 5. 版权与许可证保留方式

1. FreeCut：`.tools/freecut-upstream/LICENSE` 原样保留；根 `THIRD_PARTY_NOTICES.md` 登记；
   README “开源技术来源与致谢”注明 MIT 与 commit。
2. FFmpeg：`.tools/ffmpeg/9.1/LICENSE` 保留；发布包附 GPLv3 全文与构建配置
   （`--enable-gpl --enable-version3` 等）；提供源码获取方式。
3. mediabunny：保留 `node_modules/mediabunny/LICENSE`；构建产物附 NOTICE。
4. npm 依赖：随 `node_modules` 分发时保留各自 LICENSE；发布前用
   `docs/coframe-v2/evidence/npm-package-licenses.json` 做一次全量复核。
5. CoFrame 自身：见根 `LICENSE`（当前为待定，见 §6）。

---

## 6. 待负责人决策的许可证事项

| 事项 | 现状 | 需要决定 |
| --- | --- | --- |
| CoFrame 自身许可证 | `pyproject.toml` 写 “License pending project and competition review”；根目录无 `LICENSE` | 选择 MIT / Apache-2.0 / 其他，或明确“暂不开放” |
| FFmpeg 分发 | 当前仅本地测试进程 | 是否随安装包分发；若分发，谁负责 GPL 合规材料 |
| `@img/sharp-win32-x64`（Apache-2.0 AND LGPL-3.0-or-later） | 未处理 | 正式分发前确认动态库替换方式与许可证材料 |
| 模型权重 | 部分 CC BY-NC 已 BLOCKED | 商业化前完成全量模型清单复核 |

> 在上述事项闭环前，**不得**对外宣称“许可证已完全合规”。

---

## 7. 变更记录

| 日期 | 变更 |
| --- | --- |
| 2026-12-11 | 首版：按 A/B/C/D 分类冻结采用清单；核验 FFmpeg 为 GPLv3+ 构建；确认 mediabunny 为 MPL-2.0 |
