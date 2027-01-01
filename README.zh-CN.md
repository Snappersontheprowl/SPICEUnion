# SPICEUnion

[![CI](https://github.com/Snappersontheprowl/SPICEUnion/actions/workflows/ci-eda-free.yml/badge.svg)](https://github.com/Snappersontheprowl/SPICEUnion/actions/workflows/ci-eda-free.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](./LICENSE)

[English](README.md) | 简体中文

## 你是哪类读者？

**想使用 SPICEUnion**（用 Python 调用或嵌入 C++）：

- 3 分钟上手：[快速开始](#快速开始)，含 Python 用户小节；
- 使用者完整指引：[`doc/usage/README.md`](doc/usage/README.md)；
- 安装：`pip install spiceunion`，或按下文从源码构建。

**使用 Python Spectre 执行组件**（例如由 `yield_opt` 调用）：

- 从 [`spectre_cl/README.md`](spectre_cl/README.md) 查看独立包 `spiceunion-spectre` 的安装方式、依赖与下游契约；
  该组件不包含在当前 `spiceunion` wheel/sdist 中。
- [Python Xyce 批处理](spectre_cl/src/spectre_interactive/README.md#xyce-单批次执行)默认保留完整输出，可选在整批校验通过后精简存档。
- [Python 分组调度](spectre_cl/src/spectre_interactive/README.md#批量请求与资源)让不同设计共用并发上限，支持按样本 ID 复跑。

**想参与开发 / 贡献**：

- 先读 [`CONTRIBUTING.md`](CONTRIBUTING.md)（协作约定 + CI/CD 地图）；
- 开发者文档地图：[`doc/develop_doc/README.md`](doc/develop_doc/README.md)；
- 文档如何参与开发：[`doc/develop_doc/DEVELOP_GUIDE.md`](doc/develop_doc/DEVELOP_GUIDE.md)。

## 项目是什么

SPICEUnion 是面向电路仿真自动化的**执行、结果读取与通用指标提取基础设施项目**。
项目维护 C++17 核心库、语言绑定及 Python Spectre 执行组件，为上层应用提供参数化
仿真、并发执行、工作空间管理、结果读取和通用指标计算能力，并维护下游接入契约。

长期目标是让不同语言用户围绕“提供合法网表 → 声明可变参数 → 启动仿真 →
搭建上层指标提取”的相同逻辑使用项目。并发调度、仿真器协议与结果格式处理属于
基础设施职责；当前 C++/pybind11 与 Python Spectre 仍是两条独立实现路径，
尚未统一 API、失败语义或发布方式，也未实现 MATLAB 入口。

C++/binding 用户主链路：`Simulation` → 声明参数 → 提交 `SimulationCase` batch →
`SimulationResult` → 读取信号或指标。
Python Spectre 从 `spectre_interactive` 导入 `read_circuit_definition` 和 `open_circuit`。
调用方提交完整物理状态，按需获取指标、导数和状态。规格和优化策略由下游维护。
定位、职责与非目标以[项目章程](doc/develop_doc/00_项目总览/00_项目章程.md)为准。

## 核心能力

- **执行层**：用户工作流 facade（`Simulation`/`SimulationResult`）；
  `Evaluator` batch facade；Spectre interactive backend（SKILL handshake、
  参数写入、`(sclRun "all")`、完成判定）；Ngspice batch backend；
  工具链探测（`SPICEUNION_SPECTRE` / `SPICEUNION_NGSPICE` 自动发现 + 版本解析）。
- **指标提取**：`metrics=[...]` 声明式取 DC / AC 派生 / TRAN 派生指标，在 worker
  归还前完成；产物仍保留，`read_*` 继续可用（保留策略不在本方案范围内）。
- **结果层**：统一 ResultIR；产物格式由执行层声明交付（`ResultFormat`），
  PSFASCII 内置解析、BINPSF 走可选 libpsf；支持 AC 派生指标和建立时间。
  通用 AC 裕度计算要求唯一向下的 0 dB 交越。声明式提取自动识别 `.stb` 的 `loopGain`，
  直接传入该曲线时需显式指定 `spectre_loop_gain=true`。
- **多语言**：C++17 公开 API（`include/su/`）；可选 pybind11 Python 绑定
  （`Simulation` 工作流 + 结果读取）；C ABI 暂缓。
- **Python Spectre 组件**：`spectre_cl/src/spectre_interactive/` 维护独立的 Python
  执行器、常驻进程池、PSF reader、指标原语与 profile 加载，保持现有下游契约。

## 快速开始

### Python 用户：3 分钟上手

无需先配置 C++ 或 CMake；SPICEUnion 不会安装真实仿真器：

```bash
pip install spiceunion
spiceunion doctor
```

```python
import spiceunion as su

with su.Simulation(netlist_path="input.scs", simulator="spectre", workers=4) as sim:
    sim.add_parameter("wp")
    results = sim.run([{"wp": 14e-6}])
    if results[0].ok():
        ac = results[0].read_ac("out")
```

读取已有结果无需仿真器；启动真实仿真需要自行准备 Spectre 或 ngspice、所需模型及许可。
完整使用方式见[使用指引](doc/usage/README.md)，示例见
[Python 示例目录](bindings/python/examples/)。

### C++ 源码构建

默认构建**不需要任何 EDA 工具 / license / PDK**。前置：C++17 编译器、CMake
3.20+，以及 sibling 仓库
[OrderedConcurrentPool](https://github.com/Snappersontheprowl/OrderedConcurrentPool)
（MIT）。

```bash
git clone https://github.com/Snappersontheprowl/SPICEUnion.git
git clone https://github.com/Snappersontheprowl/OrderedConcurrentPool.git
cd SPICEUnion
cmake --preset default
cmake --build --preset default
ctest --preset default --output-on-failure
```

预设一览：`default`（无外部 EDA）、`external`（真实外部仿真）、`libpsf`、
`external-libpsf`（真实网表端到端）、`python`、`python-libpsf-pic`。真实仿真
预设需要你自己的 simulator 许可与本地 PDK。根 `external/` 的网表、profile、可复现实验、测试和
文档由可选私有子模块管理，公开仓库只记录版本指针；PDK 不入库，wheel/sdist 不捆绑材料。
网表中的既有绝对 include 需按本机 PDK 布局核对，检出源码不等于仿真环境已配置完成。
共享网表统一位于 `external/netlists/<工艺>/<电路>/`。独立输入可先行纳入，正式评估方案由 `external/evaluators/<电路>/plans/` 声明。
公开构建与公共 CI 不要求私有材料，有权限的维护者按
[私有材料接入](doc/usage/private_materials.md) 初始化并分别维护两个仓库。

`SPICEUNION_SPECTRE_MATERIALS_DIR` 指向包含 `external/` 的上级目录，通常为
SPICEUnion 根目录，不是 `external/` 本身。已有构建缓存可显式更新：

```bash
cmake --preset external -DSPICEUNION_SPECTRE_MATERIALS_DIR="$PWD"
```

### Python Spectre 独立包

复用一个 `open_circuit` 返回的服务，在每次 `evaluate` 时显式选择是否求导。
实际可用的方法和指标由私有电路配方声明。独立网表实验使用 `InteractiveSession`。
从 SPICEUnion 根目录安装并验证通用主线。

```bash
python -m pip install ./spectre_cl
python -m unittest discover -s spectre_cl/test
```

初始化私有材料后再运行电路 profile 测试：

```bash
python -m pip install -e "./spectre_cl[binary]" -e "./external[experiments]"
python -m unittest discover -s external/tests
```

材料、PDK 和运行结果不会因为执行测试而自动进入公开仓库；公开 CI 不执行私有 profile，
真实材料仿真 job 也不在公开仓库运行。组件说明见
[spectre_cl/README.md](spectre_cl/README.md)。

## 文档入口

- `doc/usage/README.md`：使用者指引（安装、读结果、跑仿真、doctor 与边界）；
- `doc/develop_doc/README.md`：开发文档地图与维护规范；
- `doc/develop_doc/DEVELOP_GUIDE.md`：一次功能开发的文档参与流程使用指导；
- `00_项目总览/01_当前事实状态.md`：当前能力、验证数字与边界总账（事实唯一来源）；
- `00_项目总览/02_架构总览.md`：分层架构与执行/读取链路；
- `00_项目总览/03_开发路线图.md`：下一步施工；
- `10_阶段记录/`：M1–M6 阶段背景；`20_专题记录/`：跨阶段专题。

## 边界与不足

- 通用指标提取机制与数学原语属于项目职责；具体电路指标配方位于 profile 或调用方，
  不硬编码进通用核心；
- 目标函数、penalty、优化器、良率分析算法及电路设计决策属于下游；不负责 PDK 研发与
  授权分发、GUI、完整 netlist IR；
- SPICEUnion **不负责安装/下载/管理真实仿真器**（Spectre / Ngspice）：只探测机器上
  已存在的可执行文件（`SPICEUNION_SPECTRE` / `SPICEUNION_NGSPICE` 或 PATH）并调用；
  缺失时 `spiceunion doctor` 提示用户自行安装；
- 解析边界（真实网表实测）：PSFXL transient 明确返回 `unsupported_format`；
  PSFASCII 内置支持、BINPSF 走可选 libpsf；legacy sensitivity 与完整原生
  BINPSF parser 未实现；
- Python 已支持第一版 workflow binding；真实 simulator smoke 需显式开启；
- Python Spectre 组件通过 `open_circuit` 接收完整物理状态，独立于 pybind11 binding，
  当前仅提供源码入口；MATLAB binding 和 C ABI 正式实现尚未落地；
- PyPI 已发布（当前 `spiceunion` 0.2.0，默认 wheel 不含 libpsf）；性能数字未
  系统实测。

## 参与贡献

欢迎任何形式的参与，请先读 [`CONTRIBUTING.md`](./CONTRIBUTING.md)：里面有协作
约定（`AGENTS.md`）、文档地图、本地门禁 `scripts/verify_all_presets.sh` 与 CI
说明。提交即表示你的贡献按 Apache-2.0 授权。

## 许可证

本体采用 Apache-2.0（见 [LICENSE](./LICENSE)）。第三方组件按各自许可使用：
libpsf（LGPL-3.0，构建期以源形式获取）、pybind11（MIT）、GoogleTest
（BSD-3-Clause）、OrderedConcurrentPool（MIT）。`third_party/libpsf/` 下的
CMake 配方是本项目为上游 libpsf 编写的构建配方，随本项目以 Apache-2.0 发布。

第三方参考子模块 PySpectre（MIT）、skillbridge（LGPL-3.0）按各自上游 LICENSE 使用，
不是 SPICEUnion 的构建/运行依赖，也不进入当前 Python 安装包。
可选初始化与固定版本更新见[参考项目说明](spectre_cl/refer_projects/README.md)。
