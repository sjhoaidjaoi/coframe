# ADR-005 Phase 01 Android Toolchain and API Baseline

## 决策编号

ADR-005。

## 背景

Phase 01 首次构建使用 `compileSdk=36`，Gradle 在 `checkDebugAarMetadata` 阶段真实失败。锁定后的 Compose BOM `2026.11.01` 中多个 AAR 要求 API 37/37.1，Material3 与 foundation 明确要求至少 API 37/37.1。

## 当前状态

Accepted for Phase 01 engineering baseline after successful local build.

## 约束

- Kotlin、Compose、CameraX、Media3。
- 使用 JDK 17、Gradle Wrapper、官方稳定依赖。
- 不安装 Android Studio，直接使用官方命令行 SDK。
- 保留 JDK 21 与系统 Python 3.14。
- 不提前开发拍摄/剪辑业务。

## 候选方案

| 方案 | 内容 | 结果 |
| --- | --- | --- |
| A | 保持 Compose BOM 2026.11.01，升级 compileSdk 至 37.1，Build Tools 37 | 采用 |
| B | 降低 Compose BOM 至支持 API 36 的旧版本 | 不采用；会主动使用较旧 UI 依赖 |
| C | 关闭 AAR metadata 检查 | 拒绝；掩盖真实兼容错误 |

## 最终决定

- AGP 9.5.3；
- Gradle 9.6.0 Wrapper；
- JDK 17.0.21.1；
- Kotlin built-in 2.2.10 + Compose compiler plugin 2.2.10；
- compileSdk 37.1、targetSdk 37、minSdk 29；
- Build Tools 37.0.0；
- Compose BOM 2026.11.01；
- CameraX 1.7.0；
- Media3 1.11.1；
- OkHttp 5.5.1。

`compileSdkMinor=1` 由 AGP 9.5 DSL 支持，用于选择已安装的 `platforms;android-37.1`。

## 选择理由

该组合来自官方兼容表、Google Maven 稳定元数据，并通过实际 `assembleDebug`、`lintDebug`、`testDebugUnitTest`。没有通过关闭检查或强制忽略 AAR 要求来制造成功。

## 风险

- targetSdk 37 的运行时行为尚未在真机/模拟器验证。
- Gradle lint 可能提示可升级到更新版本；本阶段优先坚持 AGP 官方兼容组合。
- Android 依赖较新，后续需设备矩阵测试。

## 后续验证

- Phase 09 真机与模拟器兼容测试。
- 每次 AGP/Gradle/Compose 升级重新核对官方 compatibility table。
- 若 targetSdk 37 运行时行为造成阻塞，新增 ADR 调整；不得静默降级。

## 重新评估条件

官方发布新的兼容组合、API 37 行为改变客户端关键能力、CI 环境无法安装 API 37.1，或真机测试发现不可接受问题。
