# spectre_interactive

`src/spectre_interactive/` 是 `spectre_cl` 当前唯一持续维护的 canonical Python package。

本组件现在由 SPICEUnion 统一维护，不再有独立 Git 仓库。本说明中 `src/`、`test/`
相对组件目录 `spectre_cl/`，而 `external/` 均指 SPICEUnion 根目录的私有共享材料。
下方单模块测试命令在 `spectre_cl/` 下执行；根目录完整回归方式见组件 README。

这个包的职责很聚焦：管理 Spectre 常驻进程、并发分发参数化仿真任务、隔离 worker
工作目录，把每个任务对应的结果目录交回给上层解析逻辑，并提供通用结果读取原语。

如果把整个自动化链路拆开看：

1. `spectre_interactive` 属于通用执行与结果读取层
2. `external/netlist`、`external/pdk`、`external/profiles` 属于共享用户材料层
3. 上游项目自己的 adapter 属于算法适配层
4. 优化、筛选、实验编排属于决策层

本目录不维护项目级业务 parser 语义。若某个电路的解析逻辑需要被多个算法项目复用，
应放入 `external/profiles/`。

## 当前状态

- 状态：`canonical_only`
- 当前主实现位置：`src/spectre_interactive/`
- 当前主模块保持 flat package，不移动文件；逻辑上分为三组：

Runtime / execution：

- `generic_evaluator.py`
- `daemon_pool.py`
- `spectre_daemon.py`

Result readers / primitives：

- `psf_ascii_reader.py`
- `libpsf_reader.py`
- `metric_primitives.py`
- `task_library.py`

Profile loading：

- `profile_runner.py`

后续新的 Python 实现应优先进入本目录，不再向历史目录或参考目录扩散。

## 设计目标

这个包当前追求的是下面几件事：

- 提供稳定的批量 Spectre 执行入口
- 隔离不同 evaluator 实例之间的工作目录
- 让上游项目只关心 `states` 和 `parse_func`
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

当前仍采用 flat package 布局，避免打断既有 import 路径；下面按逻辑边界说明模块。

### Runtime / execution

这一组负责“如何执行 Spectre 与调度任务”。它不解释结果文件，也不承载具体电路指标语义。

### `generic_evaluator.py`

对外推荐入口。

`GenericEvaluator` 负责：

- 初始化并预热一个 `DaemonPool`
- 接收一批参数状态 `states`
- 把结果目录交给上游传入的 `parse_func(work_dir)`
- 返回与输入顺序一一对应的结果列表

这是当前最稳定的接入面。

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

## 允许依赖方向

当前目录暂不做物理拆分，但依赖方向应按下面的逻辑边界保持单向：

```text
generic_evaluator.py
  -> daemon_pool.py
  -> spectre_daemon.py

task_library.py
  -> psf_ascii_reader.py
  -> libpsf_reader.py
  -> metric_primitives.py

profile_runner.py
  -> external.profiles.<profile_id>.extract_metrics

external.profiles.*
  -> psf_ascii_reader.py / libpsf_reader.py / metric_primitives.py / task_library.py
```

推荐保持：

- runtime / execution 层不 import `external.profiles.*`
- result readers / primitives 层不 import `external.profiles.*`
- result readers / primitives 层不 import `daemon_pool.py` 或 `spectre_daemon.py`
- `metric_primitives.py` 不 import 任何 Spectre 文件格式 reader
- `external/profiles/` 不直接 `import libpsf`，需要 binary/native PSF 时复用 `libpsf_reader.py`
- `task_library.py` 保持 legacy/convenience facade，不继续叠加项目级指标语义

## 推荐调用模型

推荐把整体调用链理解成下面这样：

```text
states
  -> GenericEvaluator
  -> DaemonPool
  -> SpectreDaemon workers
  -> Spectre
  -> worker work_dir
  -> parse_func(work_dir)
  -> results
```

对上游项目来说，最重要的是两件事：

- 传入一批参数状态 `states`
- 提供自己的 `parse_func(work_dir)`

## 稳定接入面

当前推荐把下面两项视为稳定契约：

- `GenericEvaluator`
- worker 工作目录约定

推荐导入方式：

```python
from src.spectre_interactive.generic_evaluator import GenericEvaluator
```

## 契约分层

为了把执行层和上层业务层边界保持清楚，建议把当前接口分成三层理解。

### 主契约

主契约是上游项目应优先依赖、并默认视为稳定的接口：

- `GenericEvaluator`
- `results = evaluator.run(states, parse_func)`
- `parse_func(work_dir) -> Any`
- worker `work_dir` 结果目录交付约定

如果上游只依赖这一层，那么它看到的 `spectre_interactive` 就是一个批量 Spectre
执行黑盒。

### 辅助契约

辅助契约是推荐复用的 helper 接口，但不应被理解成这个包最核心的稳定面：

- `psf_ascii_reader.py` 中的 PSFASCII 读取原语
- `libpsf_reader.py` 中的 libpsf-backed 读取原语
- `metric_primitives.py` 中的通用数学指标原语
- `task_library.py` 中的 legacy/convenience helper，例如：
  - `get_result_dir`
  - `fetch_dc_value`
  - `fetch_ac_curves`
  - `fetch_tran_settling`
  - `parse_sens_legacy_format`
  - `calc_ugbw_and_pm`

这些函数适合被上游 parser 直接复用，用来减少重复的结果文件读取代码。

但它们的职责仍然只是：

- 定位结果目录
- 读取原始数据
- 做通用数学处理

它们不负责：

- 项目级指标定义
- 目标函数计算
- 评分逻辑
- 业务决策语义

### 非契约

下面这些属于当前执行层内部实现细节，不建议上游直接依赖：

- `SpectreDaemon` 的子进程管理方式
- SKILL 握手与命令拼接细节
- stdout 完成标志判断逻辑
- worker 抢占调度实现
- transport failure / broken pipe 的恢复细节

如果上游业务开始直接依赖这些内容，通常就说明边界已经从“执行层接口”泄漏到了
“执行层内部实现”。

## `GenericEvaluator` 接口契约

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
    netlist_path="external/netlist/AMP/sens/input.scs",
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

`cleanup()` 会等待当前批次及解析完成，停止并回收所有 worker 进程，然后按
`keep_workspace` 策略处理本次 workspace。它可以重复调用；清理后提交非空任务会
报错，需先 `reload_workers()`。初始化失败也会等待所有启动线程、停止进程并执行
同一目录保留策略。停止或目录清理失败明确报错，不把失败当作成功。

需要保留完整原始文件时，在构造中使用 `keep_workspace=True`；需要长期保存的文件
应在清理前复制到实验目录。默认清理仅回收本次新建的临时 workspace，不扫描历史。
`SIGKILL`、掉电、调用方遗漏 `finally` 的情况不保证回收，问题说明见
[workspace issue](../../doc/issues.md)。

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

这带来两个直接效果：

- 同一个 evaluator 内部的 worker 目录彼此隔离
- 不同 evaluator 并发运行时默认也会隔离

上游 `parse_func` 接收到的就是某个具体 worker 的 `work_dir`。

`workspace_namespace` 必须是单个目录名，不允许绝对路径、`.`、`..` 或嵌套路径。
已有 namespace（包括保留的历史结果和符号链接）不会被接管或覆盖，构造直接报错；
默认自动生成新的 namespace，显式命名时应确保该名字尚未使用。
同一个 evaluator 的正常 `reload_workers()` 可以重新使用自己保留的 namespace。

`work_dir` 属于临时空间，后续仿真可以重写结果，默认 `cleanup()` 会移除整个 namespace。
parser 应返回已读取的指标或数组；若返回文件路径，需要调用方自行复制和持久化。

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
- 单个 state 失败时，对应结果位置通常为 `None`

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

一句话接入原则：

- 你提供 `states`
- 你提供 `parse_func`
- `spectre_interactive` 负责执行并返回结果列表
