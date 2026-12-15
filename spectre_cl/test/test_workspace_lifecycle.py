"""Workspace ownership and shutdown ordering, without starting real Spectre."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.spectre_interactive.session import InteractiveSession


class WorkspaceLifecycleTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.deck = self.root / 'input.scs'
        self.deck.write_text('simulator lang=spectre')

    def test_existing_workspace_and_dangling_link_are_rejected(self):
        link = self.root/'link'
        link.symlink_to(self.root/'missing')
        for target in (link, self.root):
            with self.assertRaises(FileExistsError):
                InteractiveSession(self.deck, target).start()
        self.assertFalse((self.root/'missing').exists())
        self.assertEqual(self.deck.read_text(), 'simulator lang=spectre')

    def test_launch_failure_releases_slot_and_preserves_evidence(self):
        session = InteractiveSession(self.deck, self.root/'session')
        with patch('src.spectre_interactive.runtime.process.subprocess.Popen',
                   side_effect=OSError('launch failed')) as launch:
            with self.assertRaisesRegex(OSError, 'launch failed'):
                session.start()
        self.assertEqual(launch.call_args.kwargs['cwd'], session.output)
        command = launch.call_args.args[0]
        self.assertEqual(command[1], self.deck.name)
        self.assertIn('-I'+str(self.deck.parent), command)
        self.assertEqual((session.output/self.deck.name).resolve(), self.deck)
        self.assertIsNone(session._slot.stream)
        self.assertIsNone(session._log)
        self.assertTrue((session.output/'transcript.log').is_file())


class ProcessExitTest(unittest.TestCase):
    def test_real_child_is_reaped_before_stop_returns(self):
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        session = InteractiveSession("dummy.scs", "unused")
        session.process = process
        try:
            session.close()
            self.assertIsNotNone(process.returncode)
            self.assertIsNone(session.process)
            self.assertTrue(process.stdin.closed)
            self.assertTrue(process.stdout.closed)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=2)

    def test_graceful_timeout_kills_and_waits_before_releasing_handle(self):
        session = InteractiveSession("dummy.scs", "unused")
        process = Mock()
        process.poll.return_value = None
        process.stdin.closed = False
        process.wait.side_effect = [subprocess.TimeoutExpired("spectre", 2), 0]
        session.process = process
        session.close()
        process.kill.assert_called_once()
        self.assertEqual(process.wait.call_count, 2)
        self.assertIsNone(session.process)
        process.stdout.close.assert_called_once()

    def test_failed_kill_wait_retains_handle_for_retry(self):
        session = InteractiveSession("dummy.scs", "unused")
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("spectre", 2)
        session.process = process
        with self.assertRaises(subprocess.TimeoutExpired):
            session.close()
        self.assertIs(session.process, process)
        process.stdout.close.assert_not_called()
        process.wait.side_effect = None
        process.wait.return_value = 0
        session.close()
        self.assertIsNone(session.process)


if __name__ == "__main__":
    unittest.main()
