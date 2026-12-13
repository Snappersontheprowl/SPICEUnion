import concurrent.futures
import os
import queue
import shutil
import stat
import threading
import uuid
from typing import Any, Dict, List, Optional

from .spectre_daemon import SpectreDaemon
from .resources import validate_workers, ResourceLimitError


class DaemonPool:
    """
    [重构版] Spectre 守护进程池

    改进点：
    1. 引入 queue.Queue 实现 Worker 的动态抢占式调度。
    2. 解决了 len(states) > num_workers 时的线程竞争死锁/冲突问题。
    3. 消除了静态 Round-Robin 分配导致的队头阻塞 (Head-of-Line Blocking)。
    """

    def __init__(
        self,
        netlist_path: str,
        num_workers: int = 16,
        work_dir_base: str = "/dev/shm/rose_workers",
        workspace_namespace: Optional[str] = None,
        keep_workspace: bool = False,
    ):
        self.num_workers = validate_workers(num_workers)
        self.workers: List[SpectreDaemon] = []
        if isinstance(num_workers, bool) or not isinstance(num_workers, int) or num_workers < 1:
            raise ValueError("num_workers must be a positive integer")
        if not isinstance(keep_workspace, bool):
            raise ValueError("keep_workspace must be a boolean")
        self.keep_workspace = keep_workspace
        self.work_dir_base = os.path.realpath(work_dir_base)
        self.workspace_namespace = (
            workspace_namespace
            if workspace_namespace is not None
            else self._generate_workspace_namespace()
        )
        if (not isinstance(self.workspace_namespace, str) or not self.workspace_namespace
                or self.workspace_namespace in (".", "..")
                or os.path.basename(self.workspace_namespace) != self.workspace_namespace):
            raise ValueError("workspace_namespace must be a single directory name")
        self.workspace_root = os.path.join(self.work_dir_base, self.workspace_namespace)
        self._workspace_identity = None
        self._lifecycle_lock = threading.RLock()
        self._started = False
        self._shutdown_failed = False
        self.free_workers = queue.Queue()

        for i in range(num_workers):
            daemon = SpectreDaemon(
                worker_id=i,
                netlist_path=netlist_path,
                work_dir_base=self.workspace_root,
            )
            self.workers.append(daemon)
            self.free_workers.put(daemon)

    @staticmethod
    def _generate_workspace_namespace() -> str:
        return f"pool_{os.getpid()}_{uuid.uuid4().hex[:8]}"

    def start_all(self) -> None:
        """并行启动所有守护进程 (预热)"""
        with self._lifecycle_lock:
            if self._started:
                raise RuntimeError("Workers are already started; stop them before reloading")
            if self._shutdown_failed:
                raise RuntimeError("Worker shutdown failed; retry shutdown_all before starting workers")
            if self._workspace_identity is None:
                os.makedirs(self.work_dir_base, exist_ok=True)
                # Refuse existing namespaces, including symlinks and historical results.
                os.mkdir(self.workspace_root)
                info = os.lstat(self.workspace_root)
                self._workspace_identity = (info.st_dev, info.st_ino)
            self._assert_owned_workspace()
            print(f"Initializing {self.num_workers} workers in parallel...")
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=self.num_workers) as executor:
                    future_to_worker = {executor.submit(worker.start): worker for worker in self.workers}
                    for future in concurrent.futures.as_completed(future_to_worker):
                        worker = future_to_worker[future]
                        try:
                            future.result()
                        except Exception as exc:
                            if isinstance(exc, ResourceLimitError):
                                raise
                            raise RuntimeError(
                                f"Failed to start Spectre worker {worker.worker_id} "
                                f"in workspace {worker.work_dir}"
                            ) from exc
            except BaseException:
                # Wait for all startup tasks to finish before stopping/removing anything.
                self.shutdown_all()
                raise
            self._started = True
            print("All workers initialized.")

    def _assert_owned_workspace(self) -> None:
        info = os.lstat(self.workspace_root)
        if (not stat.S_ISDIR(info.st_mode)
                or (info.st_dev, info.st_ino) != self._workspace_identity):
            raise RuntimeError(f"Workspace ownership changed: {self.workspace_root}")

    def shutdown_all(self) -> None:
        """全部进程退出后，回收本 pool 独占创建的目录；停止失败时保留目录。"""
        with self._lifecycle_lock:
            self._started = False
            errors = []
            for worker in self.workers:
                try:
                    worker.stop()
                except Exception as exc:
                    errors.append((worker.worker_id, exc))
            if errors:
                self._shutdown_failed = True
                raise RuntimeError(
                    f"Failed to stop Spectre workers {[worker_id for worker_id, _ in errors]}; "
                    f"workspace retained at {self.workspace_root}"
                ) from errors[0][1]
            self._shutdown_failed = False
            if self._workspace_identity is not None:
                self._assert_owned_workspace()
                if not self.keep_workspace:
                    shutil.rmtree(self.workspace_root)
                    self._workspace_identity = None

    def evaluate_batch(self, states: List[Dict[str, float]], eval_func) -> List[Any]:
        # cleanup/reload cannot remove files while a parser is still using them.
        with self._lifecycle_lock:
            if not self._started:
                raise RuntimeError("Workers are stopped; call start_all before submitting states")
            return self._evaluate_batch(states, eval_func)

    def _evaluate_batch(self, states: List[Dict[str, float]], eval_func) -> List[Any]:
        """
        批量评估入口 (动态调度版)

        :param states: 参数列表 [{'wp1':...}, {'wp1':...}]
        :param eval_func: 回调函数，接受 (worker_output_dir) 返回 specs
        :return: 结果列表，顺序严格对应 input states
        """
        results = [None] * len(states)

        def dynamic_task_wrapper(state: Dict[str, float]):
            worker = self.free_workers.get()
            try:
                return self._worker_task(worker, state, eval_func)
            finally:
                self.free_workers.put(worker)

        with concurrent.futures.ThreadPoolExecutor(max_workers=self.num_workers) as executor:
            future_to_idx = {}
            for idx, state in enumerate(states):
                future = executor.submit(dynamic_task_wrapper, state)
                future_to_idx[future] = idx

            for future in concurrent.futures.as_completed(future_to_idx):
                idx = future_to_idx[future]
                try:
                    results[idx] = future.result()
                except Exception as exc:
                    print(f"Task {idx} failed: {exc}")
                    results[idx] = None

        return results

    def _worker_task(self, worker: SpectreDaemon, state: Dict[str, float], eval_func):
        """
        单个任务的执行逻辑
        (注: 用户已确认不需要处理脏状态残留，故此处直接执行)
        """
        success = worker.run_step(state)
        if success:
            return eval_func(worker.work_dir)
        return None
