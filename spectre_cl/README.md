# Spectre Python 执行组件

本目录保留既有 `spectre_interactive` 能力，由 **SPICEUnion 统一维护和提交**，
不是独立 Git 仓库。下游通过固定电路服务提交物理状态。

[Xyce 单批次执行](src/spectre_interactive/README.md#xyce-单批次执行)提供独立的 Python 网表执行和结果读取入口。默认保留完整记录，批处理可通过 `xyce_artifacts('compact')` 在校验后精简输出。

项目整体定位与非目标以[项目章程](../doc/develop_doc/00_项目总览/00_项目章程.md)为准；
本文只说明 Python Spectre 组件的职责、使用方式与接入契约，不另立项目定位。
VSCode 开发时打开 SPICEUnion 根目录，共享设置统一位于根 `.vscode/`，
包含原组件的 Conda 环境管理设置；Python 解释器按本机环境选择。

[频域指标提取](src/spectre_interactive/README.md#calc_ugbw_and_pmac_data)区分普通 AC 和 STB 返回比。通用裕度计算在无交越或交越不明确时抛出 `ValueError`。

`sigma_traces` 默认严格检查 ACMatch 贡献列。需要逐项补算的配方可指定 `allow_missing=True`，此时缺列在对应频点记为复数 NaN。调用方须在返回前将其转为缺项或补算，重复列、错误格式和截断文件仍会报错。

## 固定电路评估

从包根读取物理定义，按任务打开服务，在样本循环外管理会话。

```python
from spectre_interactive import read_circuit_definition, open_circuit

definition = read_circuit_definition(configuration)
with open_circuit(configuration, output, sensitivity=True, method=method,
                  expected_definition_id=definition.fingerprint) as circuit:
    for state in states:
        result = circuit.evaluate(state, sensitivity=True, metrics=rows, parameters=columns)
```

- `configuration` 指向私有配方，`output` 使用新的运行目录。`state` 包含完整物理参数。
- `metrics` 选择指标行，`parameters` 选择求导列，逐次请求可以更换。列名序列表示所有行共用同一组列。支持稀疏求导的配方还接受 `parameters={"metric_a": ("width",), "metric_b": ("length",)}`，只返回指定项。支持按需执行的配方在启动前核对每次请求的资源预算。
- 仅性能任务在打开和请求时均指定 `sensitivity=False`，请求省略 `parameters`。
- 配方声明可选的 `native_chain`、`finite_difference` 及求导列。检查结果的 `status` 和质量标记。
- `core/` 定义物理类型，`evaluation/` 校验请求并约定配方协议，`circuit_evaluator.py` 管理一次请求的生命周期。
- `runtime/` 管理进程通信和命令构造，`results/` 解析原始记录，`sensitivity/` 计算导数。
- 批量请求使用 `circuit.evaluate_many(states, sensitivity=False)`，预检通过后按原序回传。支持分组的配方按设计和工况复用模板。用 `sample_ids` 标记样本，传入 `only_ids` 可[只复跑选定行](src/spectre_interactive/README.md#批量请求与资源)。
- 独立网表实验直接使用 `InteractiveSession`，由实验脚本负责解析和快照。

下游责任边界见主文档中的
[Python Spectre 组件与下游契约](../doc/develop_doc/20_专题记录/08_PythonSpectre组件与下游契约.md)，
模块 API 与调用示例见 [实现说明](src/spectre_interactive/README.md)。

## 目录与管理

以下路径相对本目录，`../external/` 相对 SPICEUnion 根目录定位：

| 路径 | 职责 | Git 管理 |
| --- | --- | --- |
| `src/spectre_interactive/` | 维护中的 Python 实现 | SPICEUnion 跟踪 |
| `test/` | 主线与下游契约测试 | SPICEUnion 跟踪 |
| `../external/` | 网表、profile 及材料测试 | 独立私有子模块，主仓只记录指针 |
| `../external/pdk/` | 本机 PDK 与工艺入口 | 本地保留，不入库 |
| `../external/simulation_experiments/` | 可复现实验、探索性网表及结论 | 私有材料仓库跟踪，非正式执行实现 |
| `docs/` | 本地实验指南、资产说明与命令行参考快照 | 本地保留，不入库 |
| `refer_projects/` | 第三方参考项目，非构建或运行依赖 | 目录 README 与指定子模块入库 |
| `../local/runtime/` | 全项目统一运行产物，包含迁出的组件结果 | 本地保留，不入库 |
| `../old/` | 全项目废弃资产，包含迁出的组件历史材料 | 仅目录 README 入库 |

保留 `spectre_cl`、`spectre_interactive` 及模块文件的现有名称，因为它们是下游依赖入口。
新增实现只进入 `src/spectre_interactive/`；通用测试使用 `test/test_<模块或行为>.py`。
参考资料和运行产物不承载正式实现；本地指南与产物不入库，实验材料由私有仓库跟踪。
第三方项目仅记录子模块来源与固定提交，不复制源码到父仓库。可选初始化与更新见
[第三方参考项目说明](refer_projects/README.md)。
实验资产统一位于根 `external/simulation_experiments/`，不在执行组件内维护平行实验目录；
`refer_projects/` 保存固定版本的第三方参考项目。可选本地实验指南与命令行快照位于
`docs/`，不纳入当前源码分发；
实验输出继续集中在根 `local/runtime/spectre_try/`，学习笔记位于根 `doc/study_notes/`。
组件原有废弃资产已迁至根 `old/`，本组件内不再维护平行历史归档目录。
原有运行产物已合并到根 `local/runtime/`，组件 `local/` 也已移除；历史快照中的
绝对路径保持不变，复跑前需核对，不以旧路径链接维持入口。

职责契约和问题归档统一放入根 `doc/develop_doc/`，写作规范只维护根
`doc/README_GUIDE.md`，组件主线不再维护独立文档树或 `TODO`；
`docs/` 的本地指南和私有实验说明不替代主文档与根任务入口。
未完成事项统一进入根 `TODO`。
提交在 SPICEUnion 根目录执行，不在本目录初始化新仓库。
原独立 Git 历史保存在根 `local/archive/spectre_cl/20261125_160409/`，不随仓库分发。

## 使用与依赖

从 SPICEUnion 根目录使用 Python 3.10 及以上版本安装。发行名为 `spiceunion-spectre`，
导入名为 `spectre_interactive`。它与 C++ 绑定 `spiceunion` 可独立安装或共存。

```bash
python -m pip install ./spectre_cl
python -I -c 'from spectre_interactive import open_circuit, read_circuit_definition'
```

基础安装包含 NumPy 依赖。需要离线安装包时可执行
`python -m pip wheel --no-deps ./spectre_cl -w local/wheels`。公开 wheel 仅包含通用 Python 实现。

使用私有电路或开发下游时，先[装配材料](../doc/usage/private_materials.md)，再在调用方环境中执行

```bash
python -m pip install -e "./spectre_cl[binary]" -e "./external[experiments]"
```

`binary` 为二进制 PSF 读取安装 libpsf，`experiments` 为实验安装 SciPy 和 psutil。
`external` 仅支持可编辑安装，配方和网表留在检出目录。移动目录后重新安装。
`yield_opt` 直接导入包根，在装配时校验定义指纹，无需修改 Python 搜索路径。
真实仿真还需要 Spectre、许可证和可访问的 PDK。

## 验证

以下命令均在 SPICEUnion 根目录执行；Python 主线测试不启动真实 Spectre：

```bash
python -m unittest discover -s spectre_cl/test
python -m unittest discover -s external/tests
python -m external.simulation_experiments.gpdk045.bgr_amp_design_sweep.sweep_design --help
```

第二条需要有权限并已初始化私有 `external/` 子模块；仅原生工艺表达式对照用例需要本机 PDK，
缺失时跳过。第三条仅查看帮助不启动仿真，实际扫描需要本机 PDK 和 Spectre。
修改执行器时优先回归 `test_interactive_session.py`、`test_workspace_lifecycle.py`、
`test_yield_opt_contract.py`；真实仿真再核对根 `external/pdk/`。
运行产物写入根 `local/runtime/` 下的独立目录。关闭会话回收进程，保留运行证据。

常驻配方可在完整请求之间按计划回收进程。评估器和固定网表保持不变，具体上限见配方文档。
发生断管、输出读取失败或进程提前退出时，检查异常中的 PID、返回码、协议序号和 `transcript.log`。
返回码为 `None` 表示当时尚未取得退出码。当前评估器停止处理，显式新建评估器才能继续。
