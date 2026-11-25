"""Workspace ownership and shutdown ordering, without starting real Spectre."""

import os
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from src.spectre_interactive.generic_evaluator import GenericEvaluator
from src.spectre_interactive.spectre_daemon import SpectreDaemon


class FileDaemon:
    def __init__(self, worker_id, netlist_path, work_dir_base):
        self.worker_id = worker_id
        self.work_dir = os.path.join(work_dir_base, f"worker_{worker_id}")
        self.active = False

    def start(self):
        Path(self.work_dir).mkdir(exist_ok=True)
        (Path(self.work_dir) / "output.raw").write_text("waveform")
        self.active = True

    def run_step(self, state):
        return True

    def stop(self):
        if self.active and not Path(self.work_dir).exists():
            raise RuntimeError("Workspace removed before worker exit")
        self.active = False


class WorkspaceLifecycleTest(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        self.base = contexts.enter_context(tempfile.TemporaryDirectory())
        contexts.enter_context(patch("src.spectre_interactive.daemon_pool.SpectreDaemon", FileDaemon))

    def evaluator(self, **kwargs):
        return GenericEvaluator("dummy.scs", num_workers=2, work_dir_base=self.base, **kwargs)

    def test_cleanup_stops_workers_then_removes_only_its_workspace(self):
        history = Path(self.base) / "historical"
        history.mkdir()
        (history / "record").write_text("keep")
        first = self.evaluator()
        second = self.evaluator()
        self.addCleanup(second.cleanup)
        values = first.run([{}], lambda work_dir: (Path(work_dir) / "output.raw").read_text())
        self.assertEqual(values, ["waveform"])
        first.cleanup()
        first.cleanup()
        self.assertFalse(Path(first.workspace_root).exists())
        self.assertTrue(Path(second.workspace_root).is_dir())
        self.assertEqual((history / "record").read_text(), "keep")
        self.assertTrue(all(not worker.active for worker in first.pool.workers))
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            first.run([{}], lambda _: None)

    def test_keep_workspace_and_reload(self):
        for keep in (False, True):
            with self.subTest(keep=keep):
                evaluator = self.evaluator(keep_workspace=keep)
                evaluator.reload_workers()
                self.assertEqual(evaluator.run([{}], lambda _: 1), [1])
                evaluator.cleanup()
                evaluator.cleanup()
                self.assertEqual(Path(evaluator.workspace_root).is_dir(), keep)

    def test_existing_namespace_is_not_overwritten(self):
        first = self.evaluator(workspace_namespace="shared")
        self.addCleanup(first.cleanup)
        with self.assertRaises(FileExistsError):
            self.evaluator(workspace_namespace="shared")
        self.assertEqual(first.run([{}], lambda _: 1), [1])

    def test_namespace_cannot_escape_base_or_name_base(self):
        for namespace in ("", ".", "..", "../other", "/tmp/other", "a/b"):
            with self.subTest(namespace=namespace), self.assertRaises(ValueError):
                self.evaluator(workspace_namespace=namespace)

    def test_symlink_namespace_is_not_followed(self):
        target = Path(self.base) / "target"
        target.mkdir()
        link = Path(self.base) / "link"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(FileExistsError):
            self.evaluator(workspace_namespace="link")
        self.assertTrue(target.is_dir())

    def test_replaced_owned_directory_is_not_removed(self):
        evaluator = self.evaluator()
        root = Path(evaluator.workspace_root)
        saved = root.with_name(root.name + "_saved")
        root.rename(saved)
        root.symlink_to(saved, target_is_directory=True)
        # Workers still stop while cleanup refuses to follow the replaced root.
        with self.assertRaisesRegex(RuntimeError, "ownership changed"):
            evaluator.cleanup()
        self.assertTrue(root.is_symlink())
        self.assertTrue(saved.is_dir())

    def test_start_failure_waits_for_other_starts_before_cleanup(self):
        ready = threading.Event()

        class PartialStartDaemon(FileDaemon):
            def start(self):
                super().start()
                if self.worker_id == 0:
                    ready.set()
                    raise RuntimeError("startup failed")
                self.active = False
                if not ready.wait(timeout=2):
                    raise RuntimeError("Other worker did not start")
                time.sleep(0.05)
                self.active = True

        with patch("src.spectre_interactive.daemon_pool.SpectreDaemon", PartialStartDaemon):
            for keep in (False, True):
                namespace = f"failure_{keep}"
                with self.assertRaisesRegex(RuntimeError, "Failed to start Spectre worker"):
                    self.evaluator(workspace_namespace=namespace, keep_workspace=keep)
                self.assertEqual((Path(self.base) / namespace).exists(), keep)

    def test_stop_failure_attempts_all_workers_and_preserves_workspace_for_retry(self):
        evaluator = self.evaluator()
        first, second = evaluator.pool.workers
        with patch.object(first, "stop", side_effect=RuntimeError("stop failed")):
            with self.assertRaisesRegex(RuntimeError, "workspace retained"):
                evaluator.cleanup()
        self.assertTrue(first.active)
        self.assertFalse(second.active)
        self.assertTrue(Path(evaluator.workspace_root).is_dir())
        with self.assertRaisesRegex(RuntimeError, "retry shutdown_all"):
            evaluator.pool.start_all()
        evaluator.cleanup()
        self.assertFalse(Path(evaluator.workspace_root).exists())

    def test_directory_removal_failure_is_reported_and_retryable(self):
        evaluator = self.evaluator()
        with patch("src.spectre_interactive.daemon_pool.shutil.rmtree", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                evaluator.cleanup()
        self.assertTrue(Path(evaluator.workspace_root).exists())
        self.assertTrue(all(not worker.active for worker in evaluator.pool.workers))
        evaluator.cleanup()
        self.assertFalse(Path(evaluator.workspace_root).exists())

    def test_cleanup_waits_for_parser(self):
        evaluator = self.evaluator()
        parsing = threading.Event()
        release = threading.Event()
        cleanup_requested = threading.Event()

        def parse(work_dir):
            parsing.set()
            if not release.wait(timeout=2):
                raise RuntimeError("Parser not released")
            return (Path(work_dir) / "output.raw").read_text()

        def cleanup():
            cleanup_requested.set()
            evaluator.cleanup()

        with ThreadPoolExecutor(max_workers=2) as executor:
            evaluation = executor.submit(evaluator.run, [{}], parse)
            self.assertTrue(parsing.wait(timeout=2))
            closing = executor.submit(cleanup)
            self.assertTrue(cleanup_requested.wait(timeout=2))
            try:
                self.assertTrue(Path(evaluator.workspace_root).is_dir())
                self.assertFalse(closing.done())
            finally:
                release.set()
            self.assertEqual(evaluation.result(timeout=2), ["waveform"])
            closing.result(timeout=2)
        self.assertFalse(Path(evaluator.workspace_root).exists())


class ProcessExitTest(unittest.TestCase):
    def test_real_child_is_reaped_before_stop_returns(self):
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        daemon = SpectreDaemon(0, "dummy.scs")
        daemon.process = process
        try:
            daemon._discard_process()
            self.assertIsNotNone(process.returncode)
            self.assertIsNone(daemon.process)
            self.assertTrue(process.stdin.closed)
            self.assertTrue(process.stdout.closed)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=2)

    def test_graceful_timeout_kills_and_waits_before_releasing_handle(self):
        daemon = SpectreDaemon(0, "dummy.scs")
        process = Mock()
        process.poll.return_value = None
        process.stdin.closed = False
        process.wait.side_effect = [subprocess.TimeoutExpired("spectre", 2), 0]
        daemon.process = process
        daemon.stop()
        process.kill.assert_called_once()
        self.assertEqual(process.wait.call_count, 2)
        self.assertIsNone(daemon.process)
        process.stdout.close.assert_called_once()

    def test_failed_kill_wait_retains_handle_for_retry(self):
        daemon = SpectreDaemon(0, "dummy.scs")
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("spectre", 2)
        daemon.process = process
        with self.assertRaises(subprocess.TimeoutExpired):
            daemon._discard_process()
        self.assertIs(daemon.process, process)
        process.stdout.close.assert_not_called()
        process.wait.side_effect = None
        process.wait.return_value = 0
        daemon._discard_process()
        self.assertIsNone(daemon.process)


if __name__ == "__main__":
    unittest.main()
