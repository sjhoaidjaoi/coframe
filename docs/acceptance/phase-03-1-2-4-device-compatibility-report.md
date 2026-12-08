# CoFrame Phase 03.1.2.4 DEVICE-01 兼容性报告

本轮兼容性证据来自当前 Windows 11 笔记本、项目 Python 3.12 环境、可用的 Python 3.14 环境和真实 MySQL 8.0.46。Linux 与其它物理设备没有可用入口，未虚构结果。

| 检查项 | 状态 | 实际证据 |
| --- | --- | --- |
| Windows 11 build 26300 64-bit | `PASS` | 30 分钟三轮、MySQL Worker 和路径测试均完成 |
| Windows 10 | `NOT_RUN` | 无可用设备 |
| Python 3.12.16 完整 CoShot | `PASS` | 三轮 54,000 帧和 68 项定向测试 |
| Python 3.14.2 核心烟测 | `PASS` | NumPy 2.5.4、OpenCV 5.0.0；CoShot v0.2.3 可导入，空输入稳定返回 0 |
| Python 3.14.2 完整后端 | `NOT_RUN` | 该解释器有 NumPy/OpenCV，但缺少 SQLAlchemy 和 FastAPI；Python 3.12 才是项目目标环境 |
| FFmpeg/FFprobe 定位 | `PASS` | 从系统临时目录、仅保留系统 PATH 运行，仍定位到仓库锁定 `.tools/ffmpeg/9.1` |
| 中文和空格数据集根路径 | `PASS` | 根路径含“兼容性 中文 路径 数据集”；完整处理 18,000 帧 |
| 中文媒体文件名 | `FAIL` | 共享 `IndexedAsset.file` schema 仅接受 ASCII 小写文件名；在 manifest 校验阶段拒绝 |
| 30 分钟长视频 | `PASS` | 三轮完整 54,000 帧 |
| 无独立 GPU 的进程视图 | `PASS` | GPU 可见性变量被清空，三轮未观察到 CoShot GPU compute 进程 |
| 物理无独立 GPU 设备 | `NOT_RUN` | 当前设备有 RTX 5070 Laptop GPU |
| 长时 VFR | `NOT_RUN` | 本轮冻结 30 分钟夹具是 CFR；没有同授权长时 VFR 素材 |
| Linux Worker 子进程恢复 | `NOT_RUN` | 当前仅有 Windows 环境，按要求留待后续专项 |
| MySQL 8.0.46 与 Worker | `PASS` | 真实测试库完成 3 个连续任务、取消、结果读取和重启查询 |

## Python 环境

项目环境为 Python 3.12.16、OpenCV 5.1.0、NumPy 2.5.5。完整 CoShot 和 MySQL Worker 都在此环境实测。

系统 Python 为 3.14.2，OpenCV 5.0.0、NumPy 2.5.4。用相同 `PYTHONPATH` 导入 CoShot v0.2.3 并分析空输入成功，但该环境没有 pytest、SQLAlchemy 和 FastAPI，因此不把它描述为完整产品兼容。Python 3.12 仍是本阶段唯一完整验收环境。

## 中文与空格路径

为避免修改原始夹具，本轮把 10 分钟原始文件复制到独立目录：

`docs` 同级工作区内的 `.tools/phase-03-1-2-4/device-01/兼容性 中文 路径 数据集-v2/`

实际媒体文件名保持 manifest 支持的 ASCII 名称，但其完整绝对路径包含中文和空格。MediaToolchain、FFprobe、FFmpeg、帧索引、哈希核验和 CoShot 均通过，处理 18,000 帧，耗时 27.148 秒，输出 0 条预期边界。

## 已确认缺陷报告

**DEVICE-COMPAT-01：媒体 basename 不支持中文或空格。**

- 位置：`evaluation/src/coframe_evaluation/shot_dataset/coshot_collection.py` 的 `IndexedAsset.file`。
- 当前约束：`^[a-z0-9-]+\.(webm|mp4)$`。
- 实际输入：`中文 空格.mp4`。
- 实际结果：Pydantic `string_pattern_mismatch`，在读取媒体前拒绝 manifest。
- 影响：包含中文和空格的父目录可用；最终媒体文件名本身含中文或空格不可通过当前 CoShot catalog。
- 本轮处理：只记录缺陷，未修改共享 schema，等待负责人决定后续兼容策略。

## 初测失败与重跑

CoShot 定向测试第一次在受限沙箱执行，68 项中 36 项通过、31 项失败、1 项跳过。31 个失败全部在测试夹具 `os.link`/`Path.hardlink_to` 创建硬链接时得到 `WinError 5`，没有进入算法断言。

在普通 Windows 环境重跑同一测试集合后结果为 **67 passed、1 skipped、0 failed、0 errors**，耗时 62.255 秒。两次 JUnit 都保留在证据目录，避免把环境权限失败隐藏成产品通过或产品缺陷。

## MySQL 与 Worker 分离说明

MySQL + Worker 测试使用现有缩略图任务，不使用 CoShot。结果是：

- 三个任务连续执行完成，每任务 7 个事件。
- 一个 Worker cycle 后只有一个任务成功，其余保持 `QUEUED`，证明不是一次把三任务错误合并。
- 排队任务取消后为 `CANCELLED`。
- 三个结果文件在完成时和重建服务后均可读取。
- MySQL 迁移在测试前后均为 `0005_phase024`，没有修改 schema。

这些结果证明媒体任务运行正常，但不构成 CoShot 端到端自动剪辑链路。

```text
PHASE_03_1_2_4_DEVICE_STATUS=OWNER_REVIEW_REQUIRED
PHASE_03_1_2_4_STATUS=PARTIAL
```
