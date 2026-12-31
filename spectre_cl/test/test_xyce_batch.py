"""Xyce file contracts and isolated solver calls without proprietary materials."""
from concurrent.futures import CancelledError, ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from spectre_interactive.results.xyce import read_measurements, read_sweeps
from spectre_interactive.resources import ProcessSlot, ResourceLimitError
from spectre_interactive.runtime.batch import run_shards
from spectre_interactive.runtime.xyce import XyceBatch, xyce_artifacts


class XyceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.deck = self.root/'divider.cir'
        self.deck.write_text('test\n')
        self.binary = self.root/'solver'
        self.binary.write_text("""#!/bin/sh
if [ "$1" = "-v" ]; then echo "Xyce Release fixture"; exit 0; fi
case "$(cat "$3")" in
  stop) echo 'stopping'; sleep 20 ;;
  bad) echo 'failed'; exit 11 ;;
  invalid) echo 'VOLTS = invalid' > result.mt0; exit 0 ;;
  empty) exit 0 ;;
  fail) echo 'Time step too small' ;;
esac
echo 'VOLTS = 0.5' > result.mt0
""")
        self.binary.chmod(0o700)

    def test_measurements(self):
        self.deck.write_text('V = 1.23e-5\nDELAY = FAILED\n')
        self.assertEqual(read_measurements(self.deck, required=['V']), {'V': 1.23e-5, 'DELAY': None})
        for key in ('DELAY', 'UNKNOWN'):
            with self.assertRaises(ValueError):
                read_measurements(self.deck, required=[key])
        for data in ('', 'A = 1\nA = 2', 'A = nan', 'A = inf', 'A', 'A = ', 'A = 1x'):
            self.deck.write_text(data)
            with self.assertRaises(ValueError):
                read_measurements(self.deck)

    def test_sweeps(self):
        end = 'End of Xyce(TM) Parameter Sweep\n'
        self.deck.write_text('Index {x} V(a)\n0 0 1\n1 1 2\n0 0 3\n'+end)
        a, b = read_sweeps(self.deck)
        self.assertEqual(a.columns, ('{x}', 'V(a)'))
        self.assertEqual(a.rows, ((0., 1.), (1., 2.)))
        self.assertEqual(b.rows, ((0., 3.),))
        for data in ('', '1 1\n'+end, '0 0\n2 0\n'+end, '0 nan\n'+end,
                     '0 0\n', '0\n'+end, '0 0\n'+end+'1 1'):
            self.deck.write_text('Index V(a)\n'+data)
            with self.assertRaises(ValueError):
                read_sweeps(self.deck)

    def test_selection_and_isolation(self):
        with patch.dict(os.environ, SPICEUNION_XYCE=str(self.binary)):
            solver = XyceBatch()
            self.assertEqual(solver.executable, self.binary)
            with self.assertRaises(FileNotFoundError):
                XyceBatch(self.root/'absent')
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda n: solver.run(self.deck, self.root/n, measurements=1), ('a', 'b')))
        self.assertNotEqual(results[0].output, results[1].output)
        for result in results:
            self.assertEqual(result.measurements[0]['VOLTS'], .5)
            meta = json.loads((result.output/'batch.json').read_text())
            self.assertEqual((meta['status'], meta['returncode']), ('completed', 0))
            self.assertEqual(meta['executable_sha256'], solver.sha256)
            self.assertGreater(meta['solve_seconds'], 0)
            self.assertGreaterEqual(meta['read_seconds'], 0)
            self.assertAlmostEqual(meta['solve_seconds'] + meta['read_seconds'], meta['elapsed_seconds'])
        with self.assertRaises(FileExistsError):
            solver.run(self.deck, self.root/'a', measurements=1)

    def test_compact_after_validation_only_for_current_shards(self):
        solver = XyceBatch(self.binary)
        def solve(i, start, stop, event):
            return solver.run(self.deck, self.root/str(i), measurements=1, cancellation=event)

        old = solve(2, 0, 1, None).output
        with xyce_artifacts('compact') as runs:
            results = run_shards(2, 2, solve, Event())
            self.assertEqual(set(runs.outputs), {r.output for r in results})
            for result in results:
                self.assertTrue((result.output/'result.mt0').is_file())
                (result.output/'result.prn').write_text('requested transient waveform')
                (result.output/'extra').write_text('caller data')
                result.measurements[0].clear()
        for result in results:
            self.assertEqual({p.name for p in result.output.iterdir()}, {'batch.json', 'result.prn', 'extra'})
            record = json.loads((result.output/'batch.json').read_text())
            self.assertEqual(record['raw_measurements'], [{'VOLTS': .5}])
            self.assertEqual(record['removed'], ['xyce.log', 'result.mt0'])
            self.assertEqual(record['status'], 'completed')
        self.assertTrue(self.deck.is_file())
        for out in (old, solve(3, 0, 1, None).output):
            self.assertTrue((out/'result.mt0').is_file())
            self.assertTrue((out/'xyce.log').is_file())
        with self.assertRaises(ValueError), xyce_artifacts('unknown'):
            self.fail()

    def test_late_failure_or_replacement_keeps_whole_request(self):
        solver = XyceBatch(self.binary)
        for case in ('validation', 'replacement'):
            with self.assertRaises(ValueError), xyce_artifacts('compact'):
                a, b = [solver.run(self.deck, self.root/(case+k), measurements=1).output for k in 'ab']
                if case == 'validation':
                    raise ValueError('invalid derived metric')
                (b/'result.mt0').write_text('changed')
            for out in a, b:
                self.assertTrue((out/'xyce.log').is_file())
                self.assertTrue((out/'result.mt0').is_file())
                self.assertNotIn('removed', json.loads((out/'batch.json').read_text()))

    def test_solver_errors_and_timeout(self):
        solver = XyceBatch(self.binary, timeout=.3)
        for case, error in (('stop', subprocess.TimeoutExpired), ('empty', ValueError),
                            ('invalid', ValueError), ('fail', RuntimeError), ('bad', RuntimeError)):
            self.deck.write_text(case)
            out = self.root/case
            with patch('spectre_interactive.resources.tempfile.gettempdir', return_value=str(self.root)), \
                    patch('spectre_interactive.resources.MAX_SPECTRE_PROCESSES', 1), xyce_artifacts('compact'):
                with self.assertRaises(error):
                    run_shards(1, 1, lambda *args: solver.run(self.deck, out, measurements=1), Event())
                # A caught error still keeps the other job's files. Its launch also proves slot release.
                self.deck.write_text('test')
                peer, = run_shards(1, 1, lambda *args: solver.run(self.deck, out/'peer', measurements=1), Event())
            self.assertTrue((peer.output/'result.mt0').exists())
            record = json.loads((out/'batch.json').read_text())
            self.assertEqual(record['status'], 'failed')
            self.assertIn(error.__name__, record['error'])
            self.assertTrue((out/'xyce.log').exists())
            if case == 'invalid':
                self.assertTrue((out/'result.mt0').is_file())
            if case == 'stop':
                self.assertLess(record['returncode'], 0)
        self.deck.write_text('test')
        with self.assertRaises(ValueError):
            solver.run(self.deck, self.root/'missing', measurements=2)

    def test_shard_limits_order_and_release(self):
        def run(i, start, stop, event):
            return list(range(start, stop))

        with patch('spectre_interactive.resources.tempfile.gettempdir', return_value=str(self.root)), \
                patch('spectre_interactive.resources.MAX_SPECTRE_PROCESSES', 2):
            slot = ProcessSlot()
            slot.acquire()
            try:
                with self.assertRaises(ValueError):
                    run_shards(1, 3, run, Event())
                with self.assertRaises(ResourceLimitError):
                    run_shards(5, 2, self.fail, Event())
                self.assertEqual(run_shards(1, 2, run, Event()), [[0]])
            finally:
                slot.release()
            self.assertEqual(run_shards(5, 2, run, Event()), [[0, 1], [2, 3, 4]])

    def test_failed_shard_terminates_running_peer(self):
        self.deck.write_text('stop')
        solver = XyceBatch(self.binary, timeout=10)
        out = self.root/'cancelled'
        def solve(i, start, stop, event):
            if i == 0:
                return solver.run(self.deck, out, measurements=1, cancellation=event)
            deadline = time.monotonic()+4
            while time.monotonic() < deadline:
                if (out/'xyce.log').exists() and 'stopping' in (out/'xyce.log').read_text():
                    raise ValueError('failed peer')
                time.sleep(.01)
            self.fail('fixture never started')

        with patch('spectre_interactive.resources.tempfile.gettempdir', return_value=str(self.root)), \
                patch('spectre_interactive.resources.MAX_SPECTRE_PROCESSES', 2):
            with self.assertRaisesRegex(ValueError, 'failed peer'), xyce_artifacts('compact'):
                run_shards(2, 2, solve, Event())
            self.assertEqual(run_shards(2, 2, lambda i, *args: i, Event()), [0, 1])
        self.assertTrue((out/'xyce.log').is_file())
        record = json.loads((out/'batch.json').read_text())
        self.assertEqual(record['status'], 'cancelled')
        self.assertLess(record['returncode'], 0)
        with self.assertRaises(ProcessLookupError):
            os.kill(record['pid'], 0)
        signal = Event()
        signal.set()
        with self.assertRaises(CancelledError):
            run_shards(2, 2, self.fail, signal)

    @unittest.skipUnless(os.environ.get('SPICEUNION_XYCE') or shutil.which('Xyce'), 'Xyce not installed')
    def test_real_relative_include_and_transient(self):
        solver = XyceBatch()
        (self.root/'pair.inc').write_text('R1 vin vout 1k\nR2 vout 0 1k\n')
        self.deck.write_text("""DC divider
V1 vin 0 DC 0
.include "pair.inc"
.dc V1 -1 1 0.5
.print dc V(vout)
.end
""")
        with xyce_artifacts('compact'):
            result = solver.run(self.deck, self.root/'dc', sweeps=1)
            self.assertTrue((result.output/'result.prn').is_file())
        self.assertFalse((result.output/'result.prn').exists())
        self.assertEqual(result.sweeps[0].rows, ((-.5,), (-.25,), (0.,), (.25,), (.5,)))
        self.deck.write_text("""RC step
V1 vin 0 PULSE(0 1 1n 1n 1n 20u 40u)
R1 vin vout 1k
C1 vout 0 1n
.tran 0.1u 10u
.meas tran LAST find V(vout) at=10u
.meas tran HALF when V(vout)=0.5 rise=1
.end
""")
        result = solver.run(self.deck, self.root/'tran', measurements=1, required=('LAST', 'HALF'))
        self.assertAlmostEqual(result.measurements[0]['LAST'], 1., delta=.001)
        self.assertAlmostEqual(result.measurements[0]['HALF'], 6.95e-7, delta=3e-9)
        self.assertEqual(set(self.root.glob('*.mt*')), set())
