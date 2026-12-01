# local 说明

## 功能

- 本目录存放 SPICEUnion 在当前机器上的本地运行产物、外部依赖构建产物和临时工作数据。
- 本目录不存放正式源码、可复用测试 fixture、项目开发文档或需要跨机器共享的配置。
- 已废弃的项目资产统一进入根 `old/`，本目录的 `archive/` 只保存迁移备份，二者不混用。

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
- 运行失败排查完成后，可以清理 `runtime/` 下不再需要的临时目录。
- 所有组件需要保留在仓库中的运行产物统一进入根 `local/runtime/`，不再建立组件级
  `local/runtime/`。Python Spectre 原有结果已合并到这里，其默认共享内存工作目录和
  cleanup 策略不变；需要写入本目录时由调用方显式配置 `work_dir_base`。
- 历史日志、网表及复验脚本按原始快照保留，旧绝对路径不批量改写；复跑前需重新核对。
  本机快捷链接保留其目标，不将链接指向的外部数据复制进仓库。
- `archive/runtime_merge/20261201_232214/` 保存此次合并的文件校验清单和原 README，
  与运行产物分开保管，不按 runtime 临时目录清理。
- `archive/spectre_cl/20261125_160409/` 保存原独立仓库的 Git 元数据；
  该归档不应按运行临时数据清理，迁移说明见归档内 `README.md`。
