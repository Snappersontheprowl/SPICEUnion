# Python Spectre 组件与下游契约

状态：`active`
最后验证：`2026-12-12`（结构化物理评估、下游适配回归与小规模真实 Spectre 联调）
适用范围：`spectre_cl/src/spectre_interactive/` 及其下游源码接入
代码与测试锚点：

- [GenericEvaluator](../../../spectre_cl/src/spectre_interactive/generic_evaluator.py)
- [PhysicalEvaluator](../../../spectre_cl/src/spectre_interactive/physical_evaluator.py)
- [物理结果契约测试](../../../spectre_cl/test/test_physical_evaluator.py)
- [DaemonPool](../../../spectre_cl/src/spectre_interactive/daemon_pool.py)
- [下游调用契约测试](../../../spectre_cl/test/test_yield_opt_contract.py)
- [工作空间生命周期测试](../../../spectre_cl/test/test_workspace_lifecycle.py)

## 1. 文档边界

本专题合并 Python Spectre 组件的职责笔记与下游接入契约，只展开该组件的依赖方向、
稳定接入面和生命周期约束。项目定位与非目标以[项目章程](../00_项目总览/00_项目章程.md)
为准，当前能力以[事实状态](../00_项目总览/01_当前事实状态.md)为准。
模块说明与 helper API 清单见[实现目录说明](../../../spectre_cl/src/spectre_interactive/README.md)，
不在本专题重复维护函数列表。未完成事项只进入根 `TODO`。
跨实现的目标行为与迁移门槛见[统一工作流契约草案](09_统一工作流契约.md)，
该草案不替换本专题的现有接入约定。
固定电路配置、性能与Jacobian联合求解、常驻生命周期及后续迁移设计见
[性能与灵敏度评估设计](10_PythonSpectre性能与灵敏度评估设计.md)，本专题不重复维护该目标设计。

## 2. 职责与依赖

以下路径均相对 SPICEUnion 根目录：

| 层次 | 位置 | 责任 |
|---|---|---|
| 通用执行与读取 | `spectre_cl/src/spectre_interactive/` | Spectre 常驻进程、批量分发、worker 隔离、结构化物理响应、MOS 工作点读取与数学原语 |
| 共享电路材料 | 独立私有 `external/` 子模块，PDK 仍本地装配 | 网表、PDK 引用、profile、节点/支路选择、指标字段与单位约定 |
| 算法适配 | 下游项目的 adapter，例如 `yield_opt` 的 `src/interface/` | 将自身数据结构映射为参数状态，选择网表/profile，检查失败和输出字段 |
| 决策 | 下游应用 | 优化目标、约束、penalty、良率分析与实验编排 |

通用层不硬编码具体电路的业务指标或优化策略；profile 可复用通用读取与数学原语，
不另写一套基础 PSF 读取。参考副本、探索实验及本地产物不成为正式实现或依赖入口；
成熟结论应提炼到实现、profile 或主文档，不保留平行事实来源。

依赖方向：

```text
generic_evaluator -> daemon_pool -> spectre_daemon
physical_evaluator -> generic_evaluator / operating_point / PSF reader
task_library -> PSF readers / metric_primitives
profile_runner -> external.profiles.<profile_id>.extract_metrics
profile / caller parser -> readers / metric_primitives / task_library
```

执行层和 reader 不反向 import 电路级 profile；reader 不依赖 daemon，数学原语不依赖
具体文件格式。profile 需要 native PSF 时复用 `libpsf_reader`，不直接 `import libpsf`。
是否属于通用层，重点判断能否跨电路/调用方复用，而不是是否暂时被
某个实验使用。

## 3. 接入面分层

### 主契约

- 组件根目录为 `<SPICEUnion>/spectre_cl`，导入路径保持 `src.spectre_interactive.*`。
- 物理评估推荐入口为 `PhysicalEvaluator.run(states, parse_func, operating_point_devices=...)`。
- `states` 为有限实数参数字典列表，parser 接收当前 worker 目录并返回字典，显式 `status` 须为 `success`。
- 输出为等长同序的 `PhysicalEvaluation`；执行、性能解析、可选工作点分别报告状态。
- `GenericEvaluator.run(states, parse_func)` 仍为任意回调的底层入口；单项失败可能为 `None`，不改变其契约。
- `cleanup()`、可选 `reload_workers()` 及工作空间所有权遵循下一节的生命周期约束。
- `profile_runner` 按 `external.profiles.<profile_id>.extract_metrics` 加载共享 profile，
  其选项由 profile 自己声明，通用层不解释业务含义。

### 辅助契约

PSFASCII/libpsf reader、数学原语与 `task_library` helper 可供 parser 复用，但不是
任务执行主入口。它们不承担业务评分；具体格式支持和 helper 行为见实现目录说明及测试。
`task_library` 是现有 convenience facade，不在其内部增加电路业务语义。

### 内部实现

子进程启动、`+interactive`/SKILL 握手、stdout 完成标志、线程调度和传输恢复是
执行组件内部细节，不应成为下游业务依赖。下游如需直接依赖这些细节，应先审视
是否缺少通用的接入能力。

该组件独立执行 Python 代码，不经过 C++ `Simulation`、`SimulatorPool` 或
OrderedConcurrentPool；也不输出 C++ ResultIR。其结果和失败语义不能套用
`spiceunion` binding 的结构化状态契约，当前组件不包含在 wheel/sdist 中。

## 4. 执行与工作空间生命周期

构造参数包括 `netlist_path`、`num_workers`、`work_dir_base`、可选
`workspace_namespace` 和 `keep_workspace=False`；默认值以构造签名为准。

- 每个 evaluator 独占一个 namespace，每个 worker 使用其中的独立目录。
- namespace 必须是单个目录名；绝对路径、`.`、`..`、嵌套路径、已有目录及符号链接
  均不被接管。显式命名时应确保目录尚不存在。
- 同一 worker 仿真成功后执行 `parse_func`，回调完成才归还 worker。
  目录会被后续仿真复用，不是每 job 永久保留的产物目录。
- 构造阶段启动失败会清理已启动进程；单项仿真/解析失败不污染同批其他结果。
  底层调用方须处理 `None`；结构化入口调用方须检查分项状态，不能把缺失当作零值。
- 调用方使用 `try/finally` 执行 `cleanup()`；清理停止并等待全部进程后，默认删除
  本次独占 workspace，`keep_workspace=True` 则保留。启动异常也遵循保留策略。
- 批次解析与 cleanup 串行化；清理可重复调用。进程停止或目录回收失败显式报错，
  未确认进程退出时保留目录；修复问题后可重试。
- `reload_workers()` 清理后重启，默认重新建立 workspace；保留模式仍会重建 worker 目录。
- parser 应返回内存中的指标/数组，或先将所需文件写入调用方实验目录。
  临时路径不保证在下次仿真或 cleanup 后有效。
- 不扫描其他 evaluator 或历史 namespace；`SIGKILL`、掉电、遗漏 cleanup 的残留
  需另行核实，不能递归清空共享根目录。

工作空间回收缺陷的修复背景见[归档记录](../30_归档备注/03_PythonSpectre工作空间回收记录.md)。

## 5. Python 物理评估与下游边界

本轮只收敛 Python + Spectre 性能/工作点入口，不改 C++、wheel 或现有导数算法。
`yield_opt` 通过正式 `PhysicalEvaluator` 接收物理结果，删除自身的工作点 PSF 解析器，
不直接依赖私有实验脚本。源码定位和命名空间保持不变，不在本轮迁移 Python 包名。

- SPICEUnion 负责物理参数批次执行、原始解析 payload、独立工作点结果和实际提交计数。
- profile 负责具体节点、支路、单位和物理指标定义，仍在可选私有材料仓库中管理。
- yield_opt 负责自由变量展开、工艺概率坐标、规格、优化预算、数据筛选与实验归档。
- 既有逐参数扰动输出是性能响应，不是 Jacobian；beta 梯度也不等于性能梯度，均不因入口迁移改变。

`execution_status=success` 仅表示底层进入结果回调，不承诺数值正确性；空结果记为
`result_unavailable`，不能据此定位为求解器错误。`parse_status` 和
`operating_point_status` 独立，已返回的失败 payload 仍保留；signed、可空辅助量与
曲线不在通用层裁剪。调用方选择必需指标、验证有限性并处理规格。
初始化/清理及批量契约错误仍抛异常，详细字段见实现说明。

工作点 reader 只解释文件与显式 MOS 器件字段，不判断饱和区或设计可行性。
`batch_calls/state_attempts` 是提交事实，不是进程、编译、内部分析数或优化预算单位。
实验原生灵敏度和链式模型映射尚未纳入正式接口；后续需明确梯度坐标、单位、完整性及
无效原因，再由 yield_opt 显式适配自由变量/概率坐标，不能把未完成项填零。

通用差分商、原生偏导链和指标导数已提炼到
[sensitivity 子包](../../../spectre_cl/src/spectre_interactive/sensitivity/README.md)，私有实验复用它们，
公开实现不反向依赖实验。该次整理不改 PhysicalEvaluator、不迁移下游，不表示任意参数状态
下的固定模型模板或原生 Jacobian 已就绪。链缺项返回 `value=None` 并保留诊断和输入名；
输入齐全不等于导数准确性已验收。PDK 解析、模型准备及科学验收仍由材料专题负责。

2026-12-13新增可选 `SensitivityEvaluator`：注入物理性能/原生偏导回调，统一返回命名的
`values/jacobian/status`，提供有限差分求导与原生链式求导两种方式。
共享变量通过显式方向系数拉回，差分每个探针传递完整物理状态，输出是差商而非扰动响应。
默认原生缺项保持None；显式声明 `fallback="finite_difference"`、步长和可选 stencil 后，
只对不可用的请求坐标/指标计算端到端差商，同列共享探针并复用原生中心性能。
`metadata.provenance/fallback_reasons` 逐项保留来源/原因，二阶单侧差分需调用方确认合法域，
不恢复历史模型输入差分补项，不吞掉回调异常。完整状态仅表达数学输入齐全，
不代替数值验收。yield_opt有独立仿射坐标适配试验，未切换其既有beta/训练/扰动响应入口。
真实模型准备仍由私有实验provider负责，公开组件不导入它。
可选 `InteractiveSession.run(..., analyses=...)` 支持按序选择分析及控制；
依赖顺序、结果清理和状态校验由配方负责，不自动关闭DC上挂载的sens。
可选`CircuitEvaluator`首版在此之上管理不可变参数/指标配置、懒启动提供方、完整请求锁、
预设差分策略、按列托底、输入恢复及顺序批次，返回物理坐标Jacobian。
本层不解析自由变量/概率坐标，不导入私有实验。四指标实验提供方适配不等于正式profile发布，
也不自动改变下游训练、扰动响应或beta路径。
低层常驻会话及电路配方的局部连续状态实验，不等于正式性能/Jacobian服务已完成验收；
后续服务设计、生命周期和迁移门槛统一见专题10，具体电路证据仍由私有材料维护。

## 6. 推荐接入与验证

先确认网表可独立仿真、include 和 PDK 可访问、参数名有效；再由 adapter 构造
`states` 和 parser，检查单项失败并使用 `try/finally` 清理。
参数说明与完整调用示例见
[实现目录说明](../../../spectre_cl/src/spectre_interactive/README.md#genericevaluator-api-与示例)，
不在专题中维护第二份示例。profile 入口依赖按权限初始化的私有根 `external/` 子模块，
公开主仓只记录版本指针；其中 `pdk/` 在私有仓也不入库，整个目录不进入 wheel/sdist。

从根目录回归：

```bash
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s spectre_cl/test
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s external/tests
```

第一条验证主线、工作空间与下游契约，不启动真实 Spectre；第二条需要私有材料已装配，
原生工艺表达式对照用例缺少本机 PDK 时跳过，其余用例不要求 PDK。
正式变更接入面时还应验证实际下游的 adapter/parser；本仓库内的模拟契约测试不能
代替下游全量回归。真实仿真仅在 simulator、许可和材料可用时按任务风险执行。
