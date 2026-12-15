# Spectre Python 组件协作约定

本目录属于 SPICEUnion，继承父目录 `AGENTS.md`；不是独立仓库。

## 范围

- 维护中的实现仅位于 `src/spectre_interactive/`，主线测试位于 `test/`。
- 共享网表、PDK、用户层 profile 和材料测试位于父目录的可选私有子模块 `external/`，
  材料内容不由公开主仓跟踪；profile 回归只在私有材料已装配时运行。
- 保留现有模块路径与对外契约。下游 `yield_opt` 依赖本目录，不因维护归属调整而改名。
- 废弃资产统一放入 SPICEUnion 根 `old/`，默认只查看其 README；本组件的历史资产
  与运行产物分别迁至根 `old/`、`local/runtime/`，不再维护组件 `local/`。
  `docs/`、`refer_projects/` 和历史运行快照默认不修改，除非任务明确要求。
- Spectre 实验材料位于根私有子模块 `external/simulation_experiments/`，由材料仓库跟踪，
  不在本组件内维护平行实验区；不是通用执行实现或正式 profile 入口。
  原始日志保持历史上下文，实验输出仍写入根 `local/runtime/spectre_try/`。
- `docs/` 保存本地实验指南和命令行参考快照，整体忽略 Git，不替代根开发文档。

## 环境与测试

- 仓库根为 SPICEUnion 根目录；Python 使用 `design_automation` conda 环境。
- 以下命令均在 SPICEUnion 根目录执行：

```bash
python -m pip install ./spectre_cl
python -m unittest discover -s spectre_cl/test
python -m pip install -e "./spectre_cl[binary]" -e "./external[experiments]"
python -m unittest discover -s external/tests
```

- 先做 Python 层测试；`spectre`、网表与 PDK 可用后再做真实仿真。
- 下游契约回归包括 `test/test_yield_opt_contract.py` 与 `test/test_package_native.py`。
- 私有 PDK 位于 `<SPICEUnion>/external/pdk/`，不在本目录内。

## Git、任务与文档

- 在 SPICEUnion 根目录提交，只包含任务相关文件；不得初始化或恢复组件独立 `.git`。
  `refer_projects/` 中已登记的第三方子模块是明确例外，由父仓库固定其 gitlink。
- PDK、运行产物、本地参考资料与旧 Git 备份不加入源码提交；第三方子模块只记录来源与
  固定提交，不自动执行上游代码，也不把展开的源码作为父仓库普通文件提交。
- 重构前先在 SPICEUnion 根 `TODO` 写步骤；完成后当轮收口，并同步根与组件 README。
- 未完成事项统一进入根 `TODO`，本目录不再维护独立任务清单。
- 组件职责与下游契约在根 `doc/develop_doc/20_专题记录/08_PythonSpectre组件与下游契约.md`
  维护，已解决问题进入主归档；本目录只保留就近 README 与局部协作约定。
- 行为、入口、配置与测试方式变化时，及时同步相关文档。
- README 使用中文，写法可参考根 `doc/README_GUIDE.md`。
