# Android 开发与构建

## 工具链

Phase 01 验证并在 Phase 02.0 复检的构建组合：

- AGP 9.5.3；
- Gradle Wrapper 9.6.0；
- JDK 17.0.21.1；
- Kotlin/Compose compiler 2.2.10（AGP built-in Kotlin）；
- compileSdk API 37.1；targetSdk 37；minSdk 29；
- Build Tools 37.0.0；
- Compose BOM 2026.11.01；
- CameraX 1.7.0；
- Media3 1.11.1；
- OkHttp 5.5.1。

详见 [ADR-005](../adr/005-android-toolchain-phase01.md)。

## 构建

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build_android.ps1
```

或显式运行：

```powershell
$env:JAVA_HOME = (Resolve-Path .tools/jdk17/jdk-17.0.21.1+2).Path
$env:ANDROID_HOME = (Resolve-Path .tools/android-sdk).Path
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
Set-Location android
.\gradlew.bat assembleDebug
.\gradlew.bat lintDebug
.\gradlew.bat testDebugUnitTest
```

APK：`android/app/build/outputs/apk/debug/app-debug.apk`。

## 后端地址

Debug 默认地址为 `http://10.0.2.2:8000`，只用于 Android 模拟器访问本机开发服务。应用内可编辑地址并持久化到本地 SharedPreferences。

真实手机可使用同一局域网地址，或按需使用 `adb reverse tcp:8000 tcp:8000`。不要提交个人 IP。Release 没有默认明文服务，不得依赖任意明文 HTTP。

## 安装

有已授权设备/模拟器时：

```powershell
.\.tools\android-sdk\platform-tools\adb.exe devices
.\.tools\android-sdk\platform-tools\adb.exe install -r android\app\build\outputs\apk\debug\app-debug.apk
.\.tools\android-sdk\platform-tools\adb.exe shell am start -n io.coframe.app/.MainActivity
```

Phase 02.0 已启动现有 Pixel 7/API 35 AVD，安装并验证最新 APK。任务结束后模拟器被关闭；若后续 `adb devices` 为空，该次安装复测就是 `NOT_RUN`，不得沿用其他时间的结果冒充本轮执行。

Phase 02.0 最终 APK：

- 大小：47,207,191 bytes；
- SHA-256：`52D19227E8B6DD450F12693F6506383DF876CE556CF851A8FD9F37168D0775FF`。

## 页面范围

只包含工程验证页：项目名、理念、Phase 02.0 媒体工具准备、后端/MySQL 独立状态、API/契约版本、服务器地址、重试。没有登录、拍摄、相册、上传、项目、剪辑或分享功能。
