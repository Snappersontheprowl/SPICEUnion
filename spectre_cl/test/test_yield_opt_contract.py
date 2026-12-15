"""Exercise the downstream physical-state contract with a synthetic provider."""

from concurrent.futures import ThreadPoolExecutor
import threading
import unittest
from unittest.mock import Mock, patch

from src.spectre_interactive import CircuitDefinition, open_circuit
from src.spectre_interactive.circuit_evaluator import CircuitEvaluator, MetricSpec, ParameterSpec


class YieldOptContractTest(unittest.TestCase):
    def setUp(self):
        definition = CircuitDefinition('synthetic', 'dc', 'a'*64,
            (ParameterSpec('x', 'm', 1.),), (MetricSpec('y', 'V', 'output'),), 'physical')
        self.provider = Mock()
        self.provider.snapshot.return_value = {}
        self.provider.performance.side_effect = lambda state: {'y': 2*state['x']}
        factory = Mock(return_value=self.provider)
        recipe = Mock()
        recipe.create_evaluator.return_value = CircuitEvaluator(definition, factory)
        with patch('src.spectre_interactive.service._recipe', return_value=('config', recipe)):
            self.service = open_circuit('config', 'run', sensitivity=False, max_workers=1,
                                        expected_definition_id=definition.fingerprint)
        self.addCleanup(self.service.close)
        factory.assert_not_called()

    def test_order_and_duplicates_preserved_with_one_provider(self):
        for invalid in ('', {}):
            with self.assertRaises(ValueError):
                self.service.evaluate_many(invalid, sensitivity=False)
        self.assertEqual(self.service.evaluate_many([], sensitivity=False), [])
        self.provider.performance.assert_not_called()
        states = [{'x': v} for v in (2., 1., 2.)]
        results = self.service.evaluate_many(states, sensitivity=False)
        self.assertEqual([r.values['y'] for r in results], [4., 2., 4.])
        self.assertEqual([r.metadata['request_index'] for r in results], [0, 1, 2])
        self.assertEqual(self.service.get_stats_snapshot()['provider_starts'], 1)
        self.assertEqual([c.args[0] for c in self.provider.restore.call_args_list], states)

    def test_invalid_later_state_prevents_any_dispatch(self):
        for invalid in ({}, {'z': 1.}, {'x': float('nan')}, {'x': True}):
            with self.assertRaises(ValueError):
                self.service.evaluate_many([{'x': 1.}, invalid], sensitivity=False)
        self.assertEqual(self.service.get_stats_snapshot()['provider_starts'], 0)
        self.provider.performance.assert_not_called()

    def test_empty_batch_still_requires_explicit_sensitivity(self):
        with self.assertRaises(TypeError):
            self.service.evaluate_many([])
        with self.assertRaises(ValueError):
            self.service.evaluate_many([], sensitivity=True, parameters=['x'])

        with self.assertRaises(ValueError):
            self.service.evaluate_many([], sensitivity=False, metrics=['unknown'])
        self.service.close()
        with self.assertRaisesRegex(RuntimeError, 'closed'):
            self.service.evaluate_many([], sensitivity=False)

    def test_operating_point_read_before_next_state_with_reused_input(self):
        events = []

        def states():
            state = {'x': 1.}
            yield state
            state['x'] = 2.
            yield state

        def solve(state):
            events.append(('solve', state['x']))
            return {'y': state['x']}

        def read(metadata, devices):
            events.append(('read', metadata['state']['x']))
            return {'operating_points': {devices[0]: metadata['state']['x']}}

        self.provider.performance.side_effect = solve
        with patch('src.spectre_interactive.operating_point.collect_operating_points', side_effect=read):
            results = self.service.evaluate_many(states(), sensitivity=False, operating_point_devices=['M'])
        self.assertEqual(events, [('solve', 1.), ('read', 1.), ('solve', 2.), ('read', 2.)])
        self.assertEqual([r.metadata['operating_points']['M'] for r in results], [1., 2.])

    def test_parse_failure_stops_dispatch_and_invalidates_owner(self):
        self.provider.performance.side_effect = [{'y': None}, ValueError('parse failure'), {'y': 3.}]
        with self.assertRaisesRegex(ValueError, 'parse failure'):
            self.service.evaluate_many([{'x': 1.}]*3, sensitivity=False)
        self.provider.close.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, 'failed'):
            self.service.evaluate({'x': 2.}, sensitivity=False)
        self.assertEqual(self.provider.performance.call_count, 2)
        self.service.close()
        self.provider.close.assert_called_once()

    def test_close_waits_for_batch_preflight_and_execution(self):
        paused, resume, closing = threading.Event(), threading.Event(), threading.Event()

        def states():
            yield {'x': 1.}
            paused.set()
            self.assertTrue(resume.wait(3))
            yield {'x': 2.}

        def close():
            closing.set()
            self.service.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            batch = pool.submit(self.service.evaluate_many, states(), sensitivity=False)
            self.assertTrue(paused.wait(3))
            shutdown = pool.submit(close)
            try:
                self.assertTrue(closing.wait(3))
                self.assertFalse(shutdown.done())
            finally:
                resume.set()
            self.assertEqual(len(batch.result(timeout=3)), 2)
            shutdown.result(timeout=3)
        self.provider.close.assert_called_once()

    def test_failed_cleanup_can_be_retried_without_more_dispatch(self):
        self.service.evaluate({'x': 1.}, sensitivity=False)
        self.provider.close.side_effect = [OSError('wait failed'), None]
        with self.assertRaises(OSError):
            self.service.close()
        with self.assertRaisesRegex(RuntimeError, 'failed'):
            self.service.evaluate({'x': 2.}, sensitivity=False)
        self.service.close()
        self.assertEqual(self.provider.close.call_count, 2)
