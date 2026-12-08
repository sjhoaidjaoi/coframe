# GT-01-R1 Android 与 FFmpeg 安全核查

核查日期为 2026-12-06（Asia/Shanghai）。本轮使用本机依赖图、二进制和公开公告。未向外部发送项目依赖清单、源码、媒体或标注数据。

## Android 修复前依赖图

Gradle 9.6.0、JDK 17 的 `--offline --no-daemon --console=plain -g <隔离缓存> -p android :app:dependencies --configuration debugRuntimeClasspath` 退出码为 0。默认缓存尝试退出码为 1，失败在解析 AGP 9.5.3 插件。将既有 Gradle 模块和解析元数据复制到工作区隔离缓存后，重新离线执行通过。

当前与历史依赖树的 `debugRuntimeClasspath` 部分逐行一致，共 930 行（含配置标题），去除约束、应用版本替换后得到 144 个唯一 Maven 坐标，解析失败行 0。规范化树 SHA-256 为 `445386666a4351a8e4fe9af89675e6c623cd3ba6c57c4f45b1d59cba0b6f1104`。原始新日志摘要为 `a3e0a2f08ea32127c2fd966331a113371a330644eefa8eced44fbe514e8dbe6e`，保存在本机诊断目录。历史原始日志摘要为 `9273fc3fe035e60cd5cd0c393bcac0c4662d23ba5b22fac344828452ea4c1ce9`。[历史依赖树](evidence/phase-03-1-gt-01/android-debug-runtime-dependencies.log)

| 修复前配置 | SHA-256 |
| --- | --- |
| `android/app/build.gradle.kts` | `3737a9a1866d88800f7ddfbf9a9719b1342f2ec190468ddf0b20e2995003769a` |
| `android/build.gradle.kts` | `65097b5add65917f158fe862a35881f104186524535fadc03c3fcfa44eda4b60` |
| `android/gradle.properties` | `c90f221b958d4ad8c4bdc17c6b57909b454fec6d9361fba4a740bbf1968fe486` |
| `android/settings.gradle.kts` | `830e5127fecec8d0e5b03ebe7e4bba0540c2acbb3856d62690d64701ecec8836` |
| `android/gradle/wrapper/gradle-wrapper.properties` | `e74d4f107d2feab989b9a041a02e2d2b85567ff48415c9c7add5ecc19abd19f9` |

前三项与 GT-01 原证据哈希一致。已核对的锁定依据为显式版本、Compose BOM、Gradle wrapper 和重新解析的树。仓库 Android 目录无独立全图 Gradle lockfile。历史树覆盖 debug 运行时。本轮另解析了 release 运行时，构建插件和独立测试配置的完整漏洞复核待执行。[原配置摘要](evidence/phase-03-1-gt-01/dependency-inventory.json)

### 公告与扫描结果

- 当前运行时选择 `com.squareup.okhttp3:okhttp-android:5.5.1`。CVE-2026-129482 公告为中危，前提是使用证书固定；Android 应用源里只有默认 `OkHttpClient()` 构造，当前调用未配置 `CertificatePinner`。本轮只完成对当前调用路径的适用性检查。该公告的 GitHub 记录暂未映射 Maven 包，也应保留人工公告核对。[GHSA-p22c-cv6w-qc6x](https://github.com/advisories/GHSA-p22c-cv6w-qc6x) · [维护方问题记录](https://github.com/lysine-dev/okhttp/issues/9724)
- 将当前树的选择版本转换为含 Maven PURL 的 CycloneDX SBOM。使用经官方发布 SHA-256 校验的 OSV-Scanner 2.7.1 执行 `scan source --offline --all-packages --sbom <SBOM> --format json --output-file <结果>`。二进制 SHA-256 为 `7121dcf420aefbbf89a7f0050c4d3094e079ff93afd334dfc96f16b02ec85800`。首次二进制直链失败，经官方 Releases Assets API 取得同一制品。[扫描器发布](https://github.com/google/osv-scanner/releases/tag/v2.7.1) · [OSV 离线模式](https://google.github.io/osv-scanner/usage/offline-mode/) · [OSV 数据导出](https://google.github.io/osv.dev/data/#data-dumps)
- 默认网络访问 OSV Maven 库返回 curl 7，两条公开下载路径分别返回 curl 35 和 56。随后使用 Google Cloud Storage JSON 下载接口成功取得官方公开数据。ZIP 共 7,278 个记录，CRC 校验通过，SHA-256 为 `5a6d6ef03ef1de137e4ad45c98d0354f002d0c8d479d558e9c05bd1e8b2f070c`。
- 修复前离线遍历该数据库，对 144 个当前坐标比对明确受影响版本与 Maven 范围。命中 12 条待比对范围，最后确认 1 条公告。比较器处理已匹配坐标的数字版本端点。若遇到不能确定顺序的后缀，核查脚本报错。修复前 SBOM SHA-256 为 `2be3e775ba235774b88326b96444b998249e66b56ac7784a6629f0f4272e540f`。此结果来自本地直接匹配 OSV 数据。
- `androidx.media3:media3-common:1.11.1` 引入 `com.google.guava:guava:33.3.1-android`，命中 CVE-2026-102554。Google CVE 的 CVSS v4 为高危。该漏洞需要应用反序列化不可信 Java 对象，当前应用源码未找到该入口。加入 Guava `33.7.2-android` 约束，沿用 Android 版。维护方发布记录标明修复和相应运行时依赖，版本仍采用 Apache-2.0。保留对不可信 Java 原生反序列化的禁止范围。[Google 维护方公告](https://github.com/google/guava/security/advisories/GHSA-xxph-c9ww-hj94) · [CVE 记录](https://www.cve.org/CVERecord?id=CVE-2026-102554) · [修复版发布](https://github.com/google/guava/releases/tag/v33.7.2)

### Guava 修复后的复核

修复后 `android/app/build.gradle.kts` SHA-256 为 `8cbdc9810d7f91c1c61abc63ef6b2a4688f72b5a153aef37e63fdbeee29f4496`。Gradle 在 app 正常配置中选中 Guava `33.7.2-android`，其 Maven POM 为 Central 官方制品，传递依赖 `failureaccess` 更新为 1.0.3。原 OSV 数据快照上的直接匹配与官方扫描器结果一致。

| 运行时 | 坐标数 | SBOM SHA-256 | OSV-Scanner |
| --- | --- | --- | --- |
| debug 修复前 | 144 | `2be3e775ba235774b88326b96444b998249e66b56ac7784a6629f0f4272e540f` | 退出码 1，命中 GHSA-xxph-c9ww-hj94 / CVE-2026-102554 |
| debug 修复后 | 144 | `e6b802524c6beae60db30430279d98104331c8636a16cbfb55c4d8f43d2b0346` | 退出码 0，数据库无匹配 |
| release 修复后 | 139 | `8e68716143abcf5e33affdb574cebcf80ec505ae510d9d910a5b7370e22a59a9` | 退出码 0，数据库无匹配 |

修复后，`:app:assembleDebug :app:testDebugUnitTest :app:lintDebug` 随 debug 依赖解析运行，退出码 0，单元测试 5/5。首次 Guava 验证命令失败于 PowerShell 参数解析，修正后正常执行。release 首次离线依赖报告虽退出 0，仍有 `navigationevent-android:1.1.0 FAILED`，未作为扫描输入。通过现有公开仓库重新解析成功后，使用完整 release 图执行扫描。真机运行、release APK 构建和签名为 `NOT_RUN`。

这些结果覆盖所列 Maven 图和该日期的 OSV 快照。公开公告核对还覆盖了缺少 Maven 坐标映射的 OkHttp 公告。

## FFmpeg 与 FFprobe

`.tools/ffmpeg/9.1` 的两个可执行文件 `-version` 均为 Gyan.dev essentials 9.1。各有 60 个配置标志，顺序和内容逐一匹配 `infra/toolchains/ffmpeg.lock.json`。运行时实查包含 `sftp`、`zmq`、`azmq`、`signalstats`、`tmidequalizer`、DASH 和 WAV，未列出 `libmodplug` 解复用器。构建配置启用静态链接、GnuTLS、libcurl、libssh 和 libzmq，无 mbedTLS 构建标志。Gyan 声明的发布源码与官方镜像标签 `n9.1` 指向同一个 commit `74e4393595cf2b5857f0da925c4e0dd74ea306e5`。官方发布页确认 9.1 发布于 2026-11-20。本轮未自行重建发布二进制。[Gyan 构建记录](https://www.gyan.dev/ffmpeg/builds/) · [官方标签](https://api.github.com/repos/FFmpeg/FFmpeg/git/ref/tags/n9.1) · [FFmpeg 发布页](https://ffmpeg.org/download.html)

| 本机二进制 | SHA-256 |
| --- | --- |
| `ffmpeg.exe` | `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07` |
| `ffprobe.exe` | `df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08` |

核对了 [FFmpeg 官方安全页](https://ffmpeg.org/security.html)，页面列出了部分分支的修复和 commit。9.1 的适用性继续结合发布信息、构建配置和 CVE 发布机构公告核对。

| 已核对项目 | 当前判断与限制 |
| --- | --- |
| CVE-2026-135722、135737、135738、135742（高危） | 公告影响范围为 FFmpeg <9.1。GitHub compare 返回 WAV 修复 `0b1c279b62af` 是标签祖先。该标签文件历史分别含局部对比度滤镜样本裁剪提交 `0be74c0eabff`、统计直方图修复 `8edf97d293ab`、ZMQ 消息大小修复 `86173e1001e8`。ZMQ 的主分支公告提交与发行分支分叉，已依据发行分支对应实现补充验证。[WAV](https://www.vulncheck.com/advisories/ffmpeg-before-9.1-heap-buffer-overflow-via-wav-muxer-peak-envelope-writer) · [tmidequalizer](https://github.com/FFmpeg/FFmpeg/commit/0be74c0eabff) · [signalstats](https://github.com/FFmpeg/FFmpeg/commit/8edf97d293ab) · [ZMQ](https://github.com/FFmpeg/FFmpeg/commit/86173e1001e8) |
| CVE-2026-135706（高危） | 公告同样限制于 <9.1，且当前构建未启用该 libmodplug 解复用器。[发布机构公告](https://www.vulncheck.com/advisories/ffmpeg-before-9.1-heap-buffer-overflow-via-libmodplug-demuxer) |
| CVE-2026-135733（中危，含 9.1） | `zmq/azmq` 存在于二进制。当前产品和 GT-01 调用路径使用固定滤镜，未启用这两项。继续禁止用户自定义滤镜和启用 ZMQ 命令套接字。[发布机构公告](https://www.vulncheck.com/advisories/ffmpeg-through-9.1-insecure-default-binding-in-zmq-and-azmq-filters) |
| CVE-2026-137076（低危，含 9.1） | 公告涉及跨用户复用同一解码上下文。核查路径按任务启动子进程，当前仅用于本机受控流程。正式多用户部署需复核进程隔离和上游修复。[发布机构公告](https://www.vulncheck.com/advisories/ffmpeg-through-9.1-information-disclosure-via-frame-buffer-pool-reuse) |
| CVE-2026-107675（中危） | 公告影响至 9.0.2。本机 9.1 构建含 `sftp`，源码补丁祖先关系未核实。产品媒体 Runner 保留 `-protocol_whitelist file`，GT-01 只接收校验后的本地素材。[NVD](https://nvd.nist.gov/vuln/detail/cve-2026-107675) |
| 构建内静态库抽查 | 发布者 README 记载 libssh 0.12.2-1 和 curl `curl-8_23_0-379-g9637d6b844`。libssh 0.12.2 公告包含 CVE-2026-59843 修复。curl 8.23.0 上游版本页在本次查询时列出 0 项公开漏洞。后者对应发行标签，构建后的具体 commit 与其他静态库仍需逐一核对。[libssh 公告](https://www.libssh.org/2026/07/28/libssh-0-12-2-security-release/) · [curl 8.23.0](https://curl.se/docs/vuln-8.23.0.html) |

在已查询的高危公告中，未确认当前 FFmpeg 工具链的在用路径命中受影响版本。针对所列组件的公告核对已有可复核证据，完整静态库清单、逐条补丁祖先验证和全量漏洞结论仍为 `BLOCKED`，因此 `SEC-DEPENDENCY-VULN-01` 保持 `OPEN`。当前限定为已授权本地素材、应用固定滤镜和本机运行。公网、多用户生产和处理不可信来源的发布门禁继续生效。
