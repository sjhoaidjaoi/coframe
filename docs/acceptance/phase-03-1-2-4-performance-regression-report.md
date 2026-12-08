# CoFrame Phase 03.1.2.4 PERF-01 回归报告

复检日期为 2026-12-06（Asia/Shanghai）。权威用例身份以 `.tools/phase-03-1-2-4/regression-junit-r4.xml` 为准，历史汇总为 389 项、0 失败、0 错误、2 跳过。以 `(classname, name)` 多重集核对本次执行范围，保留历史跳过状态及新增用例的区别。

## 发现和修复

初版直接优化 v0.1 共享源码，导致 CoShot 定向测试退出 `1`，18 项均因旧版源码哈希保护失败。最终恢复旧版完整 Python 源码字节，将新打分器放进 `coshot_explain_v023/core.py`，仅由 v0.2.3 融合入口选用。旧版两个包共 10 个 Python 文件与基线快照的 SHA-256 逐项相同，v0.1 的冻结配置加载成功。对两版融合扫描比较 Python AST，差异只有构造的核心检测器类。

首次全量尝试还在 3 个后端模块收集时被根目录 `.env` 权限拦截，退出 `2`。本次利用已有 `COFRAME_ENV_FILE` 入口，将其指向明确不存在的局部文件。继续在仓库根目录执行原有 `-m "not mysql"` 范围，保持后端源码、测试和真实数据库隔离，未读取 `.env` 的值。初次尝试的日志保存在 `perf-01`，最终结果保存在 `perf-01/final`。

## 命令和检查

```powershell
$env:PYTHONPATH = "$PWD;$PWD/algorithms/src;$PWD/contracts/src;$PWD/evaluation/src"
$dir = '.tools/phase-03-1-2-4/perf-01/final'
$env:COFRAME_ENV_FILE = "$dir/unused.env"
& .venv/Scripts/python.exe -B -m pytest -q --color=no backend/tests tests -m "not mysql" `
  --basetemp "$dir/pytest-full-non-mysql" --junitxml "$dir/full-non-mysql.junit.xml"
```

Ruff lint 和格式检查覆盖 `core.py`、v0.2.3 `fusion.py`、性能测量脚本和新增测试，均退出 `0`。Mypy 检查 v0.2.3 包的 6 个 Python 文件，退出 `0`。`git diff --check` 退出 `0`，仅输出既有工作区文件的行尾提示。

## 最终结果

| 检查 | 通过 | 跳过 | 失败 / 错误 | 退出码 |
| --- | ---: | ---: | ---: | ---: |
| 新增性能测试与现有性能配置测试 | 8 | 0 | 0 / 0 | 0 |
| CoShot 定向及困难边界 | 68 | 0 | 0 / 0 | 0 |
| B1–B4、帧索引与 PTS | 173 | 1 | 0 / 0 | 0 |
| 锁定 B3 环境定向 | 11 | 0 | 0 / 0 | 0 |
| 权威非 MySQL 全量 | 405 | 1 | 0 / 0 | 0 |

全量 JUnit 共 406 项，包含历史 389 项的全部身份，新增 17 项来自 R6.1 的 10 项脱敏测试及本专项 7 项。历史用例本次为 388 项通过、1 项跳过。原来因本机素材权限跳过的运动补偿用例，本次使用已授权素材通过。主环境继续保留 B3 模块的历史收集跳过，现有锁定 PySceneDetect 0.7.3 环境单独运行 11 项并全部通过。

全量用时 164.44 s。MySQL 标记的 27 项被排除。全量保留 1 条 FastAPI/Starlette 测试客户端依赖弃用警告。各项原始命令、输出与 JUnit 见 `perf-01/final/*.log` 和 `*.junit.xml`，机器可读抽取与历史用例覆盖见 `phase-03-1-2-4-performance-comparison.json`。

性能测试按位对照奇偶样本窗口、NaN 列、全缺失和不足四帧的背景统计，验证 VFR 的负 PTS、非整 tick 目标和等距规则。完整流式 A/B 对比的 44 个控制件及公开样例均保持原始 PTS、时间戳、候选分数、先后顺序与区间，未发现数值差异。长视频端到端结果详见优化报告。

## 归档和工作区保护

| 归档 | 实测 SHA-256 |
| --- | --- |
| R5 公共包 | `2254cb2f8a13bcb8e15402673540876971bb6cab127b87bb854549a6ba4e0472` |
| R5 内部包 | `ce8a038728d0f13d1f042a966498a385ba13c97bba4f8f88713ac354da960c0c` |
| R6 公共包 | `3401b3cd0b907f87e2e913a4fca1bfc264ffd5b573672e6921977cdaeb63e006` |

三个归档均与任务开始时的 SHA-256 相同。冻结配置、长视频索引和对照组清单哈希也一致。Git HEAD 保持 `4d28cb4ff2765bd31e2f1fbe842c2aecdcf7a6ef`，既有工作区修改保留。无真实 MySQL 测试、视觉 API、PASS1/PASS2 或 `blind_test` 素材读取。
