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
固定网表、指标公式和求导配方由可选私有 `external/evaluators/` 管理。

## 无仿真电路定义

`service.read_circuit_definition(configuration, expected_definition_id=None)`读取发布的不可变
`CircuitDefinition`，不创建评估所有者、运行目录或Spectre进程。配方负责实现无副作用的
`read_definition(path)`；未发布只读能力的配方明确报错，不临时打开会话或解析旧下游profile兜底。
材料/模型缺失或来源校验失败向上传播；核对来源可能读取文件内容计算hash，不等于启动模型解析/编译。

```python
from src.spectre_interactive.service import read_circuit_definition, open_circuit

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
`GenericEvaluator`、`PhysicalEvaluator` 与 daemon 池用于另行维护的回调任务。

## 常驻会话

`InteractiveSession(netlist, output, timeout=90)` 是可选低层入口：使用上下文管理器启动一次，
`run(parameters, attributes=..., analyses=None)` 更新参数并执行已有分析，
`set_parameters(...)` 仅恢复输入。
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

从 `src.spectre_interactive.circuit_evaluator` 导入 `CircuitEvaluator`、`CircuitDefinition`、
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
  每次调用不再传步长；`h=max(absolute_step, abs(x)*relative_step)`，不自动缩步或裁剪。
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

这是通用入口首版，不提供电路配方自动发现、通用PDK装配或并发会话池。
私有实验可注入提供方验收，公开模块不导入实验。正式下游已使用service装配入口；
PhysicalEvaluator仍为独立底层构件，不再充当下游传入解析回调的边界。

Result readers / primitives：

- `psf_ascii_reader.py`
- `libpsf_reader.py`
- `operating_point.py`
- `metric_primitives.py`
- `task_library.py`

Profile loading：

- `profile_runner.py`

Sensitivity calculations：

- `sensitivity/finite_difference.py`
- `sensitivity/native_chain.py`
- `sensitivity/metric_derivatives.py`

差商、原生链和指标导数的字段及缺失语义见[灵敏度计算说明](sensitivity/README.md)。
它们不直接启动仿真，也不等同于完整的性能/Jacobian 评估入口。

后续新的 Python 实现应优先进入本目录，不再向历史目录或参考目录扩散。

## 设计目标

这个包当前追求的是下面几件事：

- 提供稳定的批量 Spectre 执行入口
- 隔离不同 evaluator 实例之间的工作目录
- 让上游只关心物理参数状态、指标及显式求导需求
- 把 Spectre 进程生命周期与结果解析解耦
- 提供可复用的低层 PSF 读取原语
- 提供通用数学指标原语
- 提供仓库内 profile 的轻量加载入口

它不负责：

- 业务指标定义
- 项目级 parser 语义
- 优化器策略
- PDK 内容管理
- 特定实验流程编排

## 模块概览

既有模块不因新增求导计算而迁移或更名；下面按逻辑边界说明模块。

### Runtime / execution

这一组负责“如何执行 Spectre 与调度任务”。它不解释结果文件，也不承载具体电路指标语义。

### `generic_evaluator.py`

接收任意解析回调的底层执行入口；结构化物理评估使用 `PhysicalEvaluator`。

`GenericEvaluator` 负责：

- 初始化并预热一个 `DaemonPool`
- 接收一批参数状态 `states`
- 把结果目录交给上游传入的 `parse_func(work_dir)`
- 返回与输入顺序一一对应的结果列表

其任意回调结果和 `None` 失败语义保持独立，不等同于结构化物理结果。

### `daemon_pool.py`

并发 worker 调度层。

`DaemonPool` 负责：

- 创建多个 `SpectreDaemon`
- 用 `queue.Queue` 管理空闲 worker
- 避免静态轮询带来的队头阻塞
- 保持 `results[idx]` 与输入 `states[idx]` 顺序一致

每个 evaluator 会拥有自己的 `workspace_namespace`，因此不同 evaluator
并发运行时不会默认共用同一个 worker 目录。

### `spectre_daemon.py`

底层 Spectre 进程驱动层。

`SpectreDaemon` 负责：

- 初始化单个 worker 的工作目录
- 启动 `spectre +interactive`
- 完成 SKILL 模式握手
- 将参数写回 netlist 中的 parameter handle
- 触发 `(sclRun "all")`
- 监听 stdout，判断仿真成功、失败或超时
- 在传输异常时做有限次重启尝试

### Result readers / primitives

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

它只承担文件格式读取，不解释节点、支路或指标语义。用户层 profile 如果需要读取
binary/native PSF，应从这里复用通用读取函数，而不是在 `external/profiles/` 中直接
`import libpsf`。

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

### Profile loading

这一组负责把仓库内共享 profile 接入执行层。具体 profile 内容仍然属于
`external/profiles/`。

### `profile_runner.py`

仓库内共享 profile 的轻量加载入口。

它负责从 `external.profiles.<profile_id>.extract_metrics` 找到用户层解析逻辑，并把
worker/run 目录交给该 profile。具体指标仍由 `external/profiles/` 承担。

`extract_profile_metrics(profile_id, work_dir, **profile_options)` 会将额外关键字参数
直接传给该 profile 的 `extract_metrics_from_raw`，不在通用层解释或过滤选项。
例如 `bgr_amp_all` 支持 `metric_names=["PM_deg", "GM_dB"]`；可用选项由各 profile
声明，不支持的选项会报错。BGR 的指标依赖和单项结果用法见
[profile 说明](../../../external/profiles/bgr_amp_all/README.md)。

## 结构化物理评估

`physical_evaluator.py` 的 `PhysicalEvaluator` 复用 `GenericEvaluator`、现有 worker 池和
清理机制，不另建并行调度。物理参数状态必须为有限实数值字典，返回列表与输入等长同序，
不舍入、缓存或去重。解析回调返回字典，若含 `status`，成功值须为 `success`。

```python
from src.spectre_interactive.physical_evaluator import PhysicalEvaluator

evaluator = PhysicalEvaluator(netlist_path="path/to/input.scs", num_workers=1)
try:
    results = evaluator.run(
        states, parse_func, operating_point_devices=["I0.M0"]
    )
finally:
    evaluator.cleanup()
```

`states` 和 `parse_func` 由调用方提供，参数与器件名须对应实际网表。
每项 `PhysicalEvaluation` 包含：

| 字段 | 约定 |
| --- | --- |
| `execution_status` | `success` 表示底层调用了结果回调；`result_unavailable` 表示底层返回空结果，不能据此区分求解器、传输或收集故障 |
| `payload` / `parse_status` / `parse_error` | 原始解析字典与解析状态 `not_run/success/failed`；已返回的失败字典仍保留 |
| `operating_points` / `operating_point_status` / `operating_point_error` | 可选工作点及独立状态 `not_requested/success/missing`，性能解析失败仍尝试读取工作点 |
| `execution_error` | 执行结果缺失的诊断，不虚构底层没有提供的求解器错误 |

执行成功不是数值质量认证。可空辅助字段、signed 指标、曲线及证据字段原样保留；
必需指标、有限性、规格通过与否由调用方检查。解析异常不覆盖独立的工作点结果，反之亦然。
批次长度/类型违反契约时直接报错；构造、清理等生命周期异常仍抛出。

`operating_point.py` 读取 `dcOpInfo.info` 的 PSFASCII STRUCT，按显式器件名提取 MOS
工作点。要求完整 TYPE/VALUE/END、字段数匹配、必需 `region/vds/vdsat` 有限且区域码
为整数，拒绝重复 schema/字段/器件和缺失器件；可选非有限诊断字段省略。
它不规定允许的区域码，也不判断电路是否合格。

`get_stats_snapshot()` 的 `batch_calls/state_attempts` 记录非空批次和提交状态尝试数，
不是 Spectre 进程启动数、模型编译次数或内部 analysis 数。空批次不执行、不计数。
本入口尚不提供 Jacobian，也不装配实验性的 PDK 模型或隐式进行差分。

## `GenericEvaluator` API 与示例

### 初始化参数

常用参数如下：

- `netlist_path: str`
  - 需要执行的 Spectre netlist 路径
- `num_workers: int = 16`
  - 并发 worker 数
- `work_dir_base: str = "/dev/shm/rose_workers"`
  - worker 工作目录根路径
- `workspace_namespace: Optional[str] = None`
  - evaluator 级命名空间；为空时自动生成
- `keep_workspace: bool = False`
  - 默认在 `cleanup()` 后删除本次临时目录；需要调试原始文件时显式设为 `True`

### 运行接口

核心调用形式：

```python
results = evaluator.run(states, parse_func)
```

其中：

- `states` 类型为 `List[Dict[str, float]]`
- 每个 `state` 的 key 应与 netlist 中可被 `sclGetParameter` 定位的参数名对应
- `parse_func` 签名必须是 `parse_func(work_dir: str) -> Any`
- 返回值 `results` 与输入 `states` 顺序严格对应

如果某个 worker 的仿真失败，当前实现会在对应位置返回 `None`。

### 生命周期

典型用法如下：

```python
from src.spectre_interactive.generic_evaluator import GenericEvaluator
from src.spectre_interactive.task_library import get_result_dir, fetch_dc_value


def parse_func(work_dir: str) -> dict[str, float]:
    result_dir = get_result_dir(work_dir)
    return {
        "vout": fetch_dc_value(result_dir, "vout"),
    }


evaluator = GenericEvaluator(
    netlist_path="path/to/input.scs",
    num_workers=4,
    workspace_namespace="demo_run",
)

try:
    states = [
        {"wp1": 1.0e-6, "wn1": 2.0e-6},
        {"wp1": 1.2e-6, "wn1": 2.1e-6},
    ]
    results = evaluator.run(states, parse_func)
finally:
    evaluator.cleanup()
```

示例中的网表、参数和节点名需要替换为实际输入；parser 返回前应读取所需数据。
`cleanup()` 默认回收本次 workspace，调试保留使用 `keep_workspace=True`。
所有权、并发解析、重载与失败重试的完整约束统一见
[生命周期契约](../../../doc/develop_doc/20_专题记录/08_PythonSpectre组件与下游契约.md#4-执行与工作空间生命周期)。

如果是长时间运行流程，也可以在合适的时候调用：

- `cleanup()`
- `reload_workers()`

## 工作目录约定

每个 `GenericEvaluator` 会先确定自己的 `workspace_namespace`，随后在：

```text
<work_dir_base>/<workspace_namespace>/
```

下创建各个 worker 目录：

```text
worker_0/
worker_1/
worker_2/
...
```

`parse_func` 接收到单个 worker 的 `work_dir`；该目录是可复用的临时空间。
namespace 所有权与路径有效期统一见上面的生命周期契约，不在本说明重复维护。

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

这是纯数学计算函数，不直接依赖 Spectre 进程。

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

## 使用前提

在真正调用前，建议先单独确认：

- netlist 可以在当前机器独立跑通
- include 路径正确
- PDK 可访问
- Spectre 可执行
- netlist 中目标参数名与 `states` 中的 key 一致

如果要做真实仿真，项目当前也建议先确认外部依赖存在，例如：

- `/home/eda/my_lab/projects/SPICEUnion/external/pdk/tsmcN65/toplevel.scs`

## 失败语义与当前限制

当前实现的失败处理策略比较保守：

- worker 启动失败时，初始化阶段会直接抛异常
- 单次任务超时会返回失败
- 仿真输出明确的 `ERROR`/`FATAL` 或 `Error found by spectre` 时立即结束该 worker
  并返回失败，避免继续等待成功标志或解析上一次的结果；下一任务重新启动 worker
- 传输异常时会尝试重启 daemon
- 底层 `GenericEvaluator` 单个 state 失败时，对应结果位置通常为 `None`；
  `PhysicalEvaluator` 将其报告为原因未知的 `result_unavailable`，不伪装成已定位的求解器错误

当前仍需持续关注的问题包括：

- 真实 Spectre 环境中的 `broken pipe`
- 子进程稳定性
- 长时间运行后的 daemon 健康度

这些属于当前主线仍在跟踪的稳定性议题。

## 开发约定

在本仓库内，这个目录的维护原则是：

- 新的 Python 主线逻辑优先放在 `src/spectre_interactive/`
- 保持这里作为唯一 canonical 实现
- 不把项目级 parser 语义重新塞回本包
- 如果改了行为、入口或测试方式，同步更新相关 README 与文档

## 测试

当前主线测试位于仓库顶层 `test/`。

推荐 smoke test：

```bash
python -m unittest test.test_spectre_daemon
```

常用回归入口：

```bash
python -m unittest test.test_package_native
python -m unittest test.test_spectre_daemon
python -m unittest test.test_yield_opt_contract
```

## 适合谁直接依赖

这个包适合被下面这类上游项目直接接入：

- 优化器
- 参数搜索器
- 自动 sizing 流程
- 设计空间探索工具
- 任何需要批量调用 Spectre 的 Python 项目

`GenericEvaluator`低层接入原则（不是yield_opt正式边界）：

- 你提供 `states`
- 你提供 `parse_func`
- `spectre_interactive` 负责执行并返回结果列表
## 固定电路服务

`service.open_circuit(configuration, output, sensitivity=..., max_workers=..., method=...)` 是物理评估装配入口。
私有配方由 `external/evaluators/` 发布，不接受下游parser回调，不导入下游算法或试验脚本。
每次 `evaluate(state, sensitivity=..., metrics=..., parameters=...)` 显式区分性能与Jacobian。
状态是完整的网表参数字典，输出为命名值、导数、状态和来源/质量元信息。
资源硬上限为40个受管Spectre进程、单进程1线程，超过直接报错；常驻所有者需显式关闭。
配方发布与具体支持范围见材料目录说明；不承诺任意网表原生求导。
