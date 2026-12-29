"""Batch isolation and result checks. Set SPICEUNION_NGSPICE for real RC tests."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np

from spectre_interactive.runtime.ngspice import NgspiceBatch, NgspiceError
from spectre_interactive.results.ngspice import measurements, read_table


RC = """RC low-pass
.include ../parameters.inc
.include ../parts/rc.inc
.control
set wr_vecnames
set wr_singlescale
set numdgt=15
ac dec 10 10 1meg
let gain = mag(v(out))
meas ac half when gain=0.7071067811865475 fall=1
wrdata response.dat gain
quit
.endc
.end
"""


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.deck = self.root / 'source.cir'
        self.deck.write_text(RC)
        self.part = self.root / 'rc.inc'
        self.part.write_text('V1 in 0 dc 0 ac 1\nR1 in out {res}\nC1 out 0 1n\n')
        self.inputs = {'tb/run.cir': self.deck, 'parts/rc.inc': self.part}
        self.tables = {'response.dat': ('frequency', 'gain')}

    def run_rc(self, runner, r):
        return runner.run(self.root, 'tb/run.cir', inputs=self.inputs, parameters={'res': r},
                          scalars=('half',), tables=self.tables)

    def stub(self, body):
        exe = self.root / 'stub'
        exe.write_text('#!/bin/sh\nif [ "$1" = -v ]; then echo ngspice-44.2; exit 0; fi\n'+body)
        exe.chmod(0o700)
        return NgspiceBatch(exe, timeout=0.25)

    @unittest.skipUnless(os.getenv('SPICEUNION_NGSPICE'), 'set SPICEUNION_NGSPICE for integration')
    def test_real_parallel_states_and_restoration(self):
        runner = NgspiceBatch()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda r: self.run_rc(runner, r), [1e3, 1e4, 1e3]))
        self.assertEqual(len({row.directory for row in results}), 3)
        for row, r in zip(results, [1e3, 1e4, 1e3]):
            f, gain = row.tables['response.dat'].T
            self.assertEqual(len(f), 51)
            np.testing.assert_allclose(gain, 1/np.sqrt(1+(2*np.pi*f*r*1e-9)**2), rtol=1e-7)
            self.assertAlmostEqual(row.scalars['half']*2*np.pi*r*1e-9, 1, delta=0.01)
            self.assertEqual(json.loads((row.directory/'batch.json').read_text())['version'],
                             runner.version)
        self.assertEqual(self.deck.read_text(), RC)

    @unittest.skipUnless(os.getenv('SPICEUNION_NGSPICE'), 'set SPICEUNION_NGSPICE for integration')
    def test_real_failed_measure_and_missing_table(self):
        runner = NgspiceBatch(os.environ['SPICEUNION_NGSPICE'])
        self.run_rc(runner, 1e3)
        self.deck.write_text(RC.replace('fall=1', 'fall=2'))
        with self.assertRaisesRegex(NgspiceError, 'failed|Error'):
            runner.run(self.root, 'tb/run.cir', inputs=self.inputs, parameters={'res': 1e3},
                       tables=self.tables)
        self.deck.write_text(RC.replace('wrdata response.dat gain', ''))
        with self.assertRaisesRegex(NgspiceError, 'Missing regular output'):
            self.run_rc(runner, 1e3)

    def test_missing_new_output_cannot_reuse_success(self):
        good = self.stub('echo "half = 1"\nprintf "frequency gain\\n1 0.5\\n" > response.dat')
        result = self.run_rc(good, 1e3)
        bad = self.stub('echo "half = 2"')
        with self.assertRaisesRegex(NgspiceError, 'Missing regular output'):
            self.run_rc(bad, 1e4)
        self.assertEqual(result.tables['response.dat'][0, 1], .5)
        with self.assertRaisesRegex(ValueError, 'collides'):
            bad.run(self.root, 'tb/run.cir', inputs={**self.inputs, 'tb/response.dat': self.part},
                    tables=self.tables)

    def test_failed_analysis_even_with_zero_exit(self):
        for script in ('echo "Error: analysis failed"', 'echo "run simulation(s) aborted"', 'exit 2'):
            with self.subTest(script=script), self.assertRaises(NgspiceError):
                self.run_rc(self.stub('echo "half = 1"\nprintf "frequency gain\\n1 1\\n" > response.dat\n'
                                      + script), 1e3)

    def test_timeout(self):
        with self.assertRaises(TimeoutError):
            self.run_rc(self.stub('exec sleep 5'), 1e3)

    def test_invalid_requests(self):
        runner = self.stub('exit 0')
        for key, value in [('a b', 1), ('x', float('nan')), ('x', True)]:
            with self.assertRaises(ValueError):
                runner.run(self.root, 'tb/run.cir', inputs=self.inputs, parameters={key: value},
                           scalars=['half'])
        with self.assertRaisesRegex(ValueError, 'same path'):
            runner.run(self.root, 'tb/run.cir', inputs={**self.inputs, './tb/run.cir': self.part},
                       scalars=['half'])
        for name in ('/tmp/a', '../a'):
            with self.assertRaises(ValueError):
                runner.run(self.root, name, inputs={name: self.deck}, scalars=['half'])

    def test_invalid_readings(self):
        for log in ('half = nan', 'half = 1\nHalf = 2', 'other = 1'):
            with self.assertRaises(ValueError):
                measurements(log, ('half',))
        for text in ('f gain\n1 2', 'frequency gain\n1 nan', 'frequency gain\n1 2 3'):
            self.part.write_text(text)
            with self.assertRaises(ValueError):
                read_table(self.part, ('frequency', 'gain'))
