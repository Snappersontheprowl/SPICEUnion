# Python Spectre 组件与下游契约

状态：active；最后核对：2026-12-15。
范围：Python + Spectre 固定电路评估与 `yield_opt` 接入。C++ 绑定独立维护。

## 1. 职责边界

| 归属 | 职责 |
| --- | --- |
| SPICEUnion通用层 | 常驻进程、资源硬限制、状态事务、性能/Jacobian调度、PSF读取、分项状态 |
| 私有external/evaluators | 固定电路参数目录、指标定义、模型/实例绑定、仿真计划、原生提供方 |
| yield_opt适配层 | 自由变量展开、物理状态提交、结果坐标拉回、概率坐标及标签接受规则 |
| yield_opt算法层 | 采样、规格、优化目标、训练归一化、模型训练及良率统计 |

原生链和最终指标差分均由SPICEUnion执行；算法不组织电路差分探针或解释PDK。
外部材料不依赖yield_opt或试验脚本。公开主仓不导入私有电路正文，配置装配时才加载提供方。

## 2. 正式交互

源码组件的[包根](../../../spectre_cl/src/spectre_interactive/__init__.py)公开读定义和打开服务两个函数。
[service.py](../../../spectre_cl/src/spectre_interactive/service.py)提供唯一实现，下游从包根导入。
调用方传入状态和关键字参数，服务内部负责生成执行计划。

```python
from spectre_interactive import open_circuit

with open_circuit(configuration, output, sensitivity=True, max_workers=8) as circuit:
    result = circuit.evaluate(physical_state, sensitivity=True, parameters=physical_columns)
    values = circuit.evaluate(physical_state, sensitivity=False)
```

### 2.1 代码分层 S1、S2（2026-12-14）

| 职责 | 源码位置 |
| --- | --- |
| 物理定义、请求与命名结果 | [core/](../../../spectre_cl/src/spectre_interactive/core/) |
| 配方协议、服务参数与执行前校验 | [evaluation/](../../../spectre_cl/src/spectre_interactive/evaluation/) |
| 进程启动、输出读取、交互命令 | [runtime/](../../../spectre_cl/src/spectre_interactive/runtime/) |
| PSF ASCII、STRUCT、器件记录和 ACMatch 解码 | [results/](../../../spectre_cl/src/spectre_interactive/results/) |
| 原生偏导组合、差分探针和指标导数 | [sensitivity/](../../../spectre_cl/src/spectre_interactive/sensitivity/) |

物理列差分直接执行已预检的探针，各指标共用同一批状态。工作点读取在评估器锁内完成。

本机通过 yield_opt 连续请求两个 LDO 状态的联合原生导数、一次纯性能和一次单列差分。
四次调用复用同一份网表内容和 8 个进程，两个原生请求各返回 10 项性能及 1050 项有限导数。
这次抽查验证了调用和会话复用，未重新评定导数准确性。

### 2.2 请求和返回值

state包含电路配置暴露的完整网表参数，不是下游算法自由变量。
sensitivity必须显式声明，性能请求不传求导列，灵敏度请求必须给出列。
同一状态一次取得指标值和所需导数，不要求算法先求性能再求同一中心的梯度。
只请求性能时不执行原生或差分求导；纯性能所有者不准备求导进程组。
只有差分需求的任务在打开时声明 `method='finite_difference'`，同样不准备原生进程组；
后续不能在该所有者上请求原生。可选工作点读取只接受纯性能请求，避免把最后一个差分点误当中心结果。
结果包含命名values/jacobian/status/metadata；Jacobian指标为行、网表参数为列，
单位为指标单位除以参数单位。共享自由变量和概率坐标转换在yield_opt内完成。

原生和差分仅有native_chain/finite_difference两种方法，不静默回退。
旧“标称+每轴sigma，返回扰动性能”接口已废弃，不提供兼容转发。
新工艺训练标签是实际导数，不能沿用旧响应CSV或旧delta模型的标签含义。

### 2.3 代码分层 S3（2026-12-15）

固定电路统一走 `open_circuit`。计时实验从提供方的 `last_timing` 读取最近一次仿真和解析耗时，
无需接管进程或传入解析函数。独立网表实验直接使用 `InteractiveSession`，脚本负责分析选择和快照。
原回调执行器、独立进程池与守护进程实现已删除。

- 单点与 `evaluate_many` 共用评估器锁和执行路径。静态校验覆盖整批物理状态与差分步长，
  任一项非法则全批零求解。动态模型域逐点检查。按序执行并保留重复状态，空批次不启动。
  工作点在下一点更新前读完，运行异常停止后续项，关闭操作等待整个批次结束。
- 会话在新工作目录运行，保留日志和 raw。下一次求解可能覆盖 raw，
  需要逐点证据时先复制。关闭回收进程和配额。某个进程回收失败时继续处理其他进程，
  再次关闭只处理失败项。清理报错不会掩盖原求解异常。
- 验收覆盖工作区冲突、失败中止、子进程退出和超时回收。真实调用抽查了扫参、纯性能计时、
  联合原生导数和单列差分。物理定义逐项比对后，下游更新受影响的配方指纹。

补验中，越界的第二项使整批零启动。A、B、A 三点纯性能复用一个进程，每点读取 14 个器件的工作点。
两点原生批次共用 8 个进程，返回的 20 项性能、2,100 项导数及质量标记与此前逐点运行一致。
模拟第 2 个进程关闭失败时，8 个进程均收到关闭请求，重试仅处理第 2 个。上述检查覆盖执行行为，
导数准确性仍按各配方的质量标记解释。

### 2.4 代码分层 S4（2026-12-15）

私有材料以 LDO 为试点，按电路集中参数、网表、测量、原生求导和评估方案。六指标和十指标
共用物理参数与测量实现，各自保留网表精度及求导能力。算法仍通过 `open_circuit` 使用指定方案。
独立读取已有结果时，`profile_runner` 按 ID 委托私有材料注册表选择解析器。仅在请求时加载材料。

迁移验收先核对 6 张展开网表和 13 份下游物理定义，再更新受共享源码影响的指纹。
六指标的 12 项差分导数、十指标两点的 2,100 项原生导数、纯性能和单列差分与基线逐项一致，
质量标记保留。十指标连续请求复用同一组 8 个进程，第二点耗时由 17.902 秒变为 17.904 秒。
本次核对迁移等价性，原生导数的准确性仍以各项质量标记为准。

### 2.5 代码分层 S5（2026-12-15）

AMP、BGR_AMP 和 LDO 共用 `external/evaluators/<电路>/` 布局。下游引用 `plans/` 里的方案，
物理参数从 `parameters.json` 读取，网表与解析实现分别在 `netlists/` 和 `metrics/`。
通用性能提供方按方案读取有序指标和单位，加载电路自己的字段映射。既有 profile ID 仍从注册表解析。
AMP、BGR_AMP 继续提供纯性能与显式有限差分，原生链仅按已发布的能力请求。

回归逐项核对 13 份物理定义。下游对 AMP 和 BGR_AMP 的 6 份方案各执行纯性能、设计与工艺各一列
差分、再次纯性能。同一方案复用一个进程。迁移前后对应请求的 24 个性能字段、48 个导数和状态一致。
共用提供方的 LDO 六指标另核对 12 项导数。外部 C++ 用例补验了电源支路读取和输出格式识别，
`external-libpsf` 132 项通过。此处验证迁移等价性，未扩大求导范围。

### 2.6 代码分层 S6（2026-12-15）

- `spectre_cl/pyproject.toml` 构建独立的 `spiceunion-spectre` wheel，导入名为 `spectre_interactive`。
  公开包可单独使用，不加载 C++ 绑定、私有配方或 PDK。
- 私有 `external` 只允许本地可编辑安装。下游按需加载，以 `external.PROJECT_ROOT` 解析相对配方路径。
  不再改写 `sys.path` 或下游 `src.__path__`。迁移目录后重新安装，源码变动后重新核对来源指纹。
- 本地 Python 3.10 验收对比了 13 份物理定义，除来源身份外内容一致。
  真实仿真对比覆盖 6 份配方的性能与差分，以及两个设计点的 2,100 项原生导数和质量标记。
  结果与 S5 一致，仅说明迁移保持现有行为。

## 3. 生命周期和资源

一个任务长期持有一个所有者；固定网表在准备时建立，正常状态更新不重读或重启。
一次请求独占更新、分析、读取和恢复；工作点等辅助读取也在所有者锁内完成。
返回数值在内存中独立存在，不以可被下次覆盖的raw路径作为主要结果。
请求失败不自动重启，调用方显式结束或创建新的所有者；缺失结果不补零。

本机同用户受管Spectre进程硬上限40，单进程1线程；超过立即报错，不排队、不降配。
跨Python进程通过非阻塞OS文件锁共享额度。该限制不管理组件外的手动仿真器，
不等于系统级CPU、内存或孤儿进程治理。
提供方内部进程计入整个预算，不允许上层另行乘开一套无界嵌套池。
准备、初始化、温启动、探针状态组和内部分析分别统计，不能混为一次仿真。

## 4. 结果和质量

执行完成、数值存在、求导链完整、准确性验收是四件不同的事。
已知准确性问题保留质量标记，不阻止返回已有数值；真正未求得的项为None并附状态。
配置错误、来源漂移、非法参数和资源越限明确报错；不得通过裁剪、填零或差分掩盖。
训练/算法是否接受缺项由yield_opt决定，不把数值存在当作全域准确性通过。
具体电路支持与失败项维护在私有提供方README，不复制到公开文档。

## 5. 低层构件

PSFASCII/libpsf读取与数学原语独立于电路和算法。
CircuitEvaluator管理固定配置和求导事务；InteractiveSession执行显式分析计划；
SensitivityEvaluator提供原生链、最终指标差分和显式托底调度。
接口结构与后续能力设计见[专题10](10_PythonSpectre性能与灵敏度评估设计.md)。

## 6. 验证与发布

```bash
python -m pip install ./spectre_cl
python -m unittest discover -s spectre_cl/test
python -m pip install -e "./spectre_cl[binary]" -e "./external[experiments]"
python -m unittest discover -s external/tests
```

公开测试验证协议、物理坐标、资源边界与生命周期；材料测试验证具体提供方。
实际接入还须运行yield_opt适配及真实Spectre联调，不用模拟测试冒充真实验证。
external是独立私有材料仓库，PDK和运行结果不提交；先发布私有提交，
再更新主仓gitlink，不将未发布材料正文或历史推至公开仓库。
