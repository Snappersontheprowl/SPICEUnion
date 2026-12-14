# tests

本目录由 SPICEUnion 统一管理。以下单模块命令在 `spectre_cl/` 下运行；
从 SPICEUnion 根目录回归全部主线测试使用：

```bash
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s spectre_cl/test
```

`ci-eda-free` 的独立 `python-spectre` job 在 Python 3.10 / 3.12 上仅运行本目录，
只安装 NumPy，不需要真实仿真器、PDK、OCP 或任何子模块。
`external/tests/` 由私有材料仓库独立验证，不在公开 CI 中运行。

主要回归入口

- `test_public_api.py`、`test_circuit_definition.py`、`test_circuit_service.py` 覆盖包根、定义身份与公开调用。
- `test_circuit_evaluator.py`、`test_sensitivity_evaluator.py` 覆盖生命周期、预检与两种求导方式。
- `test_interactive_session.py`、`test_psf_ascii_reader.py` 覆盖交互协议与原始记录解码。

- `test_package_native.py`
  - canonical package 基线与目录状态
- `test_spectre_daemon.py`
  - 并发/工作区隔离 smoke
- `test_yield_opt_contract.py`
  - 回调式 `GenericEvaluator` 的独立契约测试

## 当前推荐入口

```bash
python -m unittest test.test_package_native
```

### 常用 smoke

```bash
python -m unittest test.test_spectre_daemon
python -m unittest test.test_yield_opt_contract
```

## Workspace 生命周期回归

`test_workspace_lifecycle.py` 在临时目录和模拟 worker 上检查 namespace 所有权、
停止后的默认回收、显式保留、重载、并发解析、失败回收及失败重试，不启动真实 Spectre。

```bash
conda run --no-capture-output -n design_automation python -m unittest test.test_workspace_lifecycle
```
