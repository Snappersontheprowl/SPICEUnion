# External Infrastructure Contract

## 定位

`spectre_cl` 是 SPICEUnion 维护的 Spectre Python 在线执行与通用结果读取组件，
不是独立仓库。本次 Git 归属合并不改变本文的 API 与职责契约。

它的基础作用很简单：接收一批参数化仿真任务，稳定地把任务送进 Spectre，并把每个
worker 的结果工作目录交还给上层。

SPICEUnion 根目录另外保留一层私有 `external/`，用于沉淀多个外部算法项目可共享的网表、PDK 入口和
电路级 profile。

## 适用场景

适合这类上游项目直接接入：

- 优化器
- 参数搜索器
- 设计空间探索工具
- 自动 sizing / 调参流程
- 任何需要批量调用 Spectre 的 Python 项目

当前典型下游：

- `/home/eda/my_lab/projects/yield_opt/src/interface`

## 核心能力

当前主线能力集中在：

- `src/spectre_interactive/generic_evaluator.py`
- `src/spectre_interactive/daemon_pool.py`
- `src/spectre_interactive/spectre_daemon.py`
- `src/spectre_interactive/psf_ascii_reader.py`
- `src/spectre_interactive/libpsf_reader.py`
- `src/spectre_interactive/metric_primitives.py`
- `src/spectre_interactive/task_library.py`

它实际提供的能力包括：

- Spectre daemon 生命周期管理
- 并发 worker 池调度
- 工作目录初始化与隔离
- 参数写入与仿真触发
- 批量任务执行
- 仿真完成后的结果目录交付
- 低层结果读取原语
- 仓库内共享 profile 的加载入口

## 上层接入模型

推荐把整体链路理解成四层：

1. 通用层：`src/spectre_interactive/`，执行 Spectre，读取原始结果，提供通用数学原语。
2. 共享用户层：`external/`，维护共享 netlist、PDK 入口和电路级 profile。
3. 算法适配层：外部项目把自身数据结构转成 `states`，选择 netlist/profile。
4. 决策层：优化、筛选、实验编排。

其中 `src/spectre_interactive/` 不承载具体电路指标语义；这类语义如果要在本仓复用，
放入 `external/profiles/`。

## 直接可依赖的接口

当前推荐把下面两项视为稳定接入面：

- `GenericEvaluator`
- worker 工作目录约定
- 通用 PSFASCII/libpsf 读取与通用指标原语
- `external/profiles/` 中明确登记的共享 profile

推荐入口：

```python
from src.spectre_interactive.generic_evaluator import GenericEvaluator
```

## 契约分层

为避免执行基础设施与上层业务重新耦合，建议把当前对外暴露内容分成三层理解：

### 主契约

主契约是上游项目可以直接依赖、并默认应保持稳定的接入面：

- `GenericEvaluator`
- `results = evaluator.run(states, parse_func)` 这一调用形式
- `parse_func(work_dir) -> Any` 这一回调签名
- worker `work_dir` 结果目录交付约定
- `src/spectre_interactive/profile_runner.py` 对共享 profile 的加载方式

如果上游项目只依赖这几项，就可以把 `spectre_cl` 当成批量 Spectre 执行黑盒。

### 辅助契约

辅助契约是“推荐复用，但不应被理解为最核心稳定面”的接口：

- `psf_ascii_reader.py`、`libpsf_reader.py`、`metric_primitives.py` 中的低层结果读取与通用计算原语
- `task_library.py` 中组合上述原语的 legacy/convenience helper
- 典型包括：
  - `get_result_dir`
  - `fetch_dc_value`
  - `fetch_ac_curves`
  - `fetch_tran_settling`
  - `parse_sens_legacy_format`
  - `calc_ugbw_and_pm`
  - `read_scalar_values`
  - `read_vector_values`
  - `read_complex_sweep`
  - `read_selected_scalar_values`
  - `read_sweep_signal`
  - `read_all_signals`
  - `unity_gain_frequency`
  - `final_value_settling_time`
  - `slew_rate_10_90`

这些函数适合被上游 parser 直接 import 并复用，用来减少重复的 PSF 基础读取工作。

但它们的定位是 helper / building blocks，而不是执行主入口。上游不应把业务语义
反向固化到这里，也不应要求这里直接返回项目级指标、目标函数或评分结果。

### 非契约

下面这些内容属于执行层内部实现细节，不应被上游业务直接依赖：

- `SpectreDaemon` 的子进程启动细节
- `+interactive` / SKILL 握手细节
- stdout 完成标志解析规则
- worker 抢占调度与线程池实现
- daemon 失败重启、transport error 恢复逻辑
- 仓库内历史目录与过渡实现

如果上游代码开始直接依赖这些细节，通常意味着边界已经泄漏，需要重新收敛到主契约。

## `GenericEvaluator` 契约

初始化时常用参数：

- `netlist_path`
- `num_workers`
- `work_dir_base`
- 可选 `workspace_namespace`
- 可选 `keep_workspace=False`：默认清理本次临时目录，调试时显式保留

运行时的核心调用形式：

```python
results = evaluator.run(states, parse_func)
```

其中：

- `states` 是一批参数状态，类型为 `List[Dict[str, float]]`
- `parse_func` 的签名为 `parse_func(work_dir) -> Any`
- `work_dir` 是单个 worker 的工作目录
- `results` 与输入 `states` 一一对应

调用方用 `try/finally` 执行 `evaluator.cleanup()`。cleanup 停止并等待全部进程后，
默认移除本次独占创建的 workspace；解析结果应已读取到内存或写入调用方实验目录。
临时文件路径不保证在后续仿真或 cleanup 后有效。已有 namespace 拒绝接管，
`keep_workspace=True` 保留的历史目录也不被新 evaluator 自动覆盖。
异常启动执行相同回收策略；进程停止或目录回收失败显式报错。
旧目录、强制终止残留及归档由调用方另行核实处理，底层不扫描共享根目录。

## 结果读取原语

`psf_ascii_reader.py`、`libpsf_reader.py` 与 `metric_primitives.py` 提供的是低层读取与
通用计算原语；`task_library.py` 是兼容旧调用习惯的 convenience facade。它们适合被
上游项目复用：

- `get_result_dir`
- `fetch_dc_value`
- `fetch_ac_curves`
- `fetch_tran_settling`
- `parse_sens_legacy_format`
- `calc_ugbw_and_pm`
- `read_scalar_values`
- `read_vector_values`
- `read_complex_sweep`
- `read_selected_scalar_values`
- `read_sweep_signal`
- `read_all_signals`
- `unity_gain_frequency`
- `final_value_settling_time`
- `slew_rate_10_90`

这些函数适合作为“从 Spectre 结果文件里取原始数据”的公共底座。

## 共享用户层 profile

如果多个外部算法项目会复用同一套网表和同一种指标提取逻辑，优先把这类解析放入：

- `external/profiles/<profile_id>/`

profile 可以依赖 `src/spectre_interactive/` 的通用原语，但它自己负责保存：

- 电路专属节点名和支路名
- 指标字段名
- 单位换算
- 历史截图、论文公式或工程约定的对应关系

当前示例：

- `external/profiles/amp_all/`

## 推荐接入步骤

### 1. 准备 netlist

先确认 netlist 在当前机器上可以独立跑通：

- include 路径正确
- PDK 可访问
- 目标参数名可定位

### 2. 在上游项目里写 adapter

adapter 负责把上游结构转成：

- `states`
- `parse_func`

典型形式：

```python
states: list[dict[str, float]]

def parse_func(work_dir: str):
    ...
```

### 3. 初始化执行器

```python
from src.spectre_interactive.generic_evaluator import GenericEvaluator

evaluator = GenericEvaluator(
    netlist_path="path/to/input.scs",
    num_workers=4,
    workspace_namespace="demo_run",
)
```

### 4. 批量执行

```python
results = evaluator.run(states, parse_func)
```

执行过程中，`spectre_cl` 会完成：

- worker 分配
- 参数写入
- 仿真触发
- 完成等待
- 结果目录交付

## 当前数据流

```text
algorithm project
  -> adapter
  -> GenericEvaluator
  -> DaemonPool
  -> SpectreDaemon workers
  -> Spectre
  -> worker output directory
  -> parse_func
  -> metrics / specs
  -> algorithm project
```

## 仓库内建议关注点

### `spectre_cl`

- `src/spectre_interactive/`
  - 主实现
- `test/`
  - 主线测试

### 外部算法项目

- `src/interface/`
  - adapter / parser 绑定
- `src/objective/` 或等价位置
  - 指标聚合和目标函数
- `experiments/` 或等价位置
  - 实验编排与记录

## 一句话接入原则

把 `spectre_cl` 当成一个批量 Spectre 执行黑盒来接：

- 你提供 `states`
- 你提供 `parse_func`
- 它返回对应的结果列表
