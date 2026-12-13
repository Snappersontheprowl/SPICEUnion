# Spectre Python 执行组件

本目录保留既有 `spectre_interactive` 能力，由 **SPICEUnion 统一维护和提交**，
不是独立 Git 仓库。现有路径、模块名与调用契约不变，下游无需因为 Git 归属变化改写调用。

项目整体定位与非目标以[项目章程](../doc/develop_doc/00_项目总览/00_项目章程.md)为准；
本文只说明 Python Spectre 组件的职责、使用方式与接入契约，不另立项目定位。
VSCode 开发时打开 SPICEUnion 根目录，共享设置统一位于根 `.vscode/`，
包含原组件的 Conda 环境管理设置；Python 解释器按本机环境选择。

## 能力与边界

- `GenericEvaluator`：批量提交参数状态，按输入顺序返回解析结果。
- `PhysicalEvaluator`：复用同一执行池，返回结构化物理性能与可选 MOS 工作点，分别报告执行结果缺失、解析失败和工作点缺失。
- `DaemonPool` / `SpectreDaemon`：常驻进程、并发 worker、工作目录隔离与生命周期管理。
- PSFASCII / libpsf reader：通用结果读取。
- `metric_primitives` / `task_library`：数学指标原语与结果读取 helper。
- `profile_runner`：加载共享材料中的电路级 profile。
- `sensitivity/`：差分求导与原生偏导链式组合、通用指标导数原语；不包含电路模型装配。
- `CircuitEvaluator`：固定配置的可选性能/物理参数Jacobian入口，懒启动提供方、完整请求互斥、
  预设差分与原生链托底、输入恢复及顺序批次；电路提供方显式注入，不自动导入实验配方。

电路业务指标放在 SPICEUnion 根 `external/profiles/`；算法、优化策略与实验决策
属于 `yield_opt` 等调用方。本组件并非 `bindings/python/` 的 pybind11 binding，
本次归并不替换任何实现，也不改变现有 `spiceunion` 发布包。

本组件提供指标提取的通用原语和回调机制，不定义优化目标、penalty 或良率分析算法。
下游物理评估推荐 `PhysicalEvaluator.run(states, parse_func, operating_point_devices=...)`，
返回保序的 `PhysicalEvaluation` 列表；底层 `GenericEvaluator.run(states, parse_func)`
仍返回任意解析结果，单项失败可能为 `None`。启动与清理错误可抛异常。
这两类入口均不同于 C++/binding 的状态和 ResultIR，
统一维护不表示两条路径已经统一运行时或失败语义。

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

在 SPICEUnion 根目录使用本机 `design_automation` Python 环境。
结果计算需要 NumPy；native PSF 读取需要 Python libpsf；真实仿真需要可用的 Spectre、
合法网表、可访问的 PDK 及正确 include。具体依赖取决于使用的 reader/profile。

```bash
conda activate design_automation
PYTHONPATH="$PWD/spectre_cl" python -c 'from src.spectre_interactive.generic_evaluator import GenericEvaluator; print(GenericEvaluator)'
```

`yield_opt` 当前通过 `<SPICEUnion>/spectre_cl` 加载
`src.spectre_interactive.*`，通过 `<SPICEUnion>/external/profiles` 加载 profile；
当前物理性能/工作点接入使用 `PhysicalEvaluator`，规格、参数化、概率、预算和证据归档
由下游维护；既有有限扰动响应不自动变成导数。具体电路原生提供方尚未发布为独立正式profile。
固定配置入口的首版通用协议已落地，具体电路仍须发布并验收提供方；不表示已有训练路径迁移。
组件不要求调用方访问任何 Git 元数据。
组件尚不包含在 SPICEUnion wheel/sdist 中，以上入口需要源码检出。

## 验证

以下命令均在 SPICEUnion 根目录执行；Python 主线测试不启动真实 Spectre：

```bash
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s spectre_cl/test
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s external/tests
python external/netlist/BGR_AMP/sweep_design.py --help
```

第二条需要有权限并已初始化私有 `external/` 子模块；仅原生工艺表达式对照用例需要本机 PDK，
缺失时跳过。第三条仅查看帮助不启动仿真，实际扫描需要本机 PDK 和 Spectre。
修改执行器时优先回归 `test_spectre_daemon.py`、`test_workspace_lifecycle.py`、
`test_yield_opt_contract.py`；真实仿真再核对根 `external/pdk/`。
共享扫描脚本与迁入的历史运行结果均位于根 `local/runtime/`；显式配置 Python evaluator
工作空间时也使用该根目录，默认共享内存路径与清理策略不变。
