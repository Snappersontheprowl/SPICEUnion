# 灵敏度计算原语

本目录维护两条求导路径共用的标量计算与显式方向Jacobian调度，不依赖具体电路或 yield_opt。
`SensitivityEvaluator`委托注入的性能/原生回调执行物理求解，不自动发现参数、准备PDK模型、
管理常驻会话或推断求导支持范围；当前仍不是完整的固定网表评估服务。
固定配置、提供方生命周期与物理列请求由上层`circuit_evaluator.CircuitEvaluator`负责，
本目录保持为不拥有仿真器的数学调度层。

## 模块与命名

| 模块 | 职责 |
| --- | --- |
| `finite_difference.py` | 中心差分、一阶和二阶前向差分的差商，支持实数/复数响应 |
| `stencil.py` | 为独立方向请求生成探针，按列共享同一组扰动，接收单次或[独立批处理](../README.md#ngspice-批处理)返回的有序响应，计算差商并记录逐列来源 |
| `acmatch.py` | 使用 `results/acmatch.py` 解码的两组报告恢复有符号复导数 |
| `native_chain.py` | 原生偏导与显式参数映射的链式组合，保留直接项和缺失项 |
| `metric_derivatives.py` | 固定端点斜率、归一化比值、复响应 dB/局部相位的导数规则 |
| `evaluator.py` | 注入物理回调、二阶差分调度、显式方向拉回、逐项回退与来源标记 |
| `_numeric.py` | 内部有限标量与步长校验、稳定求和 |

模块按计算职责命名。差分 stencil 是一种求导路径的数值配置，不作为额外 provider；
指标链式转换也不是第三种求导方式。`__init__.py` 保持轻量，显式从所属模块导入函数。

## 数值契约

固定电路由 `evaluation/validation.py` 按物理边界选择模板并生成完整探针状态。
`evaluate_prepared` 直接使用这组状态。独立数学接口 `evaluate` 支持任意线性方向，
在 `prepare_directions` 中创建同一种请求。两条路径都在求解前拒绝浮点舍入后重合的探针。

- `central_difference(minus, plus, step)` 的两个响应必须分别来自 `x-step` 与 `x+step`；
  输出是差商，不是响应或响应增量。`step` 使用所求参数的实际坐标单位。
- `forward_difference_second_order(center, plus, plus_twice, step)` 要求等距的三个点；
  调用方负责边界与实际参数绑定，不能先裁剪采样点再沿用原步长。
- 拒绝布尔、字符串、非有限输入、无效步长及非有限结果；真实的零导数仍是有效数值。
- `combine_partials(partials, coefficients, direct=..., unavailable=...)` 计算
  `direct + sum(partials[q] * coefficients[q])`，其中系数为 `dq/dx`。
  不推断 PDK 依赖，也不自动做模型输入扰动。
- `ChainDerivative.value` 只在链完整时提供；缺失、`None` 或显式 `unavailable` 的非零贡献
  导致 `value=None`，缺失输入名见 `missing_terms`。`diagnostic_value` 仅为可取得项之和，
  不得作为完整梯度使用。零系数不要求偏导；不能只凭偏导为零判断它失效。
- 复数链按实部/虚部分别稳定求和，保留符号和抵消项。原生数值的物理准确性由配方验收，
  `complete` 只表达输入齐全，不表示准确性已验证。
- 固定区间斜率假定扫描端点不随求导参数移动；比值规则包含分母的导数。
  dB/相位规则针对局部复响应，不能直接用于相位跳变或未验证的交越点指标。

单位、参数/指标顺序、测量条件、可行域、bin 约束和误差门槛由固定电路配置及调用方
声明。本层不做 sigma 缩放、训练归一化、概率推断、优化预算或求解结果缓存。

## 与实验的关系

私有 LDO 实验从本目录复用差分与链式计算，电路命名、PDK 装配、条件选择、
对照实验和可用性门控仍在材料仓库。公开组件不反向导入实验脚本或私有 profile。
历史手动补项仅是材料中的复现实验，不是这里的第三种正式求导方式。
模型动态准备、完整工艺梯度、interactive 连续状态验收及下游统一调用仍是后续工作。

## 显式Jacobian入口

```python
from spectre_interactive.sensitivity.evaluator import SensitivityEvaluator

evaluator = SensitivityEvaluator(performance=performance_callback, native=native_callback)
result = evaluator.evaluate(
    state={"m1_w": 20e-6, "m2_w": 20e-6},
    directions={"input_pair_w": {"m1_w": 1.0, "m2_w": 1.0}},
    metrics=["output_voltage"],
    method="finite_difference",
    steps={"input_pair_w": 20e-9},
)
```

- `performance(state)`接收每个中心/探针的完整物理状态，返回同口径性能字典。
  中央差分结果是 `(f(x+h)-f(x-h))/(2h)`，原响应只保留在metadata，不冒充导数。
- `native(state, parameters, metrics)`返回物理坐标的 `JacobianResult`；调度器按给定
  `dq/dcoordinate` 系数组合，包括多管共享坐标，不做概率、标准差或训练归一化。
  `method="native_chain"` 默认严格原生，不接收差分步长、不自动补项。
  显式指定 `fallback="finite_difference"` 和逐坐标 `steps` 后，仅补算缺失/被配方禁用的项。
  补算的是请求坐标对最终指标的完整差商，不是向原生链塞入模型输入的差分补项。
- 返回 `values[metric]`、`jacobian[metric][coordinate]`、`status[metric][coordinate]`。
  非 `complete` 的导数字段必须为 `None`；`complete`只表示回调报告链完整，不是准确性背书。
  `JacobianResult.complete`还要求所有请求的性能值可用，空导数轴不使缺失性能变成成功。
  指标缺失、求导不支持和链缺项分别由状态表达。未知方法、轴不一致、非有限值、无效步长拒收。
- 调用方负责合法域、测量窗口与模型/bin约束，不能裁剪差分探针后仍沿用原步长。
  回调异常直接传播，不虚构执行成功，不输出假零。

### 原生优先、差分托底

```python
result = evaluator.evaluate(
    state=physical_state,
    directions=coordinate_directions,
    metrics=requested_metrics,
    method="native_chain",
    fallback="finite_difference",
    steps=coordinate_steps,
    schemes=coordinate_schemes,  # central / forward / backward，省略时全部 central
)
```

两种数学求导方式不变；fallback 是显式调度策略，不是第三种算法。
每个需要补算的坐标只执行两个探针，供该列所有指标共用；不重复求原生回调已返回的中心性能，
不覆盖可用原生项。全部原生可用时，差分调用数为零。前/后向采用中心与两个同向探针的
二阶差分；合法域由调用方检查，不缩步、不裁剪。尚不可测的中心或探针仍返回 `None`。

`metadata.provenance[metric][coordinate]` 为 `native_chain`、`finite_difference` 或 `None`；
`fallback_reasons` 保留原生不可用原因，`schemes/steps/stencil_responses/stencil_jacobian`
保留可复核证据。顶层 `method="native_chain"` 表示请求策略，不能据此声称所有结果都是原生。
`state_evaluations` 只计调度器性能回调次数，原生内部求解次数由 provider 另报。
provider 对已知准确性失败项必须返回不可用状态，而不是有限数值加 `complete`。
原生异常、文件身份漂移、轴错误等直接失败，不用差分掩盖实现错误或仿真故障。

下游的可选试验适配只负责配置/坐标/指标映射，不替换其已有训练、扰动响应或beta接口。
材料中的动态模型回调仍属实验路径，不作为公开组件的反向依赖。

## 验证

从 SPICEUnion 根目录运行，无需材料、PDK 或 Spectre：

```bash
python -m unittest discover -s spectre_cl/test -p 'test_sensitivity*.py'
```

测试覆盖差商单位、单侧 stencil、实/复链、缺失和已知无效零项、抵消项、指标规则及非法输入。
这些测试不替代真实网表参数更新、求解器导数准确性或性能计时验收。
