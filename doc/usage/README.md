# SPICEUnion 使用指引

本文面向**想直接使用 SPICEUnion 的人**（Python 或 C++ 嵌入用户），不是内部开发
文档。开发/贡献指引见根 `CONTRIBUTING.md` 与 `doc/develop_doc/`。

本文介绍 C++ 核心及 `spiceunion` Python binding 的用户路径。项目还维护独立实现的
[Python Spectre 组件](../../spectre_cl/README.md)，供 `yield_opt` 等下游通过独立包 `spiceunion-spectre` 接入。
从根目录运行 `python -m pip install ./spectre_cl`。该包与本文的绑定各自维护 API 和失败语义。
具体电路配方来自可选私有材料子模块，权限、初始化及双仓提交见
[私有材料接入](private_materials.md)；公开安装包不携带这些材料。

## 0. 一句话

SPICEUnion 帮你把“参数化仿真 + 读结果 + 通用指标提取”写成几行代码：批量提交参数 →
调用真实仿真器（Spectre / Ngspice）→ 读取信号或指标。库本身不安装仿真器，只探测
机器上已有的仿真器并调用。

## 1. 安装

```bash
pip install spiceunion
```

安装后先体检本机有没有可用的仿真器：

```bash
spiceunion doctor
```

只读已有结果可以跳过仿真器检查。需要真实仿真的话，请自行安装 ngspice（例如
conda-forge 的 `ngspice`）或 Cadence Spectre；`doctor` 会提示缺失项。

## 2. 三种典型用法

### 2.1 读取已有仿真结果（不需要仿真器）

传入产物 `.raw` 目录，读取信号：

```python
import spiceunion as su

result = su.read_dc_value("sim_out.raw", "vout")        # 取 dcOp 标量
sweep  = su.read_dc_sweep("sim_out.raw", "vin_dc", "out")  # DC sweep
ac     = su.read_ac_response("sim_out.raw", "out")         # AC 频响
tran   = su.read_tran_waveform("sim_out.raw", "out", "tran.tran.tran")
```

结果对象统一用 `ok()` / `status_text()` / `message` 表达成败：

```python
if result.ok():
    print(result.value)
else:
    print(result.status_text(), result.message)
```

完整可跑示例见
[`bindings/python/examples/read_fixture_results.py`](../../bindings/python/examples/read_fixture_results.py)。

### 2.2 发起一批仿真（需要真实仿真器）

```python
import spiceunion as su

with su.Simulation(
    netlist_path="input.scs",
    simulator="spectre",     # 或 "ngspice"
    workers=4,
) as simulation:
    simulation.add_parameter("wp", default_value=14e-6)
    simulation.add_parameter("wn", default_value=10e-6)

    results = simulation.run([{"wp": 14e-6, "wn": 10e-6},
                              {"wp": 16e-6, "wn": 11e-6}])

    for r in results:
        if r.ok():
            ac = r.read_ac("out")      # read_dc / read_dc_sweep / read_tran
        else:
            print(r.status_text(), r.message)
```

Ngspice 还内置 RC AC / RC TRAN / 电阻分压 DC 任务，适合不想准备网表的快速体验，
详见 workflow 相关示例与代码。

### 2.3 只取指标（metrics 主路径）

如果关心指标值，用 `metrics=` 声明；库会在 worker 归还池子前完成提取。产物仍保
留在 job 目录中，`read_*` 继续可用（本方案只改变提取时机，不改变保留策略）：

```python
import spiceunion as su

with su.Simulation(
    netlist_path="ngspice_builtin.cir", simulator="ngspice",
    ngspice_task="rc_tran", result_format="nspice_wrdata", workers=2,
    metrics=[{"kind": "tran", "signal": "v(out)", "derived": ["settling_time"]}],
) as simulation:
    simulation.add_parameter("capacitance_f")
    results = simulation.run([{"capacitance_f": 1e-12}, {"capacitance_f": 2e-12}])

for r in results:
    print(r.metrics_ok(), r.metrics())     # {"settling_time_s": 4.6e-9}
    print(r.metric("settling_time_s"))
    print(r.read_tran("v(out)").status_text())   # ok：产物仍保留
```

可用的指标声明：

| kind | 说明 | 常用 derived |
|---|---|---|
| `dc` | DC 标量（如 `vout`） | — |
| `dc_sweep` | DC 扫描（需 `sweep_signal`） | 输出 `<signal>_first/_last/_points` |
| `ac` | AC 频响 | `ugbw`、`phase_margin` |
| `tran` | TRAN 波形 | `settling_time` |

失败语义：`r.ok()` 表示仿真成功，`r.metrics_ok()` 表示指标提取成功；两者独立。
提取失败不影响产物保留，可用 `read_*` 排查。示例见
`bindings/python/examples/metrics_only.py`。

想验证“已安装的发布包”是否可用，可运行 `scripts/pypi_smoke.sh [版本]`
（安装包模式：不设 PYTHONPATH；`--with-external` 追加真实仿真使用路径）。

### 2.4 C++ 嵌入

公开 API 在 `include/su/` 下，最小示例见根 `README.md`；各头文件职责见
[`include/su/README.md`](../../include/su/README.md)。

## 3. 探测与环境变量

- `spiceunion.doctor()` / `spiceunion doctor`：报告 Spectre / Ngspice 探测结果；
- `SPICEUNION_SPECTRE` / `SPICEUNION_NGSPICE`：显式指定仿真器可执行文件；
- 未设置时按 `PATH` 查找（ngspice 也认 `ngspice_con`）。

## 4. 失败语义与边界

- 读取失败不抛异常，返回结果对象并给出 `status_text()`；
- BINPSF 读取需要带 libpsf 的构建（默认 PyPI wheel 不含）：当前返回
  `unsupported_format`；
- Spectre PSFXL transient 当前明确返回 `unsupported_format`；
- 单任务失败/超时/崩溃不会污染同一批其他结果；
- SPICEUnion **不安装/管理真实仿真器**：它只探测与调用。

## 5. 更深入

- Python API 全量契约：`bindings/python/tests/`
- 能力与边界总账（事实）：`doc/develop_doc/00_项目总览/01_当前事实状态.md`
- 想参与开发：根 `CONTRIBUTING.md`
