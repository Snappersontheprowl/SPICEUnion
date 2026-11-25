import inspect
import os
import sys
import tempfile
import unittest


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.spectre_interactive import daemon_pool
from src.spectre_interactive import generic_evaluator
from src.spectre_interactive.generic_evaluator import GenericEvaluator


class FakeDaemon:
    started_work_dirs: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.started_work_dirs = []

    def __init__(
        self,
        worker_id: int,
        netlist_path: str,
        work_dir_base: str = "/dev/shm/rose_workers",
    ):
        self.worker_id = worker_id
        self.netlist_path = netlist_path
        self.work_dir = os.path.join(work_dir_base, f"worker_{worker_id}")
        self.is_active = False

    def start(self) -> None:
        self.started_work_dirs.append(self.work_dir)
        self.is_active = True

    def stop(self) -> None:
        self.is_active = False


class FakePool:
    last_init_kwargs: dict[str, object] | None = None

    def __init__(
        self,
        netlist_path: str,
        num_workers: int = 16,
        work_dir_base: str = "/dev/shm/rose_workers",
        workspace_namespace: str | None = None,
        keep_workspace: bool = False,
    ):
        FakePool.last_init_kwargs = {
            "netlist_path": netlist_path,
            "num_workers": num_workers,
            "work_dir_base": work_dir_base,
            "workspace_namespace": workspace_namespace,
            "keep_workspace": keep_workspace,
        }
        self.num_workers = num_workers
        self.workspace_root = os.path.join(work_dir_base, workspace_namespace)
        self.started = False
        self.shutdown = False
        self.evaluate_calls: list[tuple[list[dict[str, float]], object]] = []

    def start_all(self) -> None:
        self.started = True

    def shutdown_all(self) -> None:
        self.shutdown = True

    def evaluate_batch(self, states, parse_func):
        self.evaluate_calls.append((states, parse_func))
        return [{"status": "ok"} for _ in states]


class YieldOptContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self._original_daemon_cls = daemon_pool.SpectreDaemon
        self._original_pool_cls = generic_evaluator.DaemonPool
        FakeDaemon.reset()
        FakePool.last_init_kwargs = None

    def tearDown(self) -> None:
        daemon_pool.SpectreDaemon = self._original_daemon_cls
        generic_evaluator.DaemonPool = self._original_pool_cls

    def test_expected_symbols_remain_importable_for_yield_opt(self) -> None:
        self.assertTrue(callable(GenericEvaluator))
        init_params = list(inspect.signature(GenericEvaluator.__init__).parameters)
        self.assertIn("netlist_path", init_params)
        self.assertIn("num_workers", init_params)
        self.assertIn("workspace_namespace", init_params)

    def test_generic_evaluator_accepts_workspace_namespace(self) -> None:
        generic_evaluator.DaemonPool = FakePool

        evaluator = GenericEvaluator(
            netlist_path="dummy.scs",
            num_workers=3,
            workspace_namespace="yield-opt-run-7",
        )
        self.addCleanup(evaluator.cleanup)

        self.assertIsNotNone(FakePool.last_init_kwargs)
        self.assertEqual(FakePool.last_init_kwargs["netlist_path"], "dummy.scs")
        self.assertEqual(FakePool.last_init_kwargs["num_workers"], 3)
        self.assertEqual(FakePool.last_init_kwargs["workspace_namespace"], "yield-opt-run-7")
        self.assertFalse(FakePool.last_init_kwargs["keep_workspace"])

    def test_generic_evaluator_forwards_explicit_workspace_retention(self) -> None:
        generic_evaluator.DaemonPool = FakePool
        evaluator = GenericEvaluator("dummy.scs", keep_workspace=True)
        self.addCleanup(evaluator.cleanup)
        self.assertTrue(FakePool.last_init_kwargs["keep_workspace"])

    def test_generic_evaluator_run_keeps_parse_func_contract(self) -> None:
        generic_evaluator.DaemonPool = FakePool
        evaluator = GenericEvaluator(netlist_path="dummy.scs", num_workers=2)
        self.addCleanup(evaluator.cleanup)

        states = [{"wp1": 1.0}, {"wp1": 2.0}]

        def local_parse_func(work_dir: str) -> dict[str, str]:
            return {"work_dir": work_dir}

        results = evaluator.run(states, parse_func=local_parse_func)

        self.assertEqual(results, [{"status": "ok"}, {"status": "ok"}])
        self.assertEqual(len(evaluator.pool.evaluate_calls), 1)
        forwarded_states, forwarded_parse_func = evaluator.pool.evaluate_calls[0]
        self.assertEqual(forwarded_states, states)
        self.assertIs(forwarded_parse_func, local_parse_func)

    def test_workspace_namespace_is_reflected_in_worker_directories(self) -> None:
        daemon_pool.SpectreDaemon = FakeDaemon
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        workspace_base = temporary.name

        evaluator = GenericEvaluator(
            netlist_path="dummy.scs",
            num_workers=2,
            work_dir_base=workspace_base,
            workspace_namespace="yield_opt_contract",
        )
        self.addCleanup(evaluator.cleanup)

        work_dirs = [worker.work_dir for worker in evaluator.pool.workers]

        self.assertEqual(len(work_dirs), 2)
        for work_dir in work_dirs:
            self.assertIn("/yield_opt_contract/", work_dir)
        self.assertEqual(sorted(FakeDaemon.started_work_dirs), sorted(work_dirs))


if __name__ == "__main__":
    unittest.main()
