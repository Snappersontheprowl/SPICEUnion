# reference

这个目录用于存放当前仍有信息价值、但不属于主线实现的参考资料。

这里的内容通常用于：

- 查 Spectre 帮助文本
- 回看历史日志或排障摘录
- 理解某类工具链的背景信息
- 保留外部实验项目中已经验证过、但不属于当前主线实现的材料

本 README 和 `refer_projects/README.md` 由 SPICEUnion 跟踪；指定的第三方参考项目
以固定提交的 Git 子模块管理。其余参考资料仍保留在本地、忽略 Git。
Spectre 本地实验与命令行资料由同级 `../spectre_try/` 维护，不属于本目录。

如果你要修改当前主线功能，请优先看：

- `../src/spectre_interactive/`
- `../test/`

## 当前参考入口

- `refer_projects/`
  - 第三方参考子模块集合，目前包含 `pyspectre/` 和 `skillbridge/`。
  - 用于查阅设计思路、接口风格和实现对比，不作为当前项目的构建或运行依赖。
  - 默认检出不要求初始化；按需初始化与固定版本更新见[本级说明](refer_projects/README.md)。
