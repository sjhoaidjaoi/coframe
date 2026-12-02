# 技术选型与依赖兼容性 V1.1

## Phase 01、02.0 与 02.1 实际落地结果

- Python：隔离 CPython 3.12.16 + `.venv`，41 包由 `uv.lock` 锁定。
- Java：Temurin JDK 17.0.21.1。
- Android：AGP 9.5.3、Gradle Wrapper 9.6.0、Kotlin/Compose compiler 2.2.10、API 37.1、Build Tools 37.0.0。
- 已真实通过 `assembleDebug`、`lintDebug`、`testDebugUnitTest`。
- MySQL80 服务端 8.0.46；`coframe_dev`/`coframe_test` 专用账号、Alembic `0001_phase01`、真实集成测试、API 和 Worker 均已通过。
- Windows 项目级 FFmpeg/FFprobe 9.1 已固定来源和哈希，工具能力检查及合成媒体 smoke test 通过。
- 历史 Phase 02.0 只读审计已验证 2 个 A/B 原始文件和 7 个唯一文件；H.264/HEVC、横竖屏、旋转、严格 CFR/VFR、SDR、有声、长视频及完整解码通过。Phase 02.1 新增强制逐文件拍摄者授权；早期授权未明确时保持阻塞，负责人补齐后 7 个唯一真实素材正式导入，`AUTHORIZED_REAL_MEDIA_BASELINE_STATUS=PASS`。
- Phase 02.1 已使用同一锁定工具链实现 FFprobe 解析、视频/所有现有音轨完整解码、安全存储、SHA-256 去重、MySQL 元数据、CLI 和本机只读 API。
- Phase 02.2 未新增媒体依赖或升级工具链；使用同一锁定 FFmpeg 9.1 完成 JPEG、H.264/AAC、显示 PTS、自动旋转和派生一致性处理。
- 合成 H.264/HEVC、MP4/MOV、720p/1080p、CFR/VFR、无音轨、旋转和中文空格路径端到端导入通过；真实素材在负责人逐文件授权后完成导入、MySQL/API 和完整解码验收。真实 MOV/HDR/无音轨/1080p 仍按 ADR-007 保持 `NOT_COVERED`。
- Docker未用于真实运行。

Phase 02.3 未新增 Python/Android 运行时依赖，也未升级 FFmpeg 或 Android 工具链。渲染复用锁定 FFmpeg 9.1 的 `libx264`、native AAC、trim/select/fps/scale/pad、resample 与 concat 能力；实际通过真实 H.264/HEVC、CFR/VFR、旋转、720p/1080p 和 44.1/48 kHz 输入验证。

## 1. 选型原则

- Python 3.12 为项目目标解释器；JDK 17、Android min API 29 为 Android 候选基线。
- MySQL 8.x 为强制主数据库；Phase 01 先验证本机现有 MySQL 8.x 真实服务端，MySQL 8.4 LTS 是候选升级/部署方案。
- 版本号来自 2026-11-30 的 PyPI/Google Maven/官方兼容文档查询；没有构建或运行验证的组合仍标记为“候选”，不是已通过。
- 优先稳定版，不采用 alpha/beta/RC 作为产品基线。
- 锁文件在 Phase 01 首次生成；所有依赖必须固定在 lockfile 中。
- CPU 可行、本地可替换和许可证可审查优先于模型规模。

## 2. 当前环境实测

实测日期：2026-11-30。环境检查只读取版本和路径，未安装依赖。

| 项 | 实测 |
| --- | --- |
| OS | Windows 10.0.26200.9974，AMD64 |
| CPU | AMD Ryzen 9 8945HX with Radeon Graphics；`NUMBER_OF_PROCESSORS=32` |
| Git | 2.56.0.windows.2，可用 |
| Python | 3.14.2，路径 `D:\develop\Python\python.exe`；与目标 3.12 不一致 |
| Java | 系统 21.0.12.1 LTS 保留；项目构建使用隔离 Temurin 17.0.21.1 |
| MySQL | 客户端 8.0.46、服务端 8.0.46；`MySQL80` Running，真实专用账号连接已通过 |
| FFmpeg/FFprobe | PATH 中无全局命令；项目级固定版本 9.1 已安装并通过哈希与能力验证 |
| Gradle/adb | 未在 PATH 检测到；不表示已确认机器完全未安装；Android 应使用 Gradle Wrapper |
| Docker | 未在 PATH 检测到；不表示已确认机器完全未安装 |
| Android SDK 环境变量 | `ANDROID_HOME` 未设置 |
| 隔离 Python 3.12 | 3.12.16，位于 `.tools/python`；`.venv` 已创建 |
| 隔离 JDK 17 | Temurin 17.0.21.1，位于 `.tools/jdk17` |
| Android SDK 实际位置 | `.tools/android-sdk` |
| Android SDK 包 | API 37.1、Build Tools 37.0.0、Platform Tools 37.0.3 |
| Gradle Wrapper | 9.6.0，已实际构建 |
| MySQL 服务 | `MySQL80` Running；3306 TCP 可连接；root 无密码被拒绝 |

当前 Python 全局环境已有 NumPy 2.5.4、OpenCV 5.0.0.93、Pydantic 2.14.4、onnxruntime 1.31.0 等包，但不得把全局环境当项目依赖基线。项目使用独立 `.venv`，不修改全局安装。

## 3. Python 与后端候选版本

| 组件 | 候选版本 | 版本/兼容依据 | 许可证 | 风险/备选 |
| --- | --- | --- | --- | --- |
| Python | 3.12.x | 项目兼容目标，不是官方 LTS；候选依赖 `requires_python` 均包含 3.12 | PSF-2.0 | 保留本机 3.14.2；Phase 01 建独立 3.12 venv |
| FastAPI | 0.165.0 | PyPI metadata，`>=3.11`，MIT | MIT | 需要实际锁 Starlette/AnyIO 传递版本 |
| Uvicorn | 0.55.0 | PyPI metadata，`>=3.11` | BSD-3-Clause | 生产前评估 reverse proxy/gunicorn |
| SQLAlchemy | 2.1.9 | PyPI metadata，`>=3.11` | MIT | 2.1 API 需迁移验证；备选 2.0 支持分支 |
| Alembic | 1.20.1 | PyPI metadata，`>=3.10` | MIT | 迁移脚本必须独立测试 |
| Pydantic | 2.14.4 | PyPI metadata，`>=3.10`；当前机器可 import | MIT | 2.x 主版本冻结 |
| PyMySQL | 1.2.4 | PyPI stable；已锁定并导入 | MIT | 当前同步 SQLAlchemy 基线 |
| NumPy | 2.5.5 | PyPI metadata，`>=3.12` | BSD-3-Clause 等组合 | 升级大版本 ABI |
| SciPy | 1.18.1 | PyPI metadata，`>=3.12` | BSD-3-Clause 及打包组件 | 二进制依赖组合需 NOTICE 审查 |
| OpenCV | 5.1.0.95（PyPI `opencv-python`） | PyPI metadata，Python `>=3.6` | Apache-2.0 | 包版本与底层 OpenCV 版本需锁定；不使用 extras 未审代码 |
| NetworkX | 3.7 | PyPI metadata，`>=3.12`，排除 3.14.1 | BSD-3-Clause | 大图内存；基线/小图可复用 |
| OR-Tools | 9.15.6755 | PyPI metadata，`>=3.9`；仓库 Apache-2.0 | Apache-2.0 | 原生依赖体积、求解超时 |
| pytest | 9.2.0 | PyPI metadata，`>=3.10` | MIT | 插件逐一锁版本 |
| uuid6 | 2025.0.1 | PyPI metadata，`>=3.9`；提供 `uuid7()` | MIT（PyPI classifier，Phase 01 审原文） | Python 3.12 不依赖 `uuid.uuid7`；验证单调性/字节序 |
| HTTPX | 0.29.0 | 已锁定，用于 FastAPI TestClient | BSD-3-Clause | Starlette 提示未来 httpx2；当前测试通过 |
| Argon2 | `argon2-cffi` 当前稳定候选 | Phase 01 查询并锁定 | MIT | 密码参数需基准测试 |
| PyJWT | 当前稳定候选 | Phase 01 锁定 | MIT | 若实现不当易用错；优先成熟 Auth 设计 |

版本依据于 2026-11-30 再次查询公共包 metadata。`requires_python` 满足 3.12 只证明声明兼容，不代表组合已通过集成测试。Phase 01 需生成 `pip lock`/`uv lock` 并运行导入、SQL 驱动、数值和算法 smoke test。主要稳定版备选保留前一稳定主版本，具体由锁文件解析和基准决定。

## 4. Android 工具链候选

Google 官方 AGP 9.5 兼容表说明：

- Gradle 最低/默认 9.6.0；
- SDK Build Tools 最低/默认 36.0.0；
- JDK 最低/默认 17；
- 最大支持 API 37。

Google Maven 稳定元数据查询到：

| 组件 | 候选 | 证据 | 许可证 |
| --- | --- | --- | --- |
| Android Gradle Plugin | 9.5.3 | Google Maven stable list | Apache-2.0 |
| Gradle | 9.6.0 | AGP 9.5 官方兼容表 | Apache-2.0 |
| JDK | 17 | AGP 9.5 官方兼容表 | 由所选发行版决定 |
| compileSdk | 37.1 | Compose AAR metadata 要求；已安装并构建 | Android SDK terms |
| targetSdk | 37 | Phase 01/02.0 实际构建；API 35 模拟器运行通过，target 37 真机行为仍需 Phase 09 矩阵 | Android SDK terms |
| minSdk | 29 | 项目产品约束候选 | — |
| Kotlin | 2.2.10（AGP built-in） | Compose compiler plugin 与 AGP 默认 KGP 对齐 | Apache-2.0 |
| Compose BOM | 2026.11.01 | Google Maven stable | Apache-2.0 |
| CameraX core/camera2 | 1.7.0 | Google Maven stable | Apache-2.0 |
| Media3 Transformer | 1.11.1 | Google Maven stable（排除 1.12.0-rc01） | Apache-2.0 |
| Retrofit | 当前稳定候选 | Phase 01 lock | Apache-2.0 |
| OkHttp | 5.5.1 | Maven Central stable；已参与真实构建 | Apache-2.0 |
| Room | 当前稳定候选 | Phase 01 lock | Apache-2.0 |
| WorkManager | 当前稳定候选 | Phase 01 lock | Apache-2.0 |

版本复核：Google Maven 于 2026-11-30 再次返回 AGP 稳定 9.5.3、Compose BOM 2026.11.01、CameraX 1.7.0、Media3 Transformer 1.11.1；AGP 9.6.0-alpha07 与 Media3 1.12.0-rc01 不进入基线。

首次构建将 compileSdk 设为 36 时，Compose 1.13.0 AAR 元数据要求 API 37.1，构建真实失败。随后安装 API 37.1/Build Tools 37，并使用 AGP 9.5 DSL 的 `compileSdkMinor=1`；构建通过。Gradle 当前最新稳定为 9.9.3，但本阶段依据 AGP 9.5 官方兼容表固定 9.6.0；lint 的升级提示作为已知非错误警告保留。

参考：

- <https://developer.android.com/build/releases/gradle-plugin>
- <https://developer.android.com/build/migrate-to-built-in-kotlin>
- <https://dl.google.com/dl/android/maven2/com/android/tools/build/gradle/maven-metadata.xml>
- <https://dl.google.com/dl/android/maven2/androidx/compose/compose-bom/maven-metadata.xml>

JDK 兼容依据：

- AGP 9.5 官方兼容表记录最低/默认 JDK 17；
- Gradle 9.6 官方兼容矩阵记录 JVM 17—26 可用于运行 Gradle；
- 现有 JDK 21 可保留用于其他项目，但 CoFrame 为可复现性优先使用 JDK 17 toolchain，并在 `gradlew` 中固定；
- “官方表列出 JDK 17”不等于已经实测 JDK 21 + AGP 9.5 + Compose；任何使用 JDK 21 的切换都需 Phase 01 构建证据。

Android 优先使用项目自带 Gradle Wrapper。全局 `gradle` 不是必要条件；PATH 缺项也不能作为机器完全未安装的结论。Phase 01 的初始化步骤才生成 wrapper 和版本矩阵。

AGP 9.x 属于较新主版本，Phase 01 必须做最小工程/Compose/CameraX/Media3 兼容 spike。如果构建不通过，降级到 AGP/Gradle/Kotlin 官方支持组合并记录 ADR，不得只是改版本碰运气。

## 5. 媒体和存储候选

Phase 02.0 已选定并验证：

- 项目级 Gyan.dev FFmpeg 9.1 Essentials，FFmpeg/FFprobe 来自同一发行包；
- 归档 SHA-256、两个二进制 SHA-256、完整 configure 参数和 GPLv3 边界记录在 `infra/toolchains/ffmpeg.lock.json`；
- `libx264`、native AAC、MP4/MOV、H.264/HEVC 解码和基础过滤器真实可用；
- 全局 `imageio_ffmpeg` 的孤立 FFmpeg 7.1 不作为正式依赖；
- 合成 smoke test 通过；真实素材 7 个唯一文件完成元数据/解码检查，但完整覆盖不完整；Linux/Docker 仍为 `NOT_RUN`。

| 组件 | 候选 | 许可证/状态 | 说明 |
| --- | --- | --- | --- |
| FFmpeg/FFprobe | 9.1 Essentials，Windows AMD64 | GPLv3（当前内部使用） | 固定哈希；不公开分发；须完成 source offer/专利审查 |
| 本地文件系统 | 自研 `StorageAdapter` | 项目许可待定 | 开发期默认 |
| S3 兼容对象存储 | 后续候选 | SDK 需审查 | 不进入 Phase 01 必选 |
| Media3 Transformer | 1.11.1 | Apache-2.0 | Android 近似预览/轻量编辑 |
| OpenCV | 5.x | Apache-2.0 | 关键帧/质量/特征 |
| TransNetV2 | 模型/代码候选 | 代码 MIT（仓库元数据）；权重另行审查 | 仅基线/实验，不默认绑定 |
| sherpa-onnx | 最新稳定候选 | Apache-2.0 代码；模型独立 | CPU 语音候选 |
| WhisperX | 最新稳定候选 | BSD-2-Clause 代码；模型独立 | 依赖重，作为对照/后续 |

FFmpeg 参考：<https://ffmpeg.org/legal.html>。项目安装细节见[FFmpeg 安装与验证](development/ffmpeg-setup.md)，阶段决策见[ADR-006](adr/006-media-toolchain.md)。

## 6. 数据库与运行环境

- 当前 Windows 服务 `MySQL80` 正在运行；已检测客户端 8.0.46。Phase 01 首先尝试连接该真实 MySQL 8.x 服务并查询服务端版本，不要求立即卸载。
- MySQL 8.4 LTS 仅作为升级/部署候选；不能在真实服务端版本已验证前把客户端 8.0.46 写成服务端版本。
- MySQL 8.4 的准确补丁、支持周期和 apt/apt-like 包版本在部署时锁定；本次官网文档页发生技术错误，精确 patch 状态记为 `NOT_VERIFIED`。
- SQLAlchemy/PyMySQL 连接字符集 UTF-8，时区 UTC。
- Docker Compose 为部署候选；Docker 未在 PATH 检测到，不能据此断定未安装。Phase 01 不伪造启动通过。
- Windows 开发机可作为测试机；最终 Linux 部署兼容性需在 CI/服务器验证。

## 7. 可选模型策略

### 视觉编码

优先选择 CPU 可运行的轻量开源模型/传统特征基线。具体模型必须满足：

- 模型权重允许研究/竞赛/分发用途；
- 输出向量可版本化；
- 输入尺寸/批处理可控；
- 不用人脸身份识别才能工作；
- 无外部数据传输时可本地运行。

### 语音

sherpa-onnx 或 WhisperX 作为候选，先在 Phase 03 小样本比较 CPU 时延、中文 CER/WER、字数、模型大小和许可。模型代码与权重分别记录。

### 意图

规则解析器 + 本地/远程可替换 LLM。离线无模型时仍能提取明确时长、画幅、必须/禁止素材等结构化约束；不能因为没有 LLM 就伪造意图成功。

## 8. 许可证初筛

| 依赖族 | 主要许可证 | 注意 |
| --- | --- | --- |
| FastAPI/SQLAlchemy/Alembic/Pydantic | MIT | 保留版权声明 |
| NumPy/SciPy/NetworkX/Uvicorn | BSD 类 | 检查二进制打包组件/NOTICE |
| OpenCV/OR-Tools/AndroidX | Apache-2.0 | 保留 NOTICE，专利条款 |
| FFmpeg | LGPL/GPL 依构建 | 构建参数、链接、source offer、编解码器 |
| MySQL | GPLv2（Community） | 部署/分发方式需许可审查 |
| 模型代码/权重 | 各自不同 | 两者不能混为一个许可证 |

完整策略见[隐私与许可](09-privacy-and-licensing.md)。Phase 00 不选择项目 LICENSE。

## 9. 依赖锁定与升级

1. Phase 01 生成 Python lock、Gradle dependency verification/checksum 和版本目录。
2. 每次升级记录来源、安全原因、许可证变更、测试结果。
3. 数值依赖（NumPy/SciPy/OpenCV/OR-Tools）升级必须重跑算法基线，不得假定结果不变。
4. Android 依赖升级必须在 min API 29 和多台真机/模拟器 smoke test。
5. 模型权重升级必须新建 `model_id/version`，旧实验仍可复现。
6. 禁止运行时从任意 URL 加载代码/权重；固定哈希和来源白名单。

## 10. Phase 01/02.0 环境准备清单

1. 保留系统 Python 3.14、JDK 21、MySQL 8.0.46，不卸载/修改全局环境。
2. 为 CoFrame 建立独立 Python 3.12 环境；记录解释器路径、pip/uv 版本和 lockfile。
3. 连接现有 MySQL80，记录真实服务端版本、字符集、时区、账号权限；不创建正式业务表。
4. 为 Android 选择 JDK 17 toolchain 和 Gradle Wrapper；在空工程构建后再锁定 AGP/Kotlin/Compose/CameraX/Media3 组合。
5. 已完成项目级 FFmpeg/FFprobe 安装、哈希、构建参数、工具能力和许可证边界记录。
6. 查找/配置 Android SDK 与 adb，记录 build-tools/compileSdk/targetSdk；不在此阶段创建业务界面。
7. 评估 Docker 是否可用；不可用时保留本地运行方案和 Linux CI 部署备选。
8. 生成机器能力清单：CPU/内存/磁盘/可选 GPU；本阶段已有 CPU/RAM 查询限制时标 `NOT_VERIFIED`，不得夸大。
9. 验证 `uuid6.uuid7()` 的 RFC 9562 字节布局、时间单调性、线程/进程并发唯一性和 MySQL BINARY(16) 映射。
10. 任何“兼容通过”必须有构建/导入/测试证据，不能用 metadata 或 PATH 状态替代。
