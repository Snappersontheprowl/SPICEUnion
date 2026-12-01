# reference

这个目录用于存放当前仍有信息价值、但不属于主线实现的参考资料。

这里的内容通常用于：

- 查 Spectre 帮助文本
- 回看历史日志或排障摘录
- 理解某类工具链的背景信息
- 保留外部实验项目中已经验证过、但不属于当前主线实现的材料

本 README 和 `refer_projects/README.md` 由 SPICEUnion 跟踪；指定的第三方参考项目
以固定提交的 Git 子模块管理。其余参考资料、帮助文本和实验内容仍保留在本地、忽略 Git。

如果你要修改当前主线功能，请优先看：

- `../src/spectre_interactive/`
- `../test/`

## 当前参考入口

- `spectre_try/`
  - Spectre 尝试与经验积累区，用于保存各种电路、仿真类型和 PDK 探索材料。
  - 该目录只作为参考资料，不是 `spectre_cl` 的主线执行入口。
  - `cli_reference/` 保存 Spectre 命令行帮助与历史日志快照，不作为运行产物目录。
  - PDK 学习笔记由根 `doc/study_notes/PDK模型学习/` 统一维护，仍为本地忽略资料。
  - 纳入范围与排除范围见 `spectre_try/docs/INTEGRATION_NOTE.md`。
- `refer_projects/`
  - 第三方参考子模块集合，目前包含 `pyspectre/` 和 `skillbridge/`。
  - 用于查阅设计思路、接口风格和实现对比，不作为当前项目的构建或运行依赖。
  - 默认检出不要求初始化；按需初始化与固定版本更新见[本级说明](refer_projects/README.md)。
