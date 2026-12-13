"""Named Jacobian contract and two explicit derivative paths, without a solver."""

import unittest

from src.spectre_interactive.sensitivity.evaluator import JacobianResult, SensitivityEvaluator


class SensitivityEvaluatorTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def performance(state):
            self.calls.append(dict(state))
            return {'f': 3*state['x']**2+5*state['y'], 'missing': None}

        def native(state, parameters, metrics):
            self.calls.append(('native', dict(state), parameters))
            derivatives = {'x': 6*state['x'], 'y': 5.}
            return JacobianResult({m: performance(state)[m] for m in metrics},
                {m: {p: derivatives[p] if m == 'f' else None for p in parameters} for m in metrics},
                {m: {p: 'complete' if m == 'f' else 'unsupported_metric' for p in parameters} for m in metrics},
                'native_chain')

        self.evaluator = SensitivityEvaluator(performance, native)
        self.state = {'x': 2., 'y': 4.}
        self.directions = {'paired': {'x': 1., 'y': 2.}, 'single': {'x': -2.}}

    def test_native_pullback_and_central_difference_return_derivatives(self):
        a = self.evaluator.evaluate(self.state, self.directions, ['f'], method='native_chain')
        z = self.evaluator.evaluate(self.state, self.directions, ['f'], method='finite_difference',
                                    steps={'paired': .001, 'single': .001})
        self.assertEqual(a.jacobian, {'f': {'paired': 22., 'single': -24.}})
        for name in self.directions:
            self.assertAlmostEqual(z.jacobian['f'][name], a.jacobian['f'][name], places=8)
        self.assertEqual(z.metadata['state_evaluations'], 5)
        self.assertTrue(a.complete)
        self.assertEqual(self.state, {'x': 2., 'y': 4.})

    def test_unavailable_is_not_zero_and_native_does_not_call_difference_fallback(self):
        result = self.evaluator.evaluate(self.state, self.directions, ['f', 'missing'], method='native_chain')
        self.assertFalse(result.complete)
        self.assertIsNone(result.jacobian['missing']['paired'])
        self.assertIn('unsupported_metric', result.status['missing']['paired'])
        self.assertEqual(len([r for r in self.calls if isinstance(r, dict)]), 2)
        fd = self.evaluator.evaluate(self.state, self.directions, ['missing'], method='finite_difference',
                                     steps={'paired': .01, 'single': .01})
        self.assertIsNone(fd.jacobian['missing']['paired'])

    def test_invalid_requests_rejected_before_solver(self):
        for method, kwargs in [('response', {}), ('finite_difference', {'steps': {}}),
                               ('finite_difference', {'steps': {'paired': 0., 'single': .1}}),
                               ('native_chain', {'steps': {}})]:
            with self.subTest(method=method, kwargs=kwargs), self.assertRaises(ValueError):
                self.evaluator.evaluate(self.state, self.directions, ['f'], method=method, **kwargs)
        for state, directions in [({'x': True, 'y': 4.}, self.directions),
                                  (self.state, {'p': {'unknown': 1.}}),
                                  (self.state, {'p': {'x': 0.}})]:
            with self.assertRaises(ValueError):
                self.evaluator.evaluate(state, directions, ['f'], method='native_chain')
        self.assertEqual(self.calls, [])

    def test_below_resolution_difference_step_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'resolution'):
            self.evaluator.evaluate(self.state, self.directions, ['f'], method='finite_difference',
                                     steps={'paired': 1e-300, 'single': 1e-300})
        self.assertEqual(self.calls, [])

    def test_native_contract_cannot_promote_missing_to_zero(self):
        for value, status in [(0., 'incomplete'), (None, 'complete'), (float('nan'), 'complete')]:
            evaluator = SensitivityEvaluator(None, lambda *a: JacobianResult(
                {'f': 1.}, {'f': {'x': value}}, {'f': {'x': status}}, 'native_chain'))
            with self.assertRaises(ValueError):
                evaluator.evaluate({'x': 1.}, {'p': {'x': 1.}}, ['f'], method='native_chain')

    def test_selective_fallback_preserves_native_and_reuses_center_and_probes(self):
        calls = []
        def performance(s):
            calls.append(s)
            return {'f': s['x']**2, 'g': 3*s['x'], 'bad': None}
        def native(s, parameters, metrics):
            return JacobianResult({'f': 4., 'g': 6., 'bad': None},
                {'f': {'x': 4.}, 'g': {'x': None}, 'bad': {'x': None}},
                {'f': {'x': 'complete'}, 'g': {'x': 'validation_failed'}, 'bad': {'x': 'unsupported'}}, 'native_chain')
        evaluator = SensitivityEvaluator(performance, native)
        result = evaluator.evaluate({'x': 2.}, {'x': {'x': 1.}}, ['f', 'g', 'bad'], method='native_chain',
                                    fallback='finite_difference', steps={'x': .01})
        self.assertEqual(len(calls), 2)
        self.assertEqual(result.jacobian['f']['x'], 4.)
        self.assertAlmostEqual(result.jacobian['g']['x'], 3.)
        self.assertEqual(result.metadata['provenance'],
                         {'f': {'x': 'native_chain'}, 'g': {'x': 'finite_difference'}, 'bad': {'x': None}})
        self.assertIn('validation_failed', result.metadata['fallback_reasons']['g']['x'])
        self.assertFalse(result.complete)

    def test_complete_native_needs_no_difference_solves_even_with_fallback(self):
        result = self.evaluator.evaluate(self.state, self.directions, ['f'], method='native_chain',
            fallback='finite_difference', steps={'paired': .01, 'single': .01})
        self.assertTrue(result.complete)
        self.assertEqual(result.metadata['state_evaluations'], 0)
        self.assertEqual(result.metadata['stencil_responses'], [])

    def test_second_order_one_sided_stencils_and_invalid_scheme(self):
        for scheme in ('forward', 'backward'):
            result = self.evaluator.evaluate(self.state, self.directions, ['f'], method='finite_difference',
                steps={'paired': .01, 'single': .01}, schemes=dict.fromkeys(self.directions, scheme))
            self.assertAlmostEqual(result.jacobian['f']['paired'], 22., places=9)
            self.assertAlmostEqual(result.jacobian['f']['single'], -24., places=9)
        self.calls.clear()
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.state, self.directions, ['f'], method='native_chain', fallback='finite_difference',
                steps={'paired': .01, 'single': .01}, schemes={'paired': 'invalid', 'single': 'central'})
        self.assertEqual(self.calls, [])

    def test_provider_errors_are_not_swallowed_by_fallback(self):
        def broken(*args):
            raise RuntimeError('identity changed')
        evaluator = SensitivityEvaluator(self.evaluator.performance, broken)
        with self.assertRaisesRegex(RuntimeError, 'identity changed'):
            evaluator.evaluate(self.state, self.directions, ['f'], method='native_chain',
                fallback='finite_difference', steps={'paired': .01, 'single': .01})
        self.assertEqual(self.calls, [])

    def test_fallback_only_probes_columns_with_missing_cells(self):
        calls = []
        def performance(state):
            calls.append(state)
            return {'f': state['x']**2+state['y']}
        def native(state, parameters, metrics):
            return JacobianResult({'f': 8.}, {'f': {'x': 4., 'y': None}},
                {'f': {'x': 'complete', 'y': 'unsupported_parameter'}}, 'native_chain')
        result = SensitivityEvaluator(performance, native).evaluate(self.state,
            {'x': {'x': 1.}, 'y': {'y': 1.}}, ['f'], method='native_chain',
            fallback='finite_difference', steps={'x': .01, 'y': .01})
        self.assertTrue(result.complete)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(s['x'] == 2. for s in calls))
        self.assertEqual({r['direction'] for r in result.metadata['stencil_responses']}, {'y'})


if __name__ == '__main__':
    unittest.main()
