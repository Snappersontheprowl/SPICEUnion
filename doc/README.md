# doc

本目录存放 SPICEUnion 文档。

## 读者与目录职责

| 读者 | 入口 | 内容 |
|---|---|---|
| 使用者（Python / C++ 嵌入） | `usage/` | 安装、读取结果、发起仿真、doctor 与边界 |
| 开发者 / 贡献者 | `develop_doc/`、根 `CONTRIBUTING.md` | 当前事实、架构、路线、阶段/专题、文档参与流程 |
| 项目规范维护者 | 根 `AGENTS.md`、`README_GUIDE.md` | 协作约定、全仓库唯一 README 写作规范 |
| 学习与研究（本地） | `study_notes/` | 工程实践、CI/CD 与 PDK 模型学习笔记（不入库） |
| 本人（私有） | `resume/` | 简历与面试材料（不入库） |

[README_GUIDE.md](README_GUIDE.md) 是所有 README 的唯一写作参考；
[develop_doc/README.md](develop_doc/README.md) 是开发文档地图与维护规范。
[usage/private_materials.md](usage/private_materials.md) 说明可选私有材料子模块的权限、
装配、双仓提交与公开 CI 边界；不需要材料权限即可构建通用核心。
Python Spectre 的职责契约和已解决问题也在主开发文档中维护，不再保留组件文档副本。

`resume/` 与 `study_notes/`（含 CI/CD 学习档案与 PDK 模型学习笔记）均为本地私有
材料，不入库；如本地保留请勿推送到公开仓库。

## 规则

- `README.md` 默认使用中文。
- 新增文档先判断读者再选目录：使用说明放 `usage/`，开发文档放 `develop_doc/`，
  不要把内部开发细节写进 `usage/`。
- 开发文档保留当前事实、有效计划和后续路线，不保留阶段流水账。
- 学习笔记只记录可复用工程实践与模型理解，不记录一次性操作过程。
