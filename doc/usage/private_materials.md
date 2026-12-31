# 私有材料接入

## 边界

SPICEUnion 公开仓库维护通用核心、语言绑定、Python Spectre 执行组件及公开测试。
根 `external/` 是独立 Private 仓库 `SPICEUnion-materials` 的可选子模块，维护真实电路输入、
电路专属 profile、可复现实验、材料文档及测试。公开 Git 只记录子模块地址和固定提交，不提供其中内容。
PDK 在材料仓库中也不入库，运行产物统一留在根 `local/runtime/`。
私有材料不是当前 wheel/sdist 的一部分，也不是默认构建或公共 CI 的前置条件。
共享网表统一放在 `external/netlists/<工艺>/<电路>/`。只有输入的电路可独立仿真，
面向下游的正式方案由 `external/evaluators/<电路>/plans/` 声明。解析注册表位于 `external/evaluators/registry.json`，
实验输入、脚本与索引位于 `external/simulation_experiments/`。材料文档从 `external/doc/README.md` 进入。
它们在私有仓库入库不表示成为稳定用户接口；实验输出继续使用根
`local/runtime/spectre_try/`，不在公开仓库或材料仓库提交原始运行产物。

## 获取与装配

没有私有权限时直接克隆、构建公开仓库，不使用全量递归初始化。
已有权限的维护者从 SPICEUnion 根目录按需执行：

```bash
git submodule update --init -- external
```

GitHub 私有仓库需要授权 SSH key 或其他凭据；公开主仓权限不会自动授予私有材料权限。
已发布电路按 `external/evaluators/<电路>/plans/` 选择方案。独立结果解析通过
`spectre_interactive.profile_runner.extract_profile_metrics(profile_id, work_dir)` 读取已有结果。
材料专属操作见初始化后的 `external/README.md`。
`SPICEUNION_SPECTRE_MATERIALS_DIR` 指向包含 `external/` 的上级目录，通常为 SPICEUnion 根。

使用 Python 电路服务时，确认材料版本包含 `external/pyproject.toml`。在调用方环境中从主仓根目录执行

```bash
python -m pip install -e "./spectre_cl[binary]" -e "./external[experiments]"
python -I -c 'import external, spectre_interactive as api; print(external.PROJECT_ROOT, api.__file__)'
```

材料只允许本地可编辑安装。目录迁移后重新安装并检查上面的路径。
`SPICEUNION_SPECTRE_MATERIALS_DIR` 用于 C++ 侧材料定位，Python 侧通过安装的 `external` 定位。
如主仓固定版本尚未包含安装入口，需先取得相配的私有提交。

## 日常提交

分别管理两个仓库：先在 `external/` 提交材料，确认私有远程已包含该提交，再在公开主仓
提交 `external` 版本指针。不使用 `git add -f external/<文件>` 把材料重新纳入主仓。
切换主仓版本后，在确认本地材料已提交、无未保存改动时更新子模块，不能覆盖材料编辑。

公开工作区启用本仓推送检查：

```bash
git config core.hooksPath .githooks
python3 scripts/check_materials_boundary.py
python3 -m unittest discover -s scripts/tests -v
```

门禁允许 `external` gitlink，拒绝主仓当前或待推送提交中的普通 `external/`、
`spectre_cl/external/` 材料树；先删除文件再 push 不能绕过祖先检查。
它是误操作防护，不是权限控制或完整敏感信息扫描；不要禁用门禁来推送私有历史。

## CI 与真实验证

- 公开 `ci-eda-free` 仅验证通用 Python 组件、材料边界与公开 C++/binding 测试，
  不初始化私有子模块，不读取私有凭据或材料，不上传私有结果。
- 私有 `ci-profiles` 按材料分支固定公开核心的完整提交 SHA。开发分支依赖新接口时，先推送公开核心并核对 `ci-eda-free`，再更新私有仓库对应分支的 Actions 变量。变量名和分支选择规则见材料仓库 `README.md` 的「私有 CI」。
- 每次推送按分支和提交 SHA 检查对应工作流。材料仓的 Python 3.10 和 3.12 均应检出预期核心并实际通过测试，随后再同步公开仓库的 `external` 指针。只更新变量时需在对应分支手动触发验证。
- 真实仿真预设依赖维护者提供的材料、工具和许可证，不要求公开材料。
  公共仓库的 Actions 日志和 artifacts 不能承载私有网表、输出或指标；
  `ci-external` 和 `ci-pypi` 的私有材料真实仿真 job 已停用，待迁至私有执行环境。
- 初始化私有子模块不等于装好 PDK；需按材料仓库说明装配准确模型版本，不能替代授权核对。

## 历史说明

拆分前材料只存在于未推送本地提交。主仓未推送历史需移除这些路径后才能公开推送，
已公开基点保持不变。原完整历史与材料快照留在忽略的本地备份，不建立可能误推的公开分支。
