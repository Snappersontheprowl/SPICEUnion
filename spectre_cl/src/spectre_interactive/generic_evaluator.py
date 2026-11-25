import logging
import os
import uuid
from typing import Any, Callable, Dict, List, Optional

from .daemon_pool import DaemonPool


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class GenericEvaluator:
    """
    【通用 Spectre 评估器】

    职责：
    1. 资源调度：管理底层的 SpectreDaemon 进程池。
    2. 任务分发：将参数状态 (States) 分发给空闲的 Worker。
    3. 逻辑解耦：执行具体的解析逻辑 (Parsing Strategy)。
    """

    def __init__(
        self,
        netlist_path: str,
        num_workers: int = 16,
        work_dir_base: str = "/dev/shm/rose_workers",
        workspace_namespace: Optional[str] = None,
        keep_workspace: bool = False,
    ):
        """
        初始化评估器
        :param netlist_path: 网表路径 (.scs)
        :param num_workers: 并发进程数
        :param keep_workspace: cleanup 后保留本次临时文件，默认回收
        """
        self.netlist_path = netlist_path
        self.num_workers = num_workers
        self.work_dir_base = work_dir_base
        self.workspace_namespace = (
            workspace_namespace
            if workspace_namespace is not None
            else self._generate_workspace_namespace()
        )

        self.pool = DaemonPool(
            netlist_path=netlist_path,
            num_workers=num_workers,
            work_dir_base=self.work_dir_base,
            workspace_namespace=self.workspace_namespace,
            keep_workspace=keep_workspace,
        )
        self.workspace_root = self.pool.workspace_root
        logger.info(
            "Initializing GenericEvaluator with %s workers in workspace %s...",
            num_workers,
            self.workspace_root,
        )
        self.pool.start_all()

    @staticmethod
    def _generate_workspace_namespace() -> str:
        return f"eval_{os.getpid()}_{uuid.uuid4().hex[:8]}"

    def run(self, states: List[Dict[str, float]], parse_func: Callable[[str], Any]) -> List[Any]:
        """
        执行并发仿真并解析结果

        :param states: 输入参数列表。例如: [{'wp1': 10u}, {'wp1': 12u}]
        :param parse_func: 解析策略函数。
                           签名必须为: (work_dir: str) -> Any
                           该函数将获得 Worker 的工作目录路径，拥有读取该目录下所有文件的权限。
        :return: 解析后的结果列表，顺序与 states 一致。如果仿真失败或解析失败，对应项可能为 None。
        """
        if not states:
            return []

        return self.pool.evaluate_batch(states, parse_func)

    def cleanup(self) -> None:
        """停止全部进程并按 keep_workspace 策略回收本次工作目录；可重复调用。"""
        logger.info("Cleaning up resources...")
        self.pool.shutdown_all()

    def reload_workers(self) -> None:
        """(可选) 重启所有 Worker，用于长时间运行后的内存清理"""
        self.cleanup()
        self.pool.start_all()
