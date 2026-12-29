# local 说明

## 功能

- 本目录存放 SPICEUnion 在当前机器上的本地运行产物、外部依赖构建产物和临时工作数据。
- 本目录不存放正式源码、可复用测试 fixture、项目开发文档或需要跨机器共享的配置。
- 已废弃的项目资产统一进入根 `old/`，本目录的 `archive/` 只保存迁移备份，二者不混用。

## SPICE 仿真器

多项目共用的安装放在工作区之外，例如 `~/spice_simulators/<仿真器>/<版本>/bin/`。
用 `SPICEUNION_NGSPICE` 和 `SPICEUNION_SPECTRE` 选择可执行文件，具体规则见[工具链探测](../doc/usage/README.md)。
本机可在已有终端执行 `source ~/spice_simulators/env.sh`，再运行 `~/spice_simulators/check`。
这些用户级文件随本机安装维护，其他环境可直接指定自己的程序路径。

## 本级模块职责

- `external/`：存放本机外部依赖源码、构建目录或安装产物，例如用于验证的 `henjo/libpsf` 本地构建结果。
- `runtime/`：存放本机运行 SPICEUnion、Spectre、Ngspice 或相关验证流程时产生的临时输入、输出和工作目录。
- `archive/`：存放本地迁移备份，不作为源码或日常开发入口。

## 命名规则

- 本目录下的一级目录应使用稳定职责名，例如 `external/`、`runtime/`、`archive/`。
- 外部依赖相关内容应放在 `external/<dependency_name>/` 下。
- 运行产物相关内容应放在 `runtime/<scenario_name>/` 下，场景名应能说明来源或用途。
- 多次运行使用 `runtime/<scenario_name>/<YYYYMMDD_HHMMSS[_标识]>/`；合并既有数据时
  不覆盖同名文件，旧目录名和历史快照可原样保留。
- 迁移备份放在 `archive/<component>/<YYYYMMDD_HHMMSS>/` 下；保留前应说明来源与恢复边界。
- 不使用 `tmp`、`new`、`final`、`test2`、`v2` 这类阶段性目录名作为正式入口。

## 当前约定

- 除本 README 外，本目录下的内容不进入版本库。
- 可复用、可审查的小型测试数据应放入 `tests/fixtures/`，不要长期留在 `local/`。
- 构建 libpsf 等外部依赖时，可以把本机安装结果放在 `local/external/` 下，由 CMake 按项目配置查找。
- `runtime/` 是可清理、非持久化的运行区；确认没有进程使用后，可以清空全部内容，
  包括临时输入、输出、日志、验证报告、虚拟环境及本地占位说明，保留目录本身即可。
- 清理 `runtime/` 不跟随软链接，只删除链接本身；不因此清理链接目标、
  `archive/`、`external/` 或仓库外的仿真结果。
- 所有组件需要保留在仓库中的运行产物统一进入根 `local/runtime/`，不再建立组件级
  `local/runtime/`。Python Spectre 原有结果已合并到这里，其默认共享内存工作目录和
  cleanup 策略不变；需要写入本目录时由调用方显式配置 `work_dir_base`。
- 尚未清理的日志、网表及复验脚本保持原始快照，旧绝对路径不批量改写；复跑前需重新核对。
  文档中的 `local/runtime/...` 路径可以是历史位置，不保证当前仍有数据；需要长期保留的
  可复现输入、测试和正式结论应进入对应受版本管理的模块，而非依赖运行缓存。
  本机快捷链接不将其指向的外部数据复制进仓库，也不作为保留外部数据的备份。
- `archive/runtime_merge/20261201_232214/` 保存此次合并的文件校验清单和原 README，
  与运行产物分开保管，不按 runtime 临时目录清理。
- `archive/spectre_cl/20261125_160409/` 保存原独立仓库的 Git 元数据；
  该归档不应按运行临时数据清理，迁移说明见归档内 `README.md`。
