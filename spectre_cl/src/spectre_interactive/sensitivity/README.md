# 灵敏度计算原语

本目录维护两条求导路径共用的标量计算，不依赖 Spectre 进程、PDK、具体电路或 yield_opt。
当前不是完整的“固定网表 + 性能/Jacobian”评估服务，也不自动发现网表参数或求导支持范围。

## 模块与命名

| 模块 | 职责 |
| --- | --- |
| `finite_difference.py` | 中心差分、一阶和二阶前向差分的差商，支持实数/复数响应 |
| `native_chain.py` | 原生偏导与显式参数映射的链式组合，保留直接项和缺失项 |
| `metric_derivatives.py` | 固定端点斜率、归一化比值、复响应 dB/局部相位的导数规则 |
| `_numeric.py` | 内部有限标量与步长校验、稳定求和 |

模块按计算职责命名。差分 stencil 是一种求导路径的数值配置，不作为额外 provider；
指标链式转换也不是第三种求导方式。`__init__.py` 保持轻量，显式从所属模块导入函数。

## 数值契约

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

## 验证

从 SPICEUnion 根目录运行，无需材料、PDK 或 Spectre：

```bash
PYTHONPATH="$PWD/spectre_cl" python -m unittest discover -s spectre_cl/test -p test_sensitivity_calculations.py
```

测试覆盖差商单位、单侧 stencil、实/复链、缺失和已知无效零项、抵消项、指标规则及非法输入。
这些测试不替代真实网表参数更新、求解器导数准确性或性能计时验收。
