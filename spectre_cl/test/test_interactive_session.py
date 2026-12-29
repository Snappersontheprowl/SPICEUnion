"""Protocol, precision, failure and lifecycle tests without Spectre or materials."""

import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from spectre_interactive.session import InteractiveSession


FAKE = r'''
import re, sys
print("Entering Skill interactive front end", flush=True)
for line in sys.stdin:
    if "sclQuit" in line:
        break
    if "sclRun" in line and FAIL:
        print("*Error* deliberate solver failure", flush=True)
        continue
    match = re.search(r'\(printf "([^"]+)"', line)
    if match:
        print(match[1].replace("\\n", "").replace("%L", "t"), flush=True)
'''


class InteractiveSessionTest(unittest.TestCase):
    def test_executable_precedence(self):
        with mock.patch.dict("os.environ", {"SPICEUNION_SPECTRE": "/opt/tools/spectre"}):
            self.assertEqual(InteractiveSession("in", "out").executable, "/opt/tools/spectre")
            session = InteractiveSession("in", "out", executable="custom-spectre")
            self.assertEqual(session.executable, "custom-spectre")
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(InteractiveSession("in", "out").executable, "spectre")

    def fake_process(self, fail=False, program=FAKE):
        real_popen = subprocess.Popen

        def launch(command, **kwargs):
            return real_popen([sys.executable, '-u', '-c', program.replace('FAIL', repr(fail))], **kwargs)
        return mock.patch('spectre_interactive.runtime.process.subprocess.Popen', side_effect=launch)

    def test_same_pid_multiple_states_explicit_close(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process():
            root = Path(directory)
            deck = root/'input.scs'
            deck.write_text('simulator lang=spectre\n')
            with InteractiveSession(deck, root/'session', timeout=2) as session:
                process, pid = session.process, session.pid
                session.run({'w': 1.2345678901234567e-6})
                session.run({'w': 2e-6})
                session.set_parameters({'w': 1e-6}, attributes=[('instance', 'X.M', 'w', 1e-6)])
                self.assertEqual(session.pid, pid)
                self.assertIsNone(process.poll())
                with self.assertRaisesRegex(RuntimeError, 'already started'):
                    session.start()
            self.assertIsNotNone(process.poll())
            self.assertIsNone(session.pid)
            with self.assertRaisesRegex(RuntimeError, 'not running'):
                session.run({})

    def test_parameter_precision_and_injection_rejection(self):
        value = 1.2345678901234567e-6
        command = InteractiveSession._updates({'width': value, 'z': 0.})
        self.assertIn(format(value, '.17e'), command)
        self.assertIn('6.50000000000000000e+09', InteractiveSession._attribute_updates(
            [('model', 'X.mm', 'noic', 6.5e9)]))
        for params in ({'x") (sclQuit) ("': 1.}, {'x': True}, {'x': math.nan}, {'x': math.inf}, {'x': '1'}):
            with self.assertRaises(ValueError):
                InteractiveSession._updates(params)

    def test_solver_error_closes_session_without_restart(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process(fail=True):
            root = Path(directory)
            deck = root/'input.scs'
            deck.write_text('simulator lang=spectre\n')
            session = InteractiveSession(deck, root/'session', timeout=2).start()
            process = session.process
            with self.assertRaisesRegex(RuntimeError, 'deliberate solver failure'):
                session.run({})
            self.assertIsNone(session.pid)
            self.assertIsNotNone(process.poll())

    def test_broken_pipe_preserves_cause_and_releases_slot(self):
        # Close the child's read end before acknowledging startup, keeping
        # the process alive to exercise the poll/write race deterministically.
        program = r"""
import os, re, sys, time
print("Entering Skill interactive front end", flush=True)
marker = re.search(r"SU_[a-f0-9]+_READY", sys.stdin.readline()).group()
os.close(0)
print(marker, flush=True)
time.sleep(10)
"""
        with tempfile.TemporaryDirectory() as directory, self.fake_process(program=program):
            root = Path(directory)
            deck = root/'input.scs'
            deck.touch()
            session = InteractiveSession(deck, root/'session', timeout=2).start()
            process = session.process
            with self.assertRaisesRegex(RuntimeError, f'write failed.*pid={process.pid}.*sequence=1') as error:
                session.run({})
            self.assertIsInstance(error.exception.__cause__, BrokenPipeError)
            self.assertIn('transcript.log', str(error.exception))
            self.assertIsNotNone(process.poll())
            self.assertFalse(session._reader.is_alive())
            self.assertIsNone(session._slot.stream)
            session.close()

    def test_exited_child_and_failed_final_flush_release_slot(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process():
            root = Path(directory)
            deck = root/'input.scs'
            deck.touch()
            session = InteractiveSession(deck, root/'session', timeout=2).start()
            process = session.process
            process.kill()
            code = process.wait(timeout=2)
            process.stdin.close()
            process.stdin = mock.Mock()
            process.stdin.close.side_effect = BrokenPipeError()
            with self.assertRaisesRegex(RuntimeError, f'pid={process.pid}, returncode={code}, sequence=1'):
                session.run({})
            self.assertTrue(process.stdout.closed)
            self.assertIsNone(session._slot.stream)
            self.assertIsNone(session.pid)

    def test_transcript_failure_is_not_reported_as_child_exit(self):
        from spectre_interactive.runtime.process import stream_output
        session = InteractiveSession('/unused', '/unused')
        log = mock.Mock()
        log.write.side_effect = OSError('disk full')
        stream_output(mock.Mock(stdout=['ready']), log, session._events)
        with self.assertRaisesRegex(RuntimeError, 'output reader failed.*disk full') as error:
            session._wait('ready')
        self.assertIs(error.exception.__cause__, log.write.side_effect)

    def test_wait_has_a_real_wall_clock_timeout(self):
        session = InteractiveSession('/unused', '/unused', timeout=.02)
        with self.assertRaises(TimeoutError):
            session._wait('never emitted')

    def test_warning_and_process_exit_are_not_success(self):
        session = InteractiveSession('/unused', '/unused')
        session._events.put('WARNING (SPECTRE-1): rejected\n')
        with self.assertRaises(RuntimeError):
            session._wait('done')
        session._events.put(None)
        with self.assertRaises(RuntimeError):
            session._wait('done')

    def test_nil_analysis_result_closes_session(self):
        real_popen = subprocess.Popen
        def launch(command, **kwargs):
            return real_popen([sys.executable, '-u', '-c', FAKE.replace('FAIL', 'False').replace(
                '.replace("%L", "t")', '.replace("%L", "nil")')], **kwargs)
        with tempfile.TemporaryDirectory() as directory, mock.patch(
                'spectre_interactive.runtime.process.subprocess.Popen', side_effect=launch):
            root = Path(directory)
            deck = root/'input.scs'
            deck.write_text('simulator lang=spectre\n')
            session = InteractiveSession(deck, root/'session', timeout=2).start()
            process = session.process
            with self.assertRaisesRegex(RuntimeError, 'returned failure'):
                session.run({})
            self.assertIsNotNone(process.poll())
            self.assertIsNone(session.pid)

    def test_explicit_warning_record_policy_keeps_data_but_not_errors(self):
        session = InteractiveSession('/unused', '/unused', warning_policy='record')
        session._events.put('WARNING (SPECTRE-17192): numerical warning\n')
        session._events.put('done t\n')
        self.assertEqual(session._wait('done'), 'done t')
        self.assertEqual(session.warnings, [{'request_sequence': 0,
            'message': 'WARNING (SPECTRE-17192): numerical warning'}])
        session._events.put('ERROR (SPECTRE-1): incomplete result\n')
        with self.assertRaises(RuntimeError):
            session._wait('done')
        with self.assertRaises(ValueError):
            InteractiveSession('/unused', '/unused', warning_policy='ignore')

    def test_echoed_command_does_not_count_as_completion(self):
        session = InteractiveSession('/unused', '/unused')
        session._events.put('(printf "done %L" t)\n')
        session._events.put('> done nil\n')
        self.assertEqual(session._wait('done'), 'done nil')
        session._events.put('> > done t\n')
        self.assertEqual(session._wait('done'), 'done t')

    def test_attribute_targets_are_guarded_and_commands_are_bounded(self):
        session = InteractiveSession('/unused', '/unused')
        attrs = [('model', f'X.m{i}', 'vth0', .4) for i in range(200)]
        commands = session._attribute_updates(attrs)
        self.assertGreater(len(commands), 16000)
        self.assertTrue(all(len(line) < 512 for line in commands.splitlines()))
        for attrs in ([('subckt', 'X.m', 'w', 1.)], [('model', 'X.m")', 'w', 1.)],
                      [('model', 'X.m', 'w', float('nan'))]):
            with self.assertRaises(ValueError):
                session._attribute_updates(attrs)

    def test_analysis_selection_is_ordered_guarded_and_not_run_all(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process():
            root = Path(directory)
            deck = root/'input.scs'
            deck.write_text('simulator lang=spectre\n')
            with InteractiveSession(deck, root/'session', timeout=2) as session:
                with mock.patch.object(session.process.stdin, 'write', wraps=session.process.stdin.write) as write:
                    session.run({}, analyses=('supply', 'op', 'globals'))
                command = write.call_args[0][0]
                self.assertNotIn('(sclRun "all")', command)
                self.assertLess(command.index('"supply"'), command.index('"op"'))
                self.assertLess(command.index('"op"'), command.index('"globals"'))
                self.assertEqual(command.count('(sclRunAnalysis '), 3)
                self.assertIn('(unless (and (sclGetAnalysis "op")', command)
                self.assertIn('(error "Analysis failed: op")', command)
                self.assertTrue(all(len(line) < 512 for line in command.splitlines()))
                for names in ((), 'op', ('op', 'op'), ('op") (sclQuit)',), (True,)):
                    with self.assertRaises(ValueError):
                        session.run({}, analyses=names)

    def test_selected_analysis_error_closes_session(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process(fail=True):
            root = Path(directory)
            deck = root/'input.scs'
            deck.write_text('simulator lang=spectre\n')
            session = InteractiveSession(deck, root/'session', timeout=2).start()
            process = session.process
            with self.assertRaisesRegex(RuntimeError, 'deliberate solver failure'):
                session.run({}, analyses=('op', 'globals'))
            self.assertIsNotNone(process.poll())
            self.assertIsNone(session.pid)


    def test_sessions_isolate_raw_and_keep_partial_outputs_until_explicit_clear(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process():
            root = Path(directory)
            deck = root/'input.scs'
            deck.touch()
            with InteractiveSession(deck, root/'a') as a, InteractiveSession(deck, root/'b') as b:
                self.assertNotEqual(a.pid, b.pid)
                raw = a.output/'raw'
                other = b.output/'raw'
                (other/'keep').touch()
                (raw/'link').symlink_to(other)
                (raw/'stale').mkdir()
                a.run({}, analyses=('op',))
                self.assertTrue((raw/'stale').exists())
                a.run({}, clear_raw=True)
                self.assertFalse(list(raw.iterdir()))
                raw.rename(root/'original')
                raw.symlink_to(other)
                with self.assertRaisesRegex(RuntimeError, 'replaced'):
                    a.run({}, clear_raw=True)
            self.assertTrue((other/'keep').is_file())

    def test_unexpected_exit_releases_slot_before_another_dispatch(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process():
            root = Path(directory)
            with InteractiveSession(root/'input.scs', root/'a') as session:
                session.process.kill()
                session.process.wait(timeout=3)
                with self.assertRaisesRegex(RuntimeError, 'not running'):
                    session.run({})
                self.assertIsNone(session.pid)
                self.assertIsNone(session._slot.stream)

    def test_shutdown_error_preserves_original_failure_and_allows_retry(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process(fail=True):
            root = Path(directory)
            with InteractiveSession(root/'input.scs', root/'a') as session:
                with mock.patch('spectre_interactive.runtime.process.shutdown',
                                side_effect=OSError('wait failed')), self.assertLogs(level='ERROR') as logs:
                    with self.assertRaisesRegex(RuntimeError, 'deliberate solver failure'):
                        session.run({})
                self.assertIn('wait failed', str(logs.output))
                self.assertIsNotNone(session._slot.stream)
                with self.assertRaisesRegex(RuntimeError, 'not running'):
                    session.run({})
                session.close()
                self.assertIsNone(session._slot.stream)

    def test_recorded_warning_and_error_before_completion(self):
        with tempfile.TemporaryDirectory() as directory, self.fake_process():
            root = Path(directory)
            with InteractiveSession(root/'input.scs', root/'a', warning_policy='record') as session:
                session._events.put('WARNING (SPECTRE-1): example')
                session.run({})
                self.assertEqual(session.warnings[0]['request_sequence'], 1)
                session._events.put('Error found by spectre.')
                with self.assertRaisesRegex(RuntimeError, 'Error found by spectre'):
                    session.run({})
                self.assertIsNone(session.pid)


if __name__ == '__main__':
    unittest.main()
