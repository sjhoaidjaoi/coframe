# Python 依赖锁定记录

## 环境

- 锁文件：`uv.lock`
- Python：CPython 3.12.16，由 uv 隔离安装
- 包管理：uv 0.13.10
- 安装模式：`--link-mode copy`
- 解析规模：41 个包

## 直接运行依赖

| 包 | 锁定版本 |
| --- | --- |
| FastAPI | 0.165.0 |
| Uvicorn | 0.55.0 |
| SQLAlchemy | 2.1.9 |
| Alembic | 1.20.1 |
| Pydantic | 2.14.4 |
| pydantic-settings | 2.16.3 |
| PyMySQL | 1.2.4 |
| cryptography | 50.0.2 |
| uuid6 | 2025.0.1 |

## 直接开发依赖

| 包 | 锁定版本 |
| --- | --- |
| HTTPX | 0.29.0 |
| Pytest | 9.2.0 |
| Ruff | 0.17.6 |
| Mypy | 2.4.1 |

## 兼容与许可

- 所有版本来自 PyPI 稳定元数据并成功解析到 Python 3.12。
- 实际可安装性已由 `uv sync --locked` 验证。
- 传递依赖与哈希见 `uv.lock`。
- 精确许可证文本和 SBOM 在公开发布许可审查中补齐。
- NumPy、SciPy、OpenCV、NetworkX、OR-Tools及模型未在本阶段安装。
- 不得把“可安装”描述为业务功能或算法兼容性通过。

## 更新规则

```powershell
.tools\bin\uv.exe lock
.tools\bin\uv.exe sync --locked --link-mode copy
```

升级后必须重跑 Ruff、Mypy、Pytest、真实 MySQL 集成测试和 Android 全量构建，并记录版本变化原因。
