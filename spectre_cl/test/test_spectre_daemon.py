import os
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.spectre_interactive import daemon_pool
from src.spectre_interactive.generic_evaluator import GenericEvaluator
from src.spectre_interactive.spectre_daemon import SpectreDaemon


class CollisionAwareFakeDaemon:
    barrier: threading.Barrier | None = None
    active_dirs: set[str] = set()
    seen_dirs: list[str] = []
    lock = threading.Lock()

    @classmethod
    def reset(cls, participants: int) -> None:
        cls.barrier = threading.Barrier(participants)
        cls.active_dirs = set()
        cls.seen_dirs = []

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
        if self.barrier is None:
            raise RuntimeError("Barrier was not initialized for CollisionAwareFakeDaemon.")

        self.barrier.wait(timeout=2)
        with self.lock:
            if self.work_dir in self.active_dirs:
                raise RuntimeError(f"workspace collision detected: {self.work_dir}")
            self.active_dirs.add(self.work_dir)
            self.seen_dirs.append(self.work_dir)

        time.sleep(0.05)

        with self.lock:
            self.active_dirs.discard(self.work_dir)

        self.is_active = True

    def stop(self) -> None:
        self.is_active = False


class StartFailureFakeDaemon:
    def __init__(
        self,
        worker_id: int,
        netlist_path: str,
        work_dir_base: str = "/dev/shm/rose_workers",
    ):
        self.worker_id = worker_id
        self.netlist_path = netlist_path
        self.work_dir = os.path.join(work_dir_base, f"worker_{worker_id}")

    def start(self) -> None:
        raise RuntimeError("boom")

    def stop(self) -> None:
        return None


class GenericEvaluatorConcurrencyTest(unittest.TestCase):
    def setUp(self) -> None:
        self._original_daemon_cls = daemon_pool.SpectreDaemon

    def tearDown(self) -> None:
        daemon_pool.SpectreDaemon = self._original_daemon_cls

    def test_concurrent_evaluators_use_isolated_workspaces(self) -> None:
        daemon_pool.SpectreDaemon = CollisionAwareFakeDaemon
        CollisionAwareFakeDaemon.reset(participants=2)

        evaluators: list[GenericEvaluator] = []
        lock = threading.Lock()

        def build_evaluator() -> str:
            evaluator = GenericEvaluator(netlist_path="dummy.scs", num_workers=1)
            with lock:
                evaluators.append(evaluator)
            return evaluator.pool.workers[0].work_dir

        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(build_evaluator) for _ in range(2)]
                work_dirs = [future.result() for future in futures]
        finally:
            for evaluator in evaluators:
                evaluator.cleanup()

        self.assertEqual(len(work_dirs), 2)
        self.assertEqual(len(set(work_dirs)), 2)
        self.assertEqual(len(set(CollisionAwareFakeDaemon.seen_dirs)), 2)

    def test_start_all_surfaces_worker_start_failure(self) -> None:
        daemon_pool.SpectreDaemon = StartFailureFakeDaemon

        with self.assertRaisesRegex(RuntimeError, "Failed to start Spectre worker 0"):
            GenericEvaluator(netlist_path="dummy.scs", num_workers=1)


class SpectreDaemonRunFailureTest(unittest.TestCase):
    def test_explicit_spectre_error_fails_without_waiting_for_completion(self) -> None:
        for diagnostic in (
            "Error found by spectre.\n",
            "    ERROR (CMI-2942): device dimensions outside model range\n",
            "FATAL (SPECTRE-18): fatal run failure\n",
        ):
            with self.subTest(diagnostic=diagnostic):
                daemon = SpectreDaemon(0, "dummy.scs")
                process = Mock()
                process.poll.return_value = None
                process.stdout.readline.side_effect = [diagnostic, AssertionError("Waited past fatal diagnostic")]
                daemon.process = process
                daemon.is_active = True

                self.assertFalse(daemon.run_step({"width": 12e-6}))

                self.assertEqual(process.stdout.readline.call_count, 1)
                process.kill.assert_called_once()
                self.assertIsNone(daemon.process)
                self.assertFalse(daemon.is_active)

    def test_warning_does_not_reject_a_successful_run(self) -> None:
        daemon = SpectreDaemon(0, "dummy.scs")
        process = Mock()
        process.poll.return_value = None
        process.stdout.readline.side_effect = [
            "WARNING (SFE-2946): parameter scope warning\n",
            "Peak resident memory used = 195 Mbytes.\n",
            "t\n",
        ]
        daemon.process = process
        daemon.is_active = True

        self.assertTrue(daemon.run_step({}))
        process.kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
