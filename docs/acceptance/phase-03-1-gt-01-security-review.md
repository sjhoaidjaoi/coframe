# CoFrame Phase 03.1-GT-01 基础安全审查

审查日期：2026-12-06（Asia/Shanghai）

本轮审查现有 Python、Android/Gradle、FFmpeg/FFprobe、OpenCV/NumPy 依赖以及路径、子进程、API、资源限制和日志归档边界。按要求没有把本地源码、密钥、私人媒体或敏感项目文件上传给外部扫描服务。

## 结论

- 当前测试范围内没有新复现 P0 任意命令执行、路径穿越、跨域文件读取或凭据泄露。
- Python 项目环境和评测锁已通过 OSV 扫描；Android/Gradle 扫描器不可用，FFmpeg 上游安全公告未核对，因此不能宣称整个产品没有依赖漏洞。
- 正式项目成员权限仍未实现，服务不得开放公网或多用户生产使用。
- `SEC-DEPENDENCY-VULN-01` 保持未关闭。

```text
LOCAL_CODE_AND_PATH_REVIEW=PASS_FOR_TESTED_SCOPE
PYTHON_PROJECT_AND_EVALUATION_OSV_SCAN=PASS_NO_KNOWN_VULNERABILITIES
DEPENDENCY_VULNERABILITY_DATABASE_SCAN=PARTIAL
ANDROID_VULNERABILITY_DATABASE_SCAN=BLOCKED_TOOL_UNAVAILABLE
FFMPEG_SECURITY_MAINTENANCE_STATUS=NOT_VERIFIED
FINAL_PRODUCT_SECURITY_SIGNOFF=NOT_GRANTED
```

## Python 环境

当前项目解释器为 Python 3.12.16。实际环境记录到 46 个已安装 distribution，完整清单见 [python-packages.json](evidence/phase-03-1-gt-01/python-packages.json)。

主要版本：

| 包 | 版本 |
| --- | --- |
| FastAPI | 0.165.0 |
| Starlette | 1.10.0 |
| SQLAlchemy | 2.1.9 |
| PyMySQL | 1.2.4 |
| Pydantic | 2.14.4 |
| cryptography | 50.0.2 |
| NumPy | 2.5.5 |
| opencv-python | 5.1.0.95 |

`uv.lock` 当前记录 44 个 package，lock revision 5。CoShot 的 NumPy/OpenCV 依赖在独立评测锁 `evaluation/dependencies/shot-baselines-win-amd64.lock` 中，而不是主 `pyproject.toml` 的运行依赖。当前主 `.venv` 已安装它们，但未来接入 Worker 时必须明确打包和启动依赖，已归入 `INT-COSHOT-WORKER-01`。

### 扫描状态

- `pip-audit`：隔离安装在 `.tools/phase-03-1-gt-01/pip-audit-tool`，版本 2.10.1。
- `safety`：未安装。
- CycloneDX Python 工具：未安装。
- 漏洞数据库来源：OSV，通过 `pip-audit --vulnerability-service osv`。
- 项目 `.venv` 中 46 个 distributions：未发现已知漏洞，原始 JSON 为 [pip-audit-project.json](evidence/phase-03-1-gt-01/pip-audit-project.json)。
- 评测锁中 13 个 distributions：未发现已知漏洞，原始 JSON 为 [pip-audit-evaluation-lock.json](evidence/phase-03-1-gt-01/pip-audit-evaluation-lock.json)。
- 只发送包名和版本，没有上传源码、媒体、配置或本地路径。

首次直接扫描评测锁时，pip-audit 尝试解析 Python 3.14 的 NumPy wheel，与锁文件中的 cp312 wheel 哈希不一致，扫描未完成。随后使用 `--disable-pip --no-deps` 直接读取已锁定的包名/版本并查询 OSV，扫描通过。该失败属于跨解释器 wheel 选择问题，不是锁文件被篡改；原始锁文件未被修改。工具尝试和原始报告见 [security-tool-attempts.json](evidence/phase-03-1-gt-01/security-tool-attempts.json)。

## Android/Gradle

直接依赖版本来自 `android/app/build.gradle.kts`：

| 组件 | 版本 |
| --- | --- |
| Android Gradle Plugin | 9.5.3 |
| Kotlin Compose plugin | 2.2.10 |
| Compose BOM | 2026.11.01 |
| androidx.core core-ktx | 1.19.1 |
| activity-compose | 1.13.0 |
| lifecycle | 2.11.1 |
| CameraX | 1.7.0 |
| Media3 | 1.11.1 |
| OkHttp | 5.5.1 |
| kotlinx-coroutines | 1.11.0 |
| Espresso | 3.7.0 |

使用项目内 Gradle 9.6.0 和 JDK 17，以 `--offline` 成功解析 `debugRuntimeClasspath`，949 行原始依赖树保存在 [android-debug-runtime-dependencies.log](evidence/phase-03-1-gt-01/android-debug-runtime-dependencies.log)。该日志证明依赖可解析，不是 CVE 扫描。

环境没有 OWASP Dependency-Check、Gradle dependency vulnerability scanner 或可用漏洞数据库；没有新增构建插件。Android 漏洞扫描为 `BLOCKED_TOOL_UNAVAILABLE`。

## FFmpeg / FFprobe

固定版本为 FFmpeg 9.1，Gyan.dev essentials build，上游 source commit `74e4393595`。二进制 SHA-256 与锁文件一致：

- FFmpeg：`ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07`
- FFprobe：`df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08`

发行状态仍是内部研发/测试，未经公开发行、专利和编解码器许可批准。FFmpeg 上游安全公告数据库、受影响 commit 和补丁状态未在线核验，因为本轮未获外部网络审查授权；状态为 `NOT_VERIFIED`。

## 用户输入与路径

### 标注工具

- 只绑定 `127.0.0.1`/`::1`/`localhost`，其它 host 被拒绝。
- 素材路由只接受工作包中的 asset ID；文件通过受控 dataset root 解析。
- JSONL 最大 4 MiB；请求体长度必须显式给出。
- 服务端重新验证标注人员、角色、类别、帧号、源 PTS、时基和源/索引摘要。
- 单标注文件内重复 hard-cut、重叠渐变和渐变内硬切会在导出前拒绝。
- 新 GT 工作包只选择 train/validation 的授权自然真实视频，不打开 blind label 或 blind media。

### 产品媒体域

- manifest 相对路径拒绝 NUL、绝对路径、盘符和 `..`，并检查解析后仍位于媒体根内。
- 导入源拒绝 symlink/reparse point、空文件和超大文件。
- 正式存储对象使用 SHA-256 派生路径，不使用原文件名。
- FFmpeg/FFprobe 只通过参数数组执行，不拼接 shell 字符串。
- 当前默认上限包括：单文件 2 GiB、时长 4 小时、媒体域 20 GiB、最低空闲 10 GiB、探测超时 30 秒、任务超时 1800 秒。

本轮现有测试与新增诊断支持这些控制；没有对所有恶意媒体变体再次做 fuzz。

## API 权限边界

本阶段的媒体 API 仍使用本机 `media_scope`、授权 manifest 和回环限制，不是正式 Project/成员权限模型。当前状态：

- 本地测试范围：`PASS_FOR_TESTED_SCOPE`
- 正式跨用户/跨项目授权：`NOT_IMPLEMENTED`
- 授权撤回传播：`NOT_IMPLEMENTED`
- 公网或多用户生产开放：`FORBIDDEN`

对应问题为 `SEC-PROJECT-AUTH-01`，P1，计划 Phase 08。

## 资源耗尽与损坏输入

已有证据覆盖空文件、文本冒充 MP4、截断文件、无视频、不支持编解码、超时长、损坏输入、子进程超时和进程树终止。当前新标注工具还覆盖 4 MiB 上限、frame index 越界和源哈希变化拒绝。

安全定向回归：

- 首次受限沙箱运行：`20 passed, 2 failed`。两个失败均发生在存储原子提交的 `os.link`，错误为 `WinError 5`，没有到达产品校验结论。
- 普通 Windows 重跑：`22 passed, 0 failed, 0 errors`，覆盖路径穿越、symlink/reparse 拒绝、命令样式文件名、超时长、工具缺失/篡改、子进程树超时和输出上限。
- 两次 JUnit 分别保留为 `security-junit-initial.xml` 和 `security-junit.xml`。

未覆盖：

- 大规模恶意 MP4/WebM fuzz；
- HTTP/SSE 长连接和高并发压力；
- 超大 JSONL 分块与磁盘占满的组合测试；
- Android 端恶意媒体。

这些列为本轮未执行的安全范围，不写成通过。

## 日志与归档隐私

- 搜索 `docs` 未发现当前本地用户名残留。
- 新生成的标注证据在复制到 `docs/acceptance/evidence/` 前会使用路径脱敏。
- 4 份历史验收报告中的本地用户名路径已替换为 `<LOCAL_PATH>`，技术结论和指标未变。
- 本轮没有归档键、Token、数据库密码、私人视频或 blind labels。

仍需在最终公开归档执行完整的 secret/path/license 扫描。该检查本轮只针对已生成文本和路径，不等于完整发布安全审计。

## 未执行和阻断项

| 项目 | 状态 |
| --- | --- |
| Python 项目环境及评测锁 CVE 扫描 | `PASS`，OSV 未发现已知漏洞 |
| Android/Gradle CVE 数据库扫描 | `BLOCKED_TOOL_UNAVAILABLE` |
| FFmpeg 上游安全公告核对 | `NOT_RUN` |
| OpenCV/NumPy CVE 核对 | `PASS`，所在 Python 环境与评测锁通过 OSV |
| 在线漏洞数据库 | Python 使用 OSV；Android/FFmpeg 未使用可用数据库 |
| 完整恶意媒体 fuzz | `NOT_RUN` |
| 正式项目权限与撤回 | `NOT_IMPLEMENTED` |

如负责人需要 Android/FFmpeg 在线漏洞扫描，应另行批准可信扫描器、网络访问范围、依赖清单提交方式和敏感路径处理。不得用 Ruff、Mypy、pytest、Gradle dependency tree 或 Python OSV 结果冒充 Android/FFmpeg 扫描结论。
