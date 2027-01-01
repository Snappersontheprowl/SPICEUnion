# spectre_interactive

`src/spectre_interactive/` 是 `spectre_cl` 当前唯一持续维护的 canonical Python package。

本组件现在由 SPICEUnion 统一维护，不再有独立 Git 仓库。本说明中 `src/`、`test/`
相对组件目录 `spectre_cl/`，而 `external/` 均指 SPICEUnion 根目录的私有共享材料。
下方单模块测试命令在 `spectre_cl/` 下执行；根目录完整回归方式见组件 README。
职责与下游稳定接入面以主开发文档中的
[组件与下游契约](../../../doc/develop_doc/20_专题记录/08_PythonSpectre组件与下游契约.md)为准，
本说明展开模块 API 与使用示例。

本包负责固定电路性能/Jacobian请求、Spectre常驻进程和硬资源限制、工作目录隔离及通用读取原语。
正式下游通过 `service.open_circuit` 提交完整物理参数状态，不再传入解析回调；
私有材料中，`external/netlists/` 维护固定网表，`external/evaluators/` 维护指标公式和求导配方。

## Xyce 单批次执行

Python 可以独立运行 Xyce 网表。只提供命令行批处理和两种文本结果的读取。C++ 后端、Spectre 常驻会话和电路发布流程保持原状。

```python
from spectre_interactive.runtime.xyce import XyceBatch

solver = XyceBatch(timeout=120)
result = solver.run("examples/step.cir", "local/runtime/step", measurements=1, required=("HALF",))
print(result.measurements[0]["HALF"])
```

示例中的输入由调用方提供，需包含名为 `HALF` 的瞬态测量。可执行文件按显式路径、`SPICEUNION_XYCE`、PATH 的 `Xyce` 依次选择。每次使用全新输出目录，Xyce 直接读取原网表和相对引用。保留 `batch.json`、`xyce.log` 和以 `result` 命名的原始文件。每个求解进程采用单线程环境，超时终止该进程组。

`batch.json` 的 `solve_seconds` 包含启动、求解和日志检查，`read_seconds` 记录输出校验与原始结果读取。两项相加为 `elapsed_seconds`，电路网表生成和指标计算由调用方单独计时。

- `measurements=N` 要求连续的 `.mt0` 至 `.mt<N-1>`，每个文件是一组测量。必需字段缺失或失败时报错，其余显式 `FAILED` 保留为 `None`。
- `sweeps=N` 要求带 Index 的 `.prn` 恰好有 N 段。通过 `result.sweeps[i].columns`、`.rows` 获取列名和数据。点序中断、非有限值或文件截断时报错，具体扫描范围和工况由电路层校验。

完整自包含网表和异常测试见 [test_xyce_batch.py](../../test/test_xyce_batch.py)。

### 选择存档方式

默认完整保存。只需要标量和运行记录时，将求解、提取、校验与指标写出都放在同一个作用域内。

```python
from spectre_interactive.runtime.xyce import xyce_artifacts

with xyce_artifacts("compact"):
    run = solver.run("examples/step.cir", "local/runtime/short", measurements=1, required=("HALF",))
    if run.measurements[0]["HALF"] <= 0:
        raise ValueError("Expected a positive crossing time")
```

成功退出后，每次运行的 `batch.json` 增加原始标量 `raw_measurements`、模式 `retention` 和移除清单 `removed`。只清理本次生成的 `xyce.log`、已读的 `.mtN` 和已解析的 DC 扫描表 `.prn`。需要保留扫描曲线时选完整模式。瞬态波形由网表的 `.PRINT` 控制，显式输出的瞬态波形、输入网表和其他文件保留。

`run_shards` 将作用域传入每个工作线程。任一求解或解析失败、超时、取消，或作用域因校验异常退出时，保留整批现场。配方自己管理派生网表和工艺回显等专有文件。

### 批量请求与资源

`CircuitService.evaluate_many(states, sensitivity=False, sample_ids=ids)` 在启动求解前校验整批输入。可选的 ID 为整数或非空字符串，必须唯一且数量与状态一致。按输入顺序读取返回列表，`result.metadata["sample_id"]` 保留原 ID。相同物理状态可对应不同 ID。

指定 `only_ids=[...]` 时，先核对整批 ID，再按原顺序选出需要重算的状态。省略 `sample_ids` 时使用原输入的零起始下标。空列表不启动求解，重复或未知 ID 在调度前报错。复跑需再次提交原输入，求解失败后不会自动重试。

支持多设计点的配方通过[批量调度](runtime/batch.py)组合两步。先调用 `grouped_shards(keys, max_workers, max_rows=...)`，每行给一个可哈希的模板键，包含设计和影响网表的工况。等键行按原序组成表，分片的 `positions` 可以不连续。再用 `run_jobs(jobs, max_workers, solve, cancellation)` 让全部操作共用一组工作线程。分片数量可以超过线程数，结果按任务顺序收集，配方按原行号还原。支持哪些工况、如何复用模板由配方决定。

每个分片一次使用一个进程名额，编译和仿真串行。受管分片与常驻 Spectre 共用每用户 40 个名额，整批无法取得所需名额时立即抛出 `ResourceLimitError`。任一分片失败或调用中断时通知其余分片终止，回收进程组后释放名额。直接调用单个 `XyceBatch.run` 只负责一次执行，资源预留在批量调度层完成。

## 无仿真电路定义

`service.read_circuit_definition(configuration, expected_definition_id=None)`读取发布的不可变
`CircuitDefinition`，不创建评估所有者、运行目录或Spectre进程。配方负责实现无副作用的
`read_definition(path)`；未发布只读能力的配方明确报错，不临时打开会话或解析旧下游profile兜底。
材料/模型缺失或来源校验失败向上传播；核对来源可能读取文件内容计算hash，不等于启动模型解析/编译。

```python
from spectre_interactive import read_circuit_definition, open_circuit

definition = read_circuit_definition(config_path)
state = {p.name: p.default for p in definition.parameters}
with open_circuit(config_path, run_dir, sensitivity=False,
                  expected_definition_id=definition.fingerprint) as circuit:
    values = circuit.evaluate(state, sensitivity=False)
```

`parameters`包含物理默认值、单位、类型、合法域及差分策略；`metrics`包含单位和测量定义。
`derivative_capabilities`是不可变 `DerivativeCapability(method, parameters, metrics, quality)` 块，
每块声明一组“指标行×参数列”的候选求导范围与质量限制，同方法块不能重复覆盖同一项。
能力不代表数值准确性通过；质量告警不自动禁止候选数据请求。声明参与definition.fingerprint。
`definition.validate_request(metrics=None, parameters=(), method='native_chain')`在无会话状态下检查请求，
未知名称或未发布求导对明确拒绝；参数为空表示只检查性能项。不从差分步长反推原生能力。
没有发布能力块的旧配方不能通过此方法验证求导，但其既有底层求解入口并未因此自动迁移。

首次检查可不锁定身份；正式消费应保存期望fingerprint，再通过读取和open的
`expected_definition_id`参数核对。身份不符关闭尚未启动的所有者并报错，不自动刷新。
具体配方还需在懒启动时再次核对来源，避免读取定义后材料改变。
包根直接导出服务函数、`CircuitService`、`CircuitDefinition`、`JacobianResult` 和 `ResourceLimitError`。
`service.py` 实现公开调用，配方从 `circuit_evaluator` 取得构造类型。两侧使用同一份物理定义与结果类型。

## 实现分层

| 入口 | 内部实现 | 职责 |
| --- | --- | --- |
| `service.py` | `core/` | 读定义、打开服务、发布类型 |
| `circuit_evaluator.py` | `evaluation/` | 预检、管理配方生命周期、恢复输入和保存结果 |
| `session.py` | `runtime/commands.py`、`runtime/process.py` | 会话持有资源和锁，底层负责命令编排与进程通信 |
| `psf_ascii_reader.py`、`psf_structures.py`、`operating_point.py` | `results/` | 解码原始记录，入口负责数组、缓存及工作点字段校验 |
| `sensitivity/evaluator.py` | [sensitivity/](sensitivity/README.md) | 原生链式求导、显式差分及逐项来源 |

`resources.py` 约束本机同用户最多 40 个受管进程，每进程 1 个线程。

## 下游批量评估

`CircuitService.evaluate_many(states, sensitivity=False)` 与单点请求共用评估器的执行路径。
先校验公共选项和指标、参数列，再逐项保存完整物理状态并预检数值、边界和差分步长。
任一静态检查失败，全批零求解。空批次同样要求显式指定 sensitivity，检查选项后返回空列表。
输入迭代器会在求解前遍历完毕，大规模流式任务按有限批次提交。

执行时保留顺序和重复输入。配方依赖已初始化模型的动态校验仍在各点求解前进行。
运行异常中止后续项。评估器锁覆盖整个批次，包括每个状态的指标和工作点读取。
如需保留每个状态的原始文件，请逐次调用并在下一次请求前复制。

## 常驻会话

`InteractiveSession(netlist, output, timeout=90)` 是可选低层入口：使用上下文管理器启动一次，
`run(parameters, attributes=..., analyses=None)` 更新参数并执行已有分析，
`set_parameters(...)` 仅恢复输入。

会话在新的 `output` 目录中通过同名软链接加载网表，并将原网表目录加入 include 搜索路径。
`raw/`、日志和模型编译产物留在工作区。完整独立求解可以用 `run(state, clear_raw=True)`
在下发命令前清空本会话的 raw，分步分析默认保留前序结果。退出时回收进程和配额，保留目录。
若子进程意外退出，下一次请求会释放配额并报告退出。若等待退出失败，会话拒绝继续求解，
保留句柄和配额供 `close()` 重试。已有求解异常时，清理异常写入日志，原异常继续向上传播。

`attributes` 为 `(kind, path, parameter, value)` 序列，kind 为 `instance` 或 `model`。
`analyses=None` 执行全部分析；非空、无重复的名称序列按给定顺序只执行选定的分析/控制，
例如 `('supply', 'load', 'op', 'globals')`。所需 `alter`、DC及绑定报告均由配方显式列出，
不自动补依赖；空清单、非法名称、找不到分析或任何选中分析失败均拒收。
挂在所选DC上的 `sens` 仍会执行，不能用选择DC来关闭它；需要轻量路径时，
在会话初始化时预置未挂sens的分析，按需选择，不重写网表或在每次请求执行两套分析。
调用只传数值状态，不生成或重读网表；不负责模型有效域、指标、求导链或结果快照。
同一会话按序使用，外层配方负责把执行和结果收集作为一个不可交错的请求。

会话使用17位科学计数法传数值，避免 SKILL 整数字面量溢出；每条更新独立发送，
避免长命令超过交互输入缓冲区。完成标记识别连续交互提示符但不接受命令回显，
默认 `warning_policy="error"`，告警、失败、超时或进程退出均拒收，
执行失败关闭进程，不自动重启或把旧结果当成功；运行产物目录必须新建，退出上下文回收子进程。
显式候选数据配方可以设置 `warning_policy="record"`，WARNING记录到`session.warnings`
（含请求序号）后继续读取数据；ERROR/FATAL、协议错误、超时和退出仍失败。
该开关不表示数值准确性通过，也不替代配方对文件、状态和质量的标记，默认严格行为不变。
这里的 `run` 耗时不包含调用方解析、链式求导及落盘，不等同于完整评估耗时。

### 固定电路评估

从 `spectre_interactive.circuit_evaluator` 导入 `CircuitEvaluator`、`CircuitDefinition`、
`ParameterSpec`、`MetricSpec` 和 `DifferencePolicy`。电路接入方一次声明参数默认值、
单位/种类、边界、差分策略，指标公式/条件、来源SHA256、版本和有效域。
`CircuitDefinition`及内部条目不可变，`fingerprint`覆盖这些语义；不自动解析网表或发现PDK。

```python
with CircuitEvaluator(definition, provider_factory) as evaluator:
    values = evaluator.evaluate(state, metrics=["output_voltage"])
    combined = evaluator.evaluate(
        state, metrics=["output_voltage"], parameters=["pass_length", "local_process"],
        method="native_chain",
    )
    difference = evaluator.evaluate(state, parameters=["pass_length"], method="finite_difference")
    batch = evaluator.evaluate_many([state_a, state_b], metrics=["output_voltage"])
```

接口约定：

- 首次静态请求校验通过后懒启动提供方；需要准备信息的动态域校验在启动后、求解前进行。
  之后一直复用，`with`退出或显式`close()`关闭。首次调用的外部
  墙钟包含初始化；`metadata.seconds`为初始化后执行/恢复/结果收集，初始化另列，不隐藏冷启动。
- `parameters=()`默认只求性能，`metrics=None`默认取配置全部指标。求导返回物理坐标列，
  本层不解释自由变量、共享关系、概率或训练归一化。可用低层SensitivityEvaluator另做显式方向拉回。
- 请求省略的参数回配置默认值，不继承上一状态。未知名称、布尔/非有限数、非法边界和重复轴拒收。
  参数须有`difference`策略才能请求其导数；配置`fallback="finite_difference"`才启用原生缺项托底。
  各物理差分探针只存偏移后的坐标值，校验和求解时再组装完整状态。每次调用不再传步长；`h=max(absolute_step, abs(x)*relative_step)`，不自动缩步或裁剪。
- `scheme="auto"`按配置边界依次尝试中心、二阶前向、二阶后向；动态模型域由提供方检查，
  不从一次失败猜测另一个方向。启用差分/托底时，所有候选探针预检通过后才开始中心求解。
- 提供方工厂接收首次完整暴露状态，返回`CircuitProvider`协议对象：`validate_state`无副作用地检查
  准备域；`performance`返回命名指标（不可用为None，漏键为错误）；`native`返回JacobianResult；
  `restore`仅恢复输入、不重跑；`snapshot`给出身份/成本/raw状态；`close`回收资源。
  工厂抛异常前负责清理尚未移交的资源。提供方自行核验实际器件绑定，不以输入字典代替验证。
- 一个请求锁住中心、全部探针、读取和恢复；批次保序、复用同一提供方，不创建隐式进程池。
  批次静态请求先全部校验；运行中失败终止后续项，不隐式重试或返回成功占位。
  请求/域拒绝不修改健康会话输入；求解、解析、契约或恢复异常关闭提供方，不能继续复用失败实例。
- 结果为独立内存`JacobianResult`，`values/jacobian/status`保留命名轴；只求性能时导数行为空。
  `complete`要求所请求性能可用且导数全部完整，不代表科学准确性通过。缺项不填零。
  metadata含单位、指标定义、配置/状态身份、来源和托底原因、初始化及逐次成本、恢复/真实raw状态。
  `solver_groups`计本次性能/原生提供方调用组数，不冒充DC次数或Spectre进程数；分析事实由提供方报告。

## 结果读取与指标原语

这一组负责“如何读取 Spectre 产物”和“如何做通用数学计算”。它可以理解 PSF 文件结构、
analysis 结果文件名和通用曲线计算，但不解释具体电路指标语义。

### `task_library.py`

legacy/convenience facade。

它内部组合：

- `psf_ascii_reader.py`
- `libpsf_reader.py`
- `metric_primitives.py`

这个文件保留是为了兼容已有上游 parser 习惯使用的 helper 入口，例如直接调用
`fetch_dc_value()`、`fetch_ac_curves()`。新代码如果需要更清晰的文件格式边界，优先直接
使用下面两个 reader 与 `metric_primitives.py`。

当前提供的能力包括：

- `get_result_dir`
- `fetch_dc_value`
- `fetch_ac_curves`
- `calc_ugbw_and_pm`
- `fetch_tran_settling`
- `parse_sens_legacy_format`

这些函数适合被上游 parser 直接复用，但它们只做低层读取和通用数学处理，
不承载项目级业务语义。

### `psf_ascii_reader.py`

PSFASCII 文件读取原语集合，面向 Spectre `rawfmt=psfascii` 产生的文本结果。

当前提供：

- `read_scalar_values`
- `read_vector_values`
- `read_complex_sweep`
- `find_raw_dir`
- `require_numeric`

它只读取 Spectre 输出文件结构，不解释电路指标含义。

复数扫描中的 `nan` / `inf` 会原样保留为非有限数值，不跳过对应频率点；是否接受由 profile 的物理校验决定，不能通过丢弃无效点把不完整曲线变成有效数据。

### `libpsf_reader.py`

libpsf-backed 文件读取原语集合，面向 libpsf 能打开的 PSF 结果。

当前提供：

- `read_scalar_value`
- `read_selected_scalar_values`
- `read_sweep_signal`
- `read_signal`
- `read_all_signals`
- `read_signal_names`

它只承担文件格式读取，不解释节点、支路或指标语义。`external/evaluators/<电路>/metrics/` 中的解析器
读取 binary/native PSF 时复用这里的通用读取函数。

### `metric_primitives.py`

通用数值计算原语集合。

当前提供：

- `db20`
- `psrr_db_from_gain`
- `nearest_value`
- `linear_slope`
- `linear_tempco_ppm_per_unit`
- `box_tempco_ppm_per_unit`
- `unity_gain_frequency`
- `final_value_settling_time`
- `slew_rate_10_90`
- `window_stats`

它只处理通用数学问题，不绑定节点名、网表名或业务指标名。

## 指标配方加载

这一组负责把仓库内共享 profile 接入执行层。私有材料维护注册信息与电路实现。

### `profile_runner.py`

仓库内共享 profile 的轻量加载入口。

`load_profile(profile_id)` 在调用时加载私有材料的 `external.evaluators.registry`，
按注册 ID 返回解析模块。`extract_profile_metrics` 定位工作目录中的 raw 数据后调用该模块。

`extract_profile_metrics(profile_id, work_dir, **profile_options)` 会将额外关键字参数
直接传给该 profile 的 `extract_metrics_from_raw`，不在通用层解释或过滤选项。
例如 `bgr_amp_all` 支持 `metric_names=["PM_deg", "GM_dB"]`；可用选项由各 profile
声明，不支持的选项会报错。BGR 的指标依赖和单项结果用法见
[profile 说明](../../../external/evaluators/bgr_amp/metrics/all/README.md)。

## `task_library` 使用建议

`task_library.py` 更适合被当作兼容旧调用习惯的“结果读取积木”来使用。

它的定位不是新的文件格式抽象层；真正的格式边界分别在：

- `psf_ascii_reader.py`
- `libpsf_reader.py`

因此，新增 profile 若只需要读取原始文件，优先直接使用这两个 reader；若希望复用
已有 `fetch_*` 便捷函数，也可以继续使用 `task_library.py`。

### `get_result_dir(work_dir)`

用于定位 `.raw/` 结果目录；如果找不到 `.raw/` 目录，则回退到 `work_dir` 本身。

适合在 parser 开头调用一次。

### `fetch_dc_value(result_dir, signal_name)`

从 `dcOp.dc` 中提取单个工作点数值。

适合：

- 偏置点读取
- 节点电压读取
- 某个设备/支路的静态值读取

### `fetch_ac_curves(result_dir, signal_name, filename="ac.ac")`

返回：

- `freq`
- `mag_db`
- `phase_deg`

适合后续再接：

- 增益带宽计算
- 相位裕度计算
- 自定义频响指标

### `calc_ugbw_and_pm(ac_data)`

给定 AC 曲线的原始数据，计算：

- `ugbw`
- `pm`

要求频率为正且严格递增，幅值与相位有限。只有一次向下穿过 0 dB 时才返回结果。沿线性 Hz 轴插值并展开相位，普通 AC 按 180° 加相位计算 PM。若输入为含反馈负号的 Spectre STB `loopGain`，显式传入 `spectre_loop_gain=True`。保留负裕度。缺失、相切、平台或多交越抛出 `ValueError`。

`metric_primitives.at_frequency` 在实测范围内按线性 Hz 轴插值，单频只接受该频点。`validate_stb_crossing` 依据原生报告定位分支，在相邻样本上核实交越。诊断用 `unity_gain_frequency` 仍按对数频率取首个向下交越，缺失返回 NaN。

### `fetch_tran_settling(result_dir, signal_name, target_val, error_band=0.01)`

从瞬态结果中估算建立时间。

适合：

- step response 建立时间
- 输出进入误差带的时间估计

### `parse_sens_legacy_format(work_dir)`

用于读取 legacy sensitivity 结果，并整理成结构化字典。

返回数据的 key 形式为：

```text
<node>:<param>
```

value 结构形如：

```python
{
    "sens": ...,
    "value": ...,
    "node": ...,
    "param": ...,
}
```

这个函数适合保留为低层读取工具，不建议在这里继续叠加项目级后处理语义。
