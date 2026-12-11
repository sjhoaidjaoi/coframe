# THIRD-PARTY NOTICES / 第三方组件声明

本文件列出 CoFrame（同幕）实际使用或明确参考的第三方项目，用于履行 MIT、BSD、
Apache-2.0、MPL-2.0 与 GPL 的署名与许可证保留义务。

- 生成日期：2026-12-11
- 维护要求：新增/升级/移除依赖时同步更新本文件与 `docs/OPEN_SOURCE_ADOPTION.md`
- 分类说明：**采用**=参与产品运行；**候选**=已评估未接入；**Reference Only**=只参考设计，不复制代码

---

## 1. 已采用：运行时与源码底座

### FreeCut

```text
FreeCut
Copyright (c) 2025 FreeCut
License: MIT
Upstream: https://github.com/walterlow/freecut
Pinned commit: 5ceeeb388eef5423640b7db157706274bf1b8165 (2026-10-29)
Local path: .tools/freecut-upstream/ (git-ignored, not redistributed as source)
Used for: authoritative editable timeline, visual editing workbench, preview, MP4 export
Modified: No (deployed as an isolated fixed-commit runtime)
License text: .tools/freecut-upstream/LICENSE
```

MIT 许可证要求：在任何副本中保留上述版权声明与许可声明。CoFrame 未复制 FreeCut
源码进版本库；对外分发安装包时须随附其 LICENSE。

### FFmpeg

```text
FFmpeg
Copyright (c) 2000-2026 the FFmpeg developers
License: GNU General Public License v3 or later (this build)
Build: ffmpeg 9.1-essentials_build-www.gyan.dev
Configuration: --enable-gpl --enable-version3 --enable-static ... --enable-libx264
               --enable-libx265 --enable-libvpx --enable-libaom --enable-libopus
               --enable-libmp3lame --enable-libass --enable-libfreetype ...
Upstream: https://ffmpeg.org/
Windows build: https://www.gyan.dev/ffmpeg/builds/
Local path: .tools/ffmpeg/9.1/bin/ (git-ignored)
Used for: probe, proxy/thumbnail generation, render and MP4 export (separate process,
          argv arrays only; no shell string concatenation)
Modified: No
License text: .tools/ffmpeg/9.1/LICENSE (GPLv3, 35,147 bytes)
```

**GPL 义务**：该二进制以 GPLv3 分发。CoFrame 通过独立进程调用，不链接其代码，
但**若对外分发包含该二进制的安装包**，必须同时提供：(a) GPLv3 全文；
(b) 对应源码或书面源码获取方式；(c) 构建配置说明。H.264/AAC 的商业分发许可
仍为待决事项，不得默认已合规。

### mediabunny

```text
mediabunny
Copyright (c) Vanilagy and contributors
License: Mozilla Public License 2.0 (MPL-2.0)
Version: 1.54.0 (with @mediabunny/aac-encoder, ac3, mp3-encoder, prores 1.54.0)
Upstream: https://github.com/Vanilagy/mediabunny
Used via: FreeCut browser runtime (decode/encode/export)
Modified: No
License text: node_modules/mediabunny/LICENSE (16,726 bytes)
```

MPL-2.0 为文件级 copyleft：未修改其源码时，保留 LICENSE 与声明即可；若修改，
须公开被修改文件的源码。

### PySceneDetect

```text
PySceneDetect
Copyright (c) 2014 Brandon Castellano
License: BSD 3-Clause
Version: 0.7.3 (pyproject dependency)
Upstream: https://github.com/Breakthrough/PySceneDetect
Used for: evaluation baseline only (algorithms/src/shot_baselines/b3_pyscenedetect.py),
          NOT the product default shot detector
Modified: No
```

BSD-3-Clause 要求：保留版权声明、条件与免责声明；不得用作者名背书。

---

## 2. 已采用：主要库依赖（节选）

完整清单见 `docs/coframe-v2/evidence/npm-package-licenses.json`（425 个 npm 包，
0 个缺失许可证）与 `pyproject.toml` / `uv.lock`。

| 组件 | 版本 | 许可证 | 用途 |
| --- | --- | --- | --- |
| FastAPI | 0.165.0 | MIT | 后端 API |
| SQLAlchemy | 2.1.9 | MIT | ORM |
| Alembic | 1.20.1 | MIT | 数据库迁移 |
| Pydantic | 2.14.4 | MIT | 契约校验 |
| PyMySQL | 1.2.4 | MIT | MySQL 驱动 |
| uvicorn | 0.55.0 | BSD-3-Clause | ASGI 服务器 |
| numpy | 2.5.5 | BSD-3-Clause | 算法数值计算 |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | 加密 |
| React | 19.2.5 | MIT | 工作台 UI |
| zustand | 5.0.12 | MIT | 前端状态 |
| zod | 4.3.6 | MIT | 前端校验 |
| @huggingface/transformers | 4.1.0 | Apache-2.0 | 浏览器模型推理（FreeCut 内） |
| kokoro-js | 1.2.1 | Apache-2.0 | 浏览器 TTS（FreeCut 内） |
| onnxruntime-web | 1.26.0-dev | MIT | 推理运行时 |

npm 许可证分布（实测）：MIT 339、Apache-2.0 18、BSD-3-Clause 18、ISC 23、MPL-2.0 10、
BlueOak-1.0.0 7、BSD-2-Clause 2、MIT-0 2、0BSD 1、CC0-1.0 1、CC-BY-4.0 1、Unlicense 1、
`Apache-2.0 AND LGPL-3.0-or-later` 1（`@img/sharp-win32-x64`）。

---

## 3. 候选集成（未接入，不构成采用）

| 项目 | 许可证 | 状态 |
| --- | --- | --- |
| faster-whisper (https://github.com/SYSTRAN/faster-whisper) | MIT | 未安装、未接入 |
| OpenTimelineIO (https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | Apache-2.0 | 未安装、未接入 |

---

## 4. Reference Only（仅参考设计，不复制代码）

| 项目 | 许可证 | 参考内容 |
| --- | --- | --- |
| OpenShot (https://github.com/OpenShot/openshot-qt) | GPL-3.0 | 时间线 UI 组织思路 |
| OpenCut (https://github.com/OpenCut-app/OpenCut) | MIT | 插件/API 方向 |
| OpenCut Classic (https://github.com/OpenCut-app/opencut-classic) | MIT | 命令历史与时间基语义 |
| MakeMyClip Editor (https://github.com/MakeMyClip/editor) | MIT | op log / revision CAS 语义 |
| auto-editor (https://github.com/WyattBlue/auto-editor) | Unlicense | 静音段剪除思路 |

以上项目**未复制源码、未链接、未合并**。OpenShot 为 GPL-3.0，未经许可证兼容性审查
不得复制其代码。

---

## 5. 模型与素材声明

- 模型权重单独登记于 `docs/coframe-v2/third-party-compliance.md`；`Xenova/musicgen-small`
  为 CC BY-NC 4.0，商业化版本 **BLOCKED**，不得下载或启用。
- 测试素材仅使用拥有授权的生活视频；不得把私人素材、转写或关键帧外发。
- 字体、图标、音乐、模板需单独确认商用许可，不因代码 MIT 而自动可用。

---

## 6. 许可证全文位置

| 组件 | 全文位置 |
| --- | --- |
| FreeCut (MIT) | `.tools/freecut-upstream/LICENSE` |
| FFmpeg (GPLv3) | `.tools/ffmpeg/9.1/LICENSE` |
| mediabunny (MPL-2.0) | `node_modules/mediabunny/LICENSE`（FreeCut 安装目录内） |
| npm 全量 | `docs/coframe-v2/evidence/npm-package-licenses.json` |
| Python 依赖 | 各包 `dist-info`/`METADATA`；以 `uv.lock` 为准 |

> CoFrame 自身许可证尚未最终确定（见 `docs/OPEN_SOURCE_ADOPTION.md` §6），
> 本文件不构成法律意见；正式发布前需负责人确认。
