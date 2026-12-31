# tests

本目录由 SPICEUnion 统一管理。以下单模块命令在 `spectre_cl/` 下运行；
从 SPICEUnion 根目录回归全部主线测试使用：

```bash
python -m pip install ./spectre_cl
python -m unittest discover -s spectre_cl/test
```

`ci-eda-free` 的独立 `python-spectre` job 在 Python 3.10 / 3.12 上仅运行本目录，
安装独立包及其 NumPy 依赖，不需要真实仿真器、PDK、OCP 或任何子模块。
`external/tests/` 由私有材料仓库独立验证，不在公开 CI 中运行。

主要回归入口

- `test_public_api.py`、`test_circuit_definition.py`、`test_circuit_service.py` 覆盖包根、定义身份与公开调用。
- `test_circuit_evaluator.py`、`test_sensitivity_evaluator.py` 覆盖生命周期、预检与两种求导方式。
- `test_interactive_session.py`、`test_psf_ascii_reader.py` 覆盖交互协议与原始记录解码。
- `test_xyce_batch.py` 覆盖结果读取、分片、共享名额、失败取消和进程回收。能找到 Xyce 时另跑 DC 与瞬态小电路。存档测试检查整批校验后才清理、保留调用方文件和异常现场、失败后可重新占用全部名额。
- `test_package_native.py` 在临时工作目录用 Python 隔离模式验证安装、公开入口与导入边界。
- `test_yield_opt_contract.py` 使用模拟配方验证整批预检、保序与重复状态、逐点工作点读取、失败中止和批次关闭互斥。
- `test_operating_point.py` 检查器件工作点的格式和必需字段。
- `test_workspace_lifecycle.py` 检查目录冲突、启动失败、进程退出、超时强杀和回收重试。会话测试还覆盖原始错误保留和异常退出时的配额释放。

在 `spectre_cl/` 下可单独回归执行层。

```bash
python -m unittest test.test_interactive_session test.test_workspace_lifecycle test.test_yield_opt_contract
```
