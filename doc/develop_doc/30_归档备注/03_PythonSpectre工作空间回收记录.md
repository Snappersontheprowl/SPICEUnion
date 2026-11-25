# Python Spectre 工作空间回收记录

状态：`resolved`（2026-11-21）
最后验证：`2026-11-25`（迁移归档并核对代码，未重跑真实仿真）

本文保留已解决缺陷的原因与修复背景，不作为当前接口的平行说明。
当前生命周期约束以[组件与下游契约](../20_专题记录/08_PythonSpectre组件与下游契约.md)为准。

## 原因

旧实现的 `GenericEvaluator.cleanup()` 仅调用 `DaemonPool.shutdown_all()` 停止
Spectre 进程，没有删除 `<work_dir_base>/<workspace_namespace>/`。
`SpectreDaemon._prepare_workspace()` 只在 worker 启动或重启时清理同名 worker 目录。
连续仿真复用当前目录，但每次独立实验创建新的 namespace，已结束实验的 raw、PSF、
日志和 AHDL 编译缓存因此持续占据 `/dev/shm`。这是临时目录生命周期遗漏。

## 当前修复

- `GenericEvaluator(..., keep_workspace=False)` 默认在 `cleanup()` 中停止并等待
  全部 worker，然后删除本次 pool 独占创建的 workspace。
- 显式 `keep_workspace=True` 保留本次 workspace，供调试读取原始文件。
  保留策略也适用于启动失败，构造异常会带出 worker 的 workspace 路径。
- namespace 必须是单个目录名，已有目录和符号链接一律拒绝接管；清理前检查目录身份。
  不扫描或删除其他 evaluator、历史 namespace 或 `work_dir_base` 本身。
- 批次执行和清理串行化，解析完成前不移除其文件。清理可以重复调用。
- 启动失败时先等待所有启动线程退出，再关闭全部 worker 并按策略回收。
- 优雅退出超时后强制终止并等待子进程；未能确认进程退出时保留句柄及目录，报错后可重试。
  单个停止失败仍会尝试停止其他 worker。目录删除错误不会被忽略。
- `reload_workers()` 关闭旧进程后重新启动；默认重新创建 workspace，保留模式重建各 worker。

上游仍需用 `try/finally` 调用 `cleanup()`，并在返回前把需要长期保存的指标、日志
摘要或原始文件写入自己的实验产物目录。`parse_func` 返回的临时文件路径不保证在
下一次仿真或 `cleanup()` 后存在。接口示例见
[spectre_interactive README](../../../spectre_cl/src/spectre_interactive/README.md)。

## 边界与历史残留

修复不自动处理旧 namespace，也不保证在 `SIGKILL`、系统掉电或调用方未执行
`cleanup()` 时回收。已有历史目录需先核实进程使用情况，再按上游项目约定归档；
不要递归清空共享根目录。运行中的旧 Python 进程不会自动加载此次代码变化。

## 验证

`spectre_cl/test/test_workspace_lifecycle.py` 覆盖默认回收、调试保留、重载、重复 cleanup、
历史与并发目录隔离、namespace 越界和符号链接拒绝、启动失败、停止失败重试、
解析与清理互斥，以及优雅退出超时后的 kill/wait 顺序。
相关回归还包括组件测试目录下的 `test_spectre_daemon.py`、`test_yield_opt_contract.py`
与 `test_package_native.py`。这些测试不要求真实 Spectre；本节说明原修复的验证范围，
不代表本次文档迁移重跑了仿真。
