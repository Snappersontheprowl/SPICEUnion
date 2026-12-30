import tempfile
import subprocess
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from spectre_interactive.circuit_evaluator import (
    CircuitDefinition, CircuitEvaluator, DifferencePolicy, MetricSpec, ParameterSpec,
)
from spectre_interactive.resources import MAX_SPECTRE_PROCESSES, ProcessSlot, validate_workers
from spectre_interactive.service import CircuitService, open_circuit


class CircuitServiceTests(unittest.TestCase):
    def setUp(self):
        self.provider = Mock()
        self.provider.snapshot.return_value = {}
        self.provider.performance.return_value = {'v': 2.}
        definition = CircuitDefinition('c', 'r', 'a'*64,
            (ParameterSpec('w', 'm', 1., lower=0., difference=DifferencePolicy(.01)),),
            (MetricSpec('v', 'V', 'voltage'),), 'physical')
        self.evaluator = CircuitEvaluator(definition, lambda state: self.provider)
        self.addCleanup(self.evaluator.close)
        self.service = CircuitService(self.evaluator, sensitivity=True)

    def test_explicit_request(self):
        self.service.evaluate({'w': 1.}, sensitivity=False)
        self.provider.performance.assert_called_once_with({'w': 1.})
        with self.assertRaises(TypeError):
            self.service.evaluate({'w': 1.})
        for flag, columns in ((False, ('w',)), (True, ())):
            with self.assertRaises(ValueError):
                self.service.evaluate({'w': 1.}, sensitivity=flag, parameters=columns)

    def test_complete_state(self):
        with self.assertRaises(ValueError):
            self.service.evaluate({}, sensitivity=False)
        self.provider.performance.assert_not_called()

    def test_batch_ids_are_preflighted_and_preserved(self):
        rows = [{'w': 1.}, {'w': 1.}]
        for bad in ([1], ['a', 'a'], [False, 'b'], [3, ' '], 'ab'):
            with self.assertRaises(ValueError):
                self.service.evaluate_many(rows, sample_ids=bad, sensitivity=False)
        self.provider.performance.assert_not_called()
        results = self.service.evaluate_many(rows, sample_ids=['a', 3], sensitivity=False)
        self.assertEqual([r.metadata['sample_id'] for r in results], ['a', 3])
        self.assertEqual(self.provider.performance.call_count, 2)

    def test_missing_operating_point_preserves_current_performance(self):
        result = self.service.evaluate({'w': 1.}, sensitivity=False, operating_point_devices=('M0',))
        self.assertEqual(result.values, {'v': 2.})
        self.assertEqual(result.metadata['operating_point_status'], 'missing')
        self.assertEqual(result.metadata['operating_points'], {})
        self.assertTrue(result.metadata['operating_point_error'])

    def test_invalid_auxiliary_requests_fail_before_dispatch(self):
        for devices in ('M0', ('',), ('M0', 'M0'), ([],)):
            with self.assertRaises(ValueError):
                self.service.evaluate({'w': 1.}, sensitivity=False, operating_point_devices=devices)
        with self.assertRaises(ValueError):
            self.service.evaluate({'w': 1.}, sensitivity=True, parameters=('w',), operating_point_devices=('M0',))
        self.provider.performance.assert_not_called()

    def test_performance_owner_rejects_derivatives(self):
        service = CircuitService(self.evaluator, sensitivity=False)
        with self.assertRaises(ValueError):
            service.evaluate({'w': 1.}, sensitivity=True, parameters=('w',))

    def test_difference_owner_does_not_accept_native(self):
        service = CircuitService(self.evaluator, sensitivity=True, method='finite_difference')
        result = service.evaluate({'w': 1.}, sensitivity=True, parameters=('w',))
        self.assertEqual(result.method, 'finite_difference')
        self.assertEqual(self.provider.performance.call_count, 3)
        self.provider.native.assert_not_called()
        with self.assertRaises(ValueError):
            service.evaluate({'w': 1.}, sensitivity=True, parameters=('w',), method='native_chain')

    def test_invalid_later_difference_stencil_does_not_start_provider(self):
        with self.assertRaisesRegex(ValueError, 'stencil outside'):
            self.service.evaluate_many([{'w': 1.}, {'w': 0.}], sensitivity=True,
                                       parameters=('w',), method='finite_difference')
        self.assertEqual(self.service.get_stats_snapshot()['provider_starts'], 0)
        self.provider.performance.assert_not_called()

    def test_limit_before_loading(self):
        for count in (0, True, MAX_SPECTRE_PROCESSES+1):
            with self.assertRaises(ValueError):
                open_circuit('/missing', '/missing', sensitivity=True, max_workers=count)

    def test_process_slots_are_bounded_and_reusable(self):
        with tempfile.TemporaryDirectory() as directory, patch(
                'spectre_interactive.resources.tempfile.gettempdir', return_value=directory):
            self._check_slots()

    def _check_slots(self):
        slots = [ProcessSlot() for _ in range(MAX_SPECTRE_PROCESSES)]
        try:
            for slot in slots:
                slot.acquire()
            script = '''
import tempfile, sys
from spectre_interactive.resources import ProcessSlot, ResourceLimitError
tempfile.tempdir = sys.argv[1]
try:
    ProcessSlot().acquire()
except ResourceLimitError:
    sys.exit(0)
sys.exit(1)
'''
            child = subprocess.run([sys.executable, '-c', script, tempfile.gettempdir()],
                                   cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
            self.assertEqual(child.returncode, 0, child.stderr)
            with self.assertRaises(RuntimeError):
                ProcessSlot().acquire()
            slots.pop().release()
            spare = ProcessSlot()
            spare.acquire()
            spare.release()
        finally:
            for slot in slots:
                slot.release()
