# SPICEUnion

[![CI](https://github.com/Snappersontheprowl/SPICEUnion/actions/workflows/ci-eda-free.yml/badge.svg)](https://github.com/Snappersontheprowl/SPICEUnion/actions/workflows/ci-eda-free.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](./LICENSE)

English | [简体中文](README.zh-CN.md)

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

## Which one are you?

**I want to use SPICEUnion** (call it from Python or embed it in C++):

- 3-minute start: [Python users](#python-users-3-minute-start) /
  [Quick start](#quick-start);
- full end-user guide (Simplified Chinese):
  [`doc/usage/README.md`](doc/usage/README.md);
- install with `pip install spiceunion` or build from source (below).

**I use the Python Spectre execution component** (for example, from `yield_opt`):

- see [`spectre_cl/README.md`](spectre_cl/README.md) for its installation steps,
  entry points, dependencies, and downstream contract; it is not part of the
  current `spiceunion` wheel/sdist.
- [Python Xyce batches](spectre_cl/src/spectre_interactive/README.md#xyce-单批次执行) keep full output by default and can discard intermediate files after validation.
- [Grouped Python batches](spectre_cl/src/spectre_interactive/README.md#批量请求与资源) share a worker limit across designs and support explicit sample selection for reruns.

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

The independent `spiceunion-spectre` package exposes `read_circuit_definition` and
`open_circuit` from `spectre_interactive`. A reusable session accepts
complete physical states and returns named metrics and optional derivatives.
Circuit recipes own measurement rules. Callers own specifications and optimization.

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
  settling-time helper. Generic AC margin extraction requires one downward
  0 dB crossing. The metric extractor recognizes Spectre `loopGain` in `.stb`
  files. For a raw derived view, pass `spectre_loop_gain=true` for that convention.

**Language bindings**

- C++17 public API under `include/su/`;
- optional pybind11 Python bindings (workflow + result helpers + result
  types), module name `spiceunion`;
- C ABI: draft / deferred.

**Python Spectre component**

- `spectre_cl/src/spectre_interactive/` owns physical evaluation, process limits,
  persistent Spectre sessions, PSF readers and sensitivity calculations.
- The optional private `external/` submodule provides circuit recipes and metrics.
- Use `open_circuit` for published circuits and `InteractiveSession` for standalone deck experiments.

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
spectre_cl/      maintained Python Spectre execution component (spiceunion-spectre)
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
simulator and locally supplied PDK files. Shared netlists, profiles, reproducible
experiments, tests, and documentation are independently versioned in the private `external/` submodule;
the public repository records only its URL and pinned commit. PDK stays local.
The whole `external/` tree remains excluded from current release packages.

Shared netlists live under `external/netlists/<pdk>/<circuit>/`.
A circuit can provide standalone inputs before publishing an evaluation plan in `external/evaluators/<circuit>/plans/`.
Public builds and CI work without the private submodule. Authorized maintainers can
follow the [private-materials guide](doc/usage/private_materials.md) (Simplified Chinese)
to initialize it on demand.

Install the standalone Python Spectre package with `python -m pip install ./spectre_cl`. Downstream clients such as `yield_opt` use its physical evaluation
service. The separate pybind11 distribution excludes this component.
See the [component guide](spectre_cl/README.md) (Simplified Chinese).

`SPICEUNION_SPECTRE_MATERIALS_DIR` defaults to the SPICEUnion root, not
`external/` itself. For another layout, point it to the parent containing
`external/`. Update existing CMake caches explicitly after relocating materials:

```bash
cmake --preset external -DSPICEUNION_SPECTRE_MATERIALS_DIR="$PWD"
```

Installed-package Spectre smoke tests use the same environment variable.
The self-hosted CI `SPECTRE_MATERIALS_DIR` secret must point to materials
accessible to that runner. Real-material jobs are disabled in the public
repository; see the private-materials guide for the CI boundary.

After initializing the private materials, run profile tests from the SPICEUnion root:

```bash
python -m pip install -e "./spectre_cl[binary]" -e "./external[experiments]"
python -m unittest discover -s external/tests
python -m external.simulation_experiments.gpdk045.bgr_amp_design_sweep.sweep_design --help
```

These entries require the Python analysis dependencies; the local development
environment is named `design_automation`. Sweep outputs go to
`SPICEUnion/local/runtime/`. The public Python component tests run without
private materials:

```bash
python -m pip install ./spectre_cl
python -m unittest discover -s spectre_cl/test
```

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
- the Python Spectre service has its own physical-state API and failure
  semantics. It builds its own wheel from `spectre_cl/`. MATLAB bindings and a formal
  C ABI are not implemented.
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
