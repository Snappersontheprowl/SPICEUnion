import tempfile
import unittest
from unittest.mock import Mock

from src.spectre_interactive.circuit_evaluator import CircuitDefinition, MetricSpec, ParameterSpec
from src.spectre_interactive.resources import MAX_SPECTRE_PROCESSES, ProcessSlot, validate_workers
from src.spectre_interactive.service import CircuitService, open_circuit


class CircuitServiceTests(unittest.TestCase):
    def setUp(self):
        self.evaluator = Mock()
        self.evaluator.definition = CircuitDefinition('c', 'r', 'a'*64,
            (ParameterSpec('w', 'm', 1.),), (MetricSpec('v', 'V', 'voltage'),), 'physical')
        self.service = CircuitService(self.evaluator, sensitivity=True)

    def test_explicit_request(self):
        self.service.evaluate({'w': 1.}, sensitivity=False)
        self.evaluator.evaluate.assert_called_once_with({'w': 1.}, metrics=None, parameters=(), method='native_chain')
        with self.assertRaises(TypeError):
            self.service.evaluate({'w': 1.})
        for flag, columns in ((False, ('w',)), (True, ())):
            with self.assertRaises(ValueError):
                self.service.evaluate({'w': 1.}, sensitivity=flag, parameters=columns)

    def test_complete_state(self):
        with self.assertRaises(ValueError):
            self.service.evaluate({}, sensitivity=False)
        self.evaluator.evaluate.assert_not_called()

    def test_performance_owner_rejects_derivatives(self):
        service = CircuitService(self.evaluator, sensitivity=False)
        with self.assertRaises(ValueError):
            service.evaluate({'w': 1.}, sensitivity=True, parameters=('w',))

    def test_limit_before_loading(self):
        for count in (0, True, MAX_SPECTRE_PROCESSES+1):
            with self.assertRaises(ValueError):
                open_circuit('/missing', '/missing', sensitivity=True, max_workers=count)

    def test_process_slots_are_bounded_and_reusable(self):
        slots = [ProcessSlot() for _ in range(MAX_SPECTRE_PROCESSES)]
        try:
            for slot in slots:
                slot.acquire()
            with self.assertRaises(RuntimeError):
                ProcessSlot().acquire()
            slots.pop().release()
            spare = ProcessSlot()
            spare.acquire()
            spare.release()
        finally:
            for slot in slots:
                slot.release()
