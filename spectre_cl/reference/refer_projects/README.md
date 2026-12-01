# 第三方参考项目

## 职责

本目录用 Git 子模块保存可复现的第三方参考版本，用于源码阅读、接口风格与实现对比。
这些项目不是 SPICEUnion 的构建、运行或默认测试依赖，也不自动安装到 Python 环境。
保留上游许可证，不将参考代码的许可视为 SPICEUnion 的 Apache-2.0。

| 子模块 | 上游 | 许可证文件 |
|---|---|---|
| `pyspectre/` | [augustunderground/pyspectre](https://github.com/augustunderground/pyspectre) | `pyspectre/LICENSE`，MIT |
| `skillbridge/` | [unihd-cag/skillbridge](https://github.com/unihd-cag/skillbridge) | `skillbridge/LICENSE`，LGPL-3.0 |

来源 URL 以根 `.gitmodules` 为准，版本以 SPICEUnion 提交中的 gitlink 为准，
不在文档另维护版本表。首次转换选择了与现有副本所有文件内容一致的上游提交，
没有顺带升级或丢弃本地修改。原副本及比对清单备份在本机
`local/archive/reference_submodules/20261201_233814/`，不随源码分发。

## 初始化

普通 `git clone` 后可以直接开发 SPICEUnion，不初始化参考子模块也不影响主线。
需要阅读参考源码时，在 SPICEUnion 根目录执行：

```bash
git submodule update --init --recursive -- spectre_cl/reference/refer_projects/pyspectre spectre_cl/reference/refer_projects/skillbridge
git submodule status
```

拉取父仓库新提交后，再执行同一条 `submodule update` 以检出父仓库固定的版本。
子模块通常处于 detached HEAD，这是固定提交的正常状态；不要把自动跟随上游分支
作为主线构建步骤，也不要对本目录使用无意的 `update --remote` 升级。

## 显式更新

先确认子模块没有未提交改动，再选择经过审阅的上游提交：

```bash
git -C spectre_cl/reference/refer_projects/pyspectre fetch origin
git -C spectre_cl/reference/refer_projects/pyspectre checkout --detach <upstream-commit>
git add spectre_cl/reference/refer_projects/pyspectre
```

随后按项目规则在父仓库提交 gitlink 变化，说明更新原因；另一子模块操作相同。
不直接修改上游参考源码，也不向上游推送本项目的变更。确需修改时另行明确贡献或 fork
方案，不能覆盖用户改动。来源变化还需同步 `.gitmodules` 和本说明。

## 目录约定

- 子目录按稳定上游项目名命名；新增参考项目需登记 `.gitmodules`、父仓库 gitlink 和本说明。
- 本目录只跟踪 README 与已登记子模块，不能把展开的第三方源码当成普通父仓库文件提交。
- Spectre 帮助与实验位于组件 `spectre_try/` 本地实验参考区，不因子模块接入而公开。
- 当前整个 `spectre_cl/` 排除 wheel/sdist，参考子模块也不进入 Python 安装包。
- 本目录仅为参考：不自动执行上游脚本、安装依赖或连接 EDA 环境。
