# SPICEUnion

[![CI](https://github.com/Snappersontheprowl/SPICEUnion/actions/workflows/ci-eda-free.yml/badge.svg)](https://github.com/Snappersontheprowl/SPICEUnion/actions/workflows/ci-eda-free.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](./LICENSE)

**Execution, result-reading, and generic metric-extraction infrastructure for
circuit simulation automation.** SPICEUnion maintains a C++17 core library,
language bindings, and a Python Spectre execution component, with downstream
integration contracts for parameter sweeps and design-space exploration.

The long-term goal is a consistent workflow across languages: provide a valid
netlist, declare variable parameters, run simulations, and build metric extraction
on top. The C++/pybind11 and Python Spectre paths currently have distinct APIs,
failure semantics, and distribution boundaries; shared ownership does not mean
they already share one runtime or result model.
Project responsibilities and non-goals are defined in the
[project charter](doc/develop_doc/00_项目总览/00_项目章程.md) (Simplified Chinese).

> 中文版见 [下文](#中文版chinese)。Simplified-Chinese readers can jump to the
> Chinese section below.

## Which one are you?

**I want to use SPICEUnion** (call it from Python or embed it in C++):

- 3-minute start: [Python users](#python-users-3-minute-start) /
  [Quick start](#quick-start);
- full end-user guide (Simplified Chinese):
  [`doc/usage/README.md`](doc/usage/README.md);
- install with `pip install spiceunion` or build from source (below).

**I use the Python Spectre execution component** (for example, from `yield_opt`):

- see [`spectre_cl/README.md`](spectre_cl/README.md) for its source-checkout
  entry points, dependencies, and downstream contract; it is not part of the
  current `spiceunion` wheel/sdist.

**I want to contribute or develop SPICEUnion**:

- start with [`CONTRIBUTING.md`](CONTRIBUTING.md) (conventions + CI/CD map);
- developer doc map:
  [`doc/develop_doc/README.md`](doc/develop_doc/README.md);
- how documentation participates in development:
  [`doc/develop_doc/DEVELOP_GUIDE.md`](doc/develop_doc/DEVELOP_GUIDE.md).

## What problem does it solve?

Circuit design, optimization, and parameter-scan projects usually need
hundreds or thousands of simulations: change parameters -> run simulator ->
read results -> repeat. Doing that by hand (shell scripts, ad-hoc parsing) is
slow and brittle. The C++ library and its Python binding package this loop as
an embeddable execution path:

- submit a batch of parameter states (`ParameterState`) or user cases
  (`SimulationCase`);
- the library starts / reuses real simulators, executes concurrently, and
  returns results **in input order**;
- each task's `.raw` outputs stay in its own worker directory, and a unified
  reader turns them into typed results;
- a single task failure, timeout, or simulator crash does not poison the rest
  of the batch.

User-facing main path:

```text
Simulation
  -> declare parameters
  -> run SimulationCase batch
  -> SimulationResult
  -> read signals
```

The maintained Python Spectre component provides a separate
`GenericEvaluator.run(states, parse_func)` path, using its own daemon pool and
result readers. Both paths belong to SPICEUnion; neither currently delegates
its execution to the other.

Internal execution path:

```text
ParameterState batch
  -> Evaluator
  -> ordered worker pool
  -> SimulatorSession
  -> worker work directory
  -> caller-owned result reading
  -> ordered TaskResult list
```

## Feature highlights

**Execution**

- user workflow facade (`Simulation` / `SimulationResult`) that hides worker
  and result-directory plumbing;
- `Evaluator` batch facade with per-task failure isolation and ordered return;
- Spectre interactive backend (SKILL handshake, parameter injection,
  `(sclRun "all")`, completion detection);
- Ngspice batch backend with built-in RC AC / RC TRAN / resistor-divider DC
  tasks.
- declarative metrics (`metrics=[...]`): extract DC / AC / TRAN derived metrics
  inside workers before the worker is released back to the pool; original
  artifacts are still retained, so `read_*` keeps working.
- simulator discovery and diagnostics: `find_simulator()` honors
  `SPICEUNION_SPECTRE` / `SPICEUNION_NGSPICE`; a manual `spiceunion doctor`
  reports which simulators are available.

**Results**

- one unified ResultIR: `ScalarResult`, `DcSweep`, `AcResponse`,
  `AcDerivedView`, `TranWaveform`;
- PSF result directory discovery and reading driven by an execution-declared
  `ResultFormat`; PSFASCII is parsed by the built-in parser, BINPSF by the
  optional libpsf backend, and content sniffing is only a fallback for unknown
  formats;
- Ngspice `wrdata` AC / TRAN / DC sweep parsing;
- AC math helpers (magnitude/phase, UGBW, phase margin) and transient
  settling-time helper.

**Language bindings**

- C++17 public API under `include/su/`;
- optional pybind11 Python bindings (workflow + result helpers + result
  types), module name `spiceunion`;
- C ABI: draft / deferred.

**Python Spectre component**

- `spectre_cl/src/spectre_interactive/`: `GenericEvaluator`, daemon lifecycle,
  worker isolation, PSF readers, metric primitives, and profile loading;
- maintained and versioned with SPICEUnion, preserving existing downstream
  imports and call contracts;
- circuit-specific recipes live in the optional private `external/profiles/` submodule or the caller;
  optimizers, objectives, and yield-analysis algorithms remain downstream.

Optional third-party reference projects are pinned as Git submodules under
`spectre_cl/refer_projects/`. They are not build/runtime dependencies;
see the [reference guide](spectre_cl/refer_projects/README.md) for
on-demand initialization and updates.

## Repository layout

```text
include/su/      public C++ API
src/workflow/    user workflow facade implementation
src/core/        evaluator and shared execution types
src/pool/        ordered worker-pool adapter
src/session/     Spectre / Ngspice session backends
src/parse/       ResultIR helpers and optional libpsf backend
src/toolchain/   simulator discovery / version probing
bindings/python/ optional pybind11 bindings
spectre_cl/      maintained Python Spectre execution component (source checkout only)
external/        optional private materials submodule (PDK stays local)
tests/           GoogleTest suites and fixtures
doc/             end-user guide + internal development docs (Simplified Chinese mostly)
local/           local run outputs / external build products (not versioned)
old/             retired assets for the whole project (only README is versioned)
build/           CMake build products (not versioned)
third_party/     vendored build recipes for third-party dependencies
packaging/       wheel / conda-forge release materials
.github/         GitHub Actions pipelines (cloud CI + published-package regression + self-hosted CI)
```

## Quick start

### Prerequisites

- a C++17 compiler;
- CMake >= 3.20;
- git;
- [OrderedConcurrentPool](https://github.com/Snappersontheprowl/OrderedConcurrentPool)
  cloned as a sibling of this repository (MIT).

The default build needs **no EDA tools, no license, and no PDK**.

### Build and run the default test suite

```bash
git clone https://github.com/Snappersontheprowl/SPICEUnion.git
git clone https://github.com/Snappersontheprowl/OrderedConcurrentPool.git
cd SPICEUnion
cmake --preset default
cmake --build --preset default
ctest --preset default --output-on-failure
```

If the pool repository lives elsewhere, pass
`-DSPICEUNION_ORDERED_POOL_SOURCE_DIR=/path/to/OrderedConcurrentPool`.

### Optional presets

| Preset | Purpose |
|---|---|
| `default` | default tests, no external EDA tools |
| `external` | real Spectre / Ngspice external tests |
| `libpsf` | enable the libpsf PSF result backend |
| `external-libpsf` | real-netlist end-to-end: external sim + libpsf parsing |
| `python` | pybind11 Python bindings |
| `python-libpsf-pic` | Python bindings + libpsf (PIC static link) |

External-simulation presets are **opt-in**: they require your own licensed
simulator and locally supplied PDK files. Shared netlists, profiles, tests, and
documentation are independently versioned in the private `external/` submodule;
the public repository records only its URL and pinned commit. PDK stays local.
The whole `external/` tree remains excluded from current release packages.

本地 Spectre 材料位于 `<SPICEUnion>/external/`，包含 `netlist/`、`pdk/`、
`profiles/` 与 `tests/`，由独立 Private 仓库作为可选子模块维护，公开主仓只跟踪版本指针。
PDK、缓存和运行产物仍仅本地保留，当前 wheel/sdist 不包含 `external/`。
公开构建和公共 CI 不需要私有材料；有权限的维护者按
[私有材料接入](doc/usage/private_materials.md) 初始化，不使用全量递归克隆获取私有依赖。
`spectre_cl/` 是由 SPICEUnion 统一维护、提交的 Python Spectre 执行组件，
不再拥有独立 `.git`。其源码、测试和维护文档由本仓库跟踪；原有模块路径与
`GenericEvaluator` 等 API 保持不变，供 `yield_opt` 等下游继续直接使用。
它不是 `spiceunion` 的 pybind11 binding，当前不打入 sdist 或 wheel；
组件使用方式及依赖见 [spectre_cl/README.md](spectre_cl/README.md)。
`SPICEUNION_SPECTRE_MATERIALS_DIR` 默认是 SPICEUnion 根目录，而非 `external/`
本身；材料放在其他位置时，显式设置为包含 `external/` 的上级目录。

已有构建目录迁移后需显式更新 CMake 缓存，例如：

```bash
cmake --preset external -DSPICEUNION_SPECTRE_MATERIALS_DIR="$PWD"
```

安装包模式的真实 Spectre 冒烟使用同名环境变量；自托管 CI 的
`SPECTRE_MATERIALS_DIR` secret 应指向 runner 实际可访问的材料绝对路径。

初始化私有材料后，Python profile 测试从 SPICEUnion 根目录运行：

```bash
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s external/tests
python external/netlist/BGR_AMP/sweep_design.py --help
```

上述入口使用装有 Python 分析依赖的 `design_automation` 环境；扫描产物写入
`SPICEUnion/local/runtime/`。Python 主线测试可在根目录执行
`PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s spectre_cl/test`。
原独立仓库的 Git 历史仅保存在
忽略跟踪的 `local/archive/` 中；参考副本与组件本地数据继续保留在原位、不入库。

### Python quick check (after building the `python` preset)

```bash
PYTHONPATH=build/python/bindings/python python3 -c "import spiceunion; print(spiceunion.version())"
```

More examples live in `bindings/python/examples/`.

### Python users: 3-minute start

No C++/CMake needed. From a fresh environment:

```bash
# install the library only (a simulator is never installed by SPICEUnion)
pip install spiceunion
# or install the latest development build straight from Git:
# pip install git+https://github.com/Snappersontheprowl/SPICEUnion.git

# check what this machine can run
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

Reading existing result files needs no simulator at all; see
`bindings/python/examples/`. Real simulation additionally requires your own
ngspice / Spectre installation — `spiceunion doctor` tells you if it is
missing and how to provide it.

## Documentation

Most project documentation is Simplified Chinese; the doc map and conventions
start at `doc/develop_doc/README.md`:

- `doc/usage/README.md` — end-user guide: install, read results, run simulations,
  and failure semantics (Simplified Chinese);
- `00_项目总览/01_当前事实状态.md` — current capability, verification results,
  and boundary ledger (the single source of truth);
- `00_项目总览/02_架构总览.md` — layered architecture and execution/reading
  pipelines;
- `00_项目总览/03_开发路线图.md` — what is next;
- `10_阶段记录/` — per-milestone design background (M1–M6);
- `20_专题记录/` — cross-milestone design topics.
- `doc/develop_doc/DEVELOP_GUIDE.md` — how documentation should participate in a
  feature development (Simplified Chinese).

## Boundaries and known limitations

- generic metric extraction and mathematical primitives are in scope;
  circuit-specific recipes belong in profiles or callers, not hard-coded in
  the generic core;
- optimizers, objectives, penalties, yield-analysis algorithms, and design
  decisions are downstream responsibilities; PDK development/distribution,
  GUI, and a full netlist IR are not project responsibilities;
- SPICEUnion does **not** install, download, or manage real simulators
  (Spectre / Ngspice). It only detects executables already present on the
  machine (`SPICEUNION_SPECTRE` / `SPICEUNION_NGSPICE` or PATH) and calls them;
  when missing, `spiceunion doctor` tells the user how to provide one
  themselves.
- parsing boundaries verified against real netlists: PSFXL transient returns
  `unsupported_format`; PSFASCII is supported by the built-in parser; BINPSF is
  supported through optional libpsf; legacy sensitivity and a fully native
  BINPSF parser are not implemented;
- Python bindings currently cover workflow + result reading; starting
  simulations from Python is supported through `Simulation`;
- the separate Python Spectre component retains its callback API and failure
  semantics; it is not the pybind11 binding and is not bundled in current
  wheels/sdists. MATLAB bindings and a formal C ABI are not implemented;
- PyPI releases are available (current `spiceunion` 0.2.0, default wheel without
  libpsf); performance numbers are not yet systematically measured.

## Contributing

Contributions are welcome. Please start with
[`CONTRIBUTING.md`](./CONTRIBUTING.md), which points to:

- code and collaboration conventions in `AGENTS.md`;
- the documentation map and the single source of truth for facts;
- the local verification gate: `scripts/verify_all_presets.sh`;
- cloud CI and self-hosted CI pipelines under `.github/workflows/`.

By contributing, you agree that your contributions are licensed under
Apache-2.0.

## License

SPICEUnion itself is licensed under
[Apache-2.0](./LICENSE). Third-party components are used under their own
licenses:

| Component | Use | License |
|---|---|---|
| [henjo/libpsf](https://github.com/henjo/libpsf) | optional BINPSF result backend | LGPL-3.0 (built from source; not distributed with this repo) |
| pybind11 | optional Python bindings | MIT (fetched at build time) |
| GoogleTest | test framework | BSD-3-Clause (fetched at build time) |
| OrderedConcurrentPool | sibling dependency | MIT (see its `LICENSE`) |
| PySpectre | optional reference-only submodule | MIT (see the pinned upstream `LICENSE`) |
| skillbridge | optional reference-only submodule | LGPL-3.0 (see the pinned upstream `LICENSE`) |

`third_party/libpsf/CMakeLists.txt` is this project's own CMake recipe for the
upstream libpsf and is released under Apache-2.0.

---

# 中文版（Chinese）

## 你是哪类读者？

**想使用 SPICEUnion**（用 Python 调用或嵌入 C++）：

- 3 分钟上手：[快速开始](#快速开始)，含 Python 用户小节；
- 使用者完整指引：[`doc/usage/README.md`](doc/usage/README.md)；
- 安装：`pip install spiceunion`，或按下文从源码构建。

**使用 Python Spectre 执行组件**（例如由 `yield_opt` 调用）：

- 从 [`spectre_cl/README.md`](spectre_cl/README.md) 查看源码接入、依赖与下游契约；
  该组件不包含在当前 `spiceunion` wheel/sdist 中。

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
Python Spectre 组件入口：`GenericEvaluator.run(states, parse_func)`，使用自身的
daemon pool 和 reader，不调用 C++ 执行层。
定位、职责与非目标以[项目章程](doc/develop_doc/00_项目总览/00_项目章程.md)为准。

## 核心能力

- **执行层**：用户工作流 facade（`Simulation`/`SimulationResult`）；
  `Evaluator` batch facade；Spectre interactive backend（SKILL handshake、
  参数写入、`(sclRun "all")`、完成判定）；Ngspice batch backend；
  工具链探测（`SPICEUNION_SPECTRE` / `SPICEUNION_NGSPICE` 自动发现 + 版本解析）。
- **指标提取**：`metrics=[...]` 声明式取 DC / AC 派生 / TRAN 派生指标，在 worker
  归还前完成；产物仍保留，`read_*` 继续可用（保留策略不在本方案范围内）。
- **结果层**：统一 ResultIR；产物格式由执行层声明交付（`ResultFormat`），
  PSFASCII 内置解析、BINPSF 走可选 libpsf；AC 数学 helper 与 settling time。
- **多语言**：C++17 公开 API（`include/su/`）；可选 pybind11 Python 绑定
  （`Simulation` 工作流 + 结果读取）；C ABI 暂缓。
- **Python Spectre 组件**：`spectre_cl/src/spectre_interactive/` 维护独立的 Python
  执行器、常驻进程池、PSF reader、指标原语与 profile 加载，保持现有下游契约。

## 快速开始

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
预设需要你自己的 simulator 许可与本地 PDK。根 `external/` 的网表、profile、测试和
文档由可选私有子模块管理，公开仓库只记录版本指针；PDK 不入库，wheel/sdist 不捆绑材料。
网表中的既有绝对 include 需按本机 PDK 布局核对，检出源码不等于仿真环境已配置完成。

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
- Python Spectre 组件保留自身的回调 API 与失败语义，不是 pybind11 binding，
  也不在当前 wheel/sdist 中；MATLAB binding 和 C ABI 正式实现尚未落地；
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
