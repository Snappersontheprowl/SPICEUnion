"""Fixed configuration, ownership and request transactions without a simulator."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
import threading
import time
import unittest

from spectre_interactive.circuit_evaluator import (
    CircuitDefinition, CircuitEvaluator, DifferencePolicy, MetricSpec, ParameterSpec)
from spectre_interactive.sensitivity.evaluator import JacobianResult


def definition(**kwargs):
    return CircuitDefinition('divider', 'dc', 'a'*64,
        (ParameterSpec('x', 'm', 2., lower=1., upper=4., difference=DifferencePolicy(.001, scheme='auto')),
         ParameterSpec('z', '1', .25, kind='process', difference=DifferencePolicy(.001)),
         ParameterSpec('temperature', 'degC', 25., kind='condition', lower=25., upper=25.)),
        (MetricSpec('f', 'V', 'x squared plus z, fixed temperature'),
         MetricSpec('g', 'A', 'three times x plus two times z')), 'synthetic test domain', **kwargs)


class Provider:
    def __init__(self, state):
        self.state = dict(state)
        self.calls, self.closed, self.restores = [], False, []
        self.failure = None

    def validate_state(self, state):
        if state['z'] > 10:
            raise ValueError('Outside prepared domain')

    def performance(self, state):
        self.calls.append(('performance', dict(state)))
        self.state = dict(state)
        if self.failure:
            raise self.failure
        return {'f': state['x']**2+state['z'], 'g': 3*state['x']+2*state['z']}

    def native(self, state, parameters, metrics):
        self.calls.append(('native', dict(state)))
        self.state = dict(state)
        if self.failure:
            raise self.failure
        values = {'f': state['x']**2+state['z'], 'g': 3*state['x']+2*state['z']}
        derivatives = {'f': {'x': 2*state['x'], 'z': 1.}, 'g': {'x': 3., 'z': None}}
        return JacobianResult({m: values[m] for m in metrics},
            {m: {p: derivatives[m][p] for p in parameters} for m in metrics},
            {m: {p: 'unsupported' if derivatives[m][p] is None else 'complete' for p in parameters}
             for m in metrics}, 'native_chain')

    def restore(self, state):
        self.restores.append(dict(state))
        self.state = dict(state)

    def snapshot(self):
        return {'identity': 'fixed', 'calls': len(self.calls), 'restores': self.restores}

    def close(self):
        self.closed = True


class CircuitEvaluatorTest(unittest.TestCase):
    def setUp(self):
        self.providers = []
        def factory(state):
            worker = Provider(state)
            self.providers.append(worker)
            return worker
        self.factory = factory

    def test_preflight_all_plans_before_start_and_reselect_per_request(self):
        plans = []

        def factory(state):
            provider = self.factory(state)
            provider.select_plan = plans.append
            return provider

        def plan(request, devices):
            if request.center['x'] > 3:
                raise ValueError('over budget')
            return request.metrics, request.parameters, devices

        with CircuitEvaluator(definition(), factory, plan_request=plan) as evaluator:
            with self.assertRaisesRegex(ValueError, 'over budget'):
                evaluator.evaluate_many([{}, {'x': 4.}])
            self.assertFalse(self.providers)
            evaluator.evaluate(metrics=('f',))
            evaluator.evaluate(metrics=('g',), parameters=('x',), method='finite_difference')
            with self.assertRaisesRegex(ValueError, 'over budget'):
                evaluator.evaluate({'x': 4.})
            evaluator.evaluate(metrics=('f',))
            self.assertEqual(len(self.providers), 1)
            self.assertEqual(plans, [(('f',), (), ()), (('g',), ('x',), ()), (('f',), (), ())])

    def test_sparse_stencils_share_probes_and_select_outputs(self):
        log = []

        def factory(state):
            owner = self.factory(state)
            owner.select_plan = log.append
            return owner

        with CircuitEvaluator(definition(), factory, plan_request=lambda request, _: request.metrics) as evaluator:
            selected = {'f': ('x', 'z'), 'g': ('z',)}
            result = evaluator.evaluate(parameters=selected, method='finite_difference')
            self.assertEqual(log, [('f', 'g'), ('f',), ('f',), ('f', 'g'), ('f', 'g')])
            self.assertEqual(result.metadata['solver_groups'], 5)
            self.assertEqual(result.metadata['parameters_by_metric'], selected)
            self.assertEqual(tuple(result.jacobian['g']), ('z',))
            self.assertEqual(tuple(result.metadata['provenance']['g']), ('z',))
            self.assertNotIn('g', result.metadata['stencil_responses'][0]['metrics'])
            self.assertAlmostEqual(result.jacobian['f']['x'], 4.)
            self.assertAlmostEqual(result.jacobian['g']['z'], 2.)
            self.assertTrue(result.complete)

    def test_sparse_capabilities_validate_pairs_and_reject_before_start(self):
        from spectre_interactive.core.definition import DerivativeCapability
        caps = tuple(DerivativeCapability('finite_difference', (p,), (m,), ('verified',))
                     for m, p in [('f', 'x'), ('g', 'z')])
        spec = definition(derivative_capabilities=caps)
        spec.validate_request(parameters={'f': ('x',), 'g': ('z',)}, method='finite_difference')
        with CircuitEvaluator(spec, self.factory, plan_request=lambda req, _: req.metrics) as evaluator:
            for rows, columns in [
                    (None, {}), (None, {'f': ()}), (None, {'f': 'x'}), (None, {'f': ('x', 'x')}),
                    (None, {'bad': ('x',)}), (('g',), {'f': ('x',)}), (None, {'f': ('z',)}),
                    (None, {'g': ('unknown',)}), (None, ('x', 'z'))]:
                with self.subTest(columns=columns), self.assertRaises(ValueError):
                    evaluator.evaluate(metrics=rows, parameters=columns, method='finite_difference')
            self.assertFalse(self.providers)

    def test_sparse_native_missing_and_unrequested_cells(self):
        def factory(state):
            owner = self.factory(state)
            owner.select_plan = lambda plan: setattr(owner, 'selection', plan)

            def native(state, parameters, metrics):
                return JacobianResult({'f': 1., 'g': 2.}, {'f': {'x': 0.}, 'g': {'z': None}},
                                      {'f': {'x': 'complete'}, 'g': {'z': 'failed'}}, 'native_chain')
            owner.native = native
            return owner

        with CircuitEvaluator(definition(), factory, plan_request=lambda req, _: req.parameters_by_metric) as evaluator:
            result = evaluator.evaluate(parameters={'f': ('x',), 'g': ('z',)})
            self.assertEqual(result.jacobian['f'], {'x': 0.})
            self.assertEqual(result.jacobian['g'], {'z': None})
            self.assertIn('failed', result.status['g']['z'])
            self.assertFalse(result.complete)

    def test_lazy_defaults_partial_axes_two_methods_and_result_lifetime(self):
        with CircuitEvaluator(definition(fallback='finite_difference'), self.factory) as evaluator:
            self.assertEqual(self.providers, [])
            pure = evaluator.evaluate({'x': 3.}, metrics=['g'])
            self.assertEqual(pure.values, {'g': 9.5})
            self.assertEqual(pure.jacobian, {'g': {}})
            result = evaluator.evaluate(parameters=['z', 'x'], metrics=['g', 'f'])
            self.assertEqual(list(result.values), ['g', 'f'])
            self.assertEqual(list(result.jacobian['g']), ['z', 'x'])
            self.assertEqual(result.jacobian['f'], {'z': 1., 'x': 4.})
            self.assertAlmostEqual(result.jacobian['g']['z'], 2.)
            self.assertEqual(result.metadata['solver_groups'], 3)
            self.assertEqual(result.metadata['provenance']['g']['z'], 'finite_difference')
            self.assertIn('unsupported', result.metadata['fallback_reasons']['g']['z'])
            self.assertNotEqual(result.metadata['raw_result_state'], result.metadata['state'])
            self.assertEqual(self.providers[0].state, {'x': 2., 'z': .25, 'temperature': 25.})
            retained = repr(result)
            fd = evaluator.evaluate(parameters=['x', 'z'], method='finite_difference')
            self.assertEqual(fd.metadata['solver_groups'], 5)
            for metric in result.jacobian:
                for parameter, value in result.jacobian[metric].items():
                    self.assertAlmostEqual(fd.jacobian[metric][parameter], value)
            self.assertEqual(repr(result), retained)
            self.assertEqual(len(self.providers), 1)
            self.assertEqual(result.metadata['parameter_units'], {'z': '1', 'x': 'm'})
            self.assertEqual(result.metadata['definition_id'], evaluator.definition.fingerprint)
        self.assertTrue(self.providers[0].closed)

    def test_native_only_missing_is_not_zero_and_needs_no_probes(self):
        with CircuitEvaluator(definition(), self.factory) as evaluator:
            result = evaluator.evaluate(parameters=['z'])
            self.assertFalse(result.complete)
            self.assertIsNone(result.jacobian['g']['z'])
            self.assertEqual(result.metadata['solver_groups'], 1)
            self.assertEqual([k for k, _ in self.providers[0].calls], ['native'])

    def test_missing_nominal_is_partial_even_without_derivatives(self):
        class Missing(Provider):
            def performance(self, state):
                return {'f': None, 'g': 0.}
        with CircuitEvaluator(definition(), Missing) as evaluator:
            self.assertFalse(evaluator.evaluate().complete)
            self.assertTrue(evaluator.evaluate(metrics=['g']).complete)

    def test_bad_requests_and_batch_members_rejected_before_start(self):
        evaluator = CircuitEvaluator(definition(), self.factory)
        requests = [({'typo': 1.}, {}), ({'x': True}, {}), ({'x': float('nan')}, {}),
                    ({'temperature': 26.}, {}), ({}, {'metrics': ['wrong']}),
                    ({}, {'metrics': 'f'}), ({}, {'parameters': ['x', 'x']}),
                    ({}, {'metrics': {'f', 'g'}}),
                    ({}, {'parameters': ['temperature']}), ({}, {'method': 'responses'})]
        for state, kwargs in requests:
            with self.subTest(state=state, kwargs=kwargs), self.assertRaises(ValueError):
                evaluator.evaluate(state, **kwargs)
        with self.assertRaises(ValueError):
            evaluator.evaluate_many([{}, {'x': 100.}])
        self.assertEqual(evaluator.evaluate_many([]), [])
        evaluator.close()
        self.assertEqual(self.providers, [])
        with self.assertRaises(RuntimeError):
            evaluator.evaluate()

    def test_auto_one_sided_and_preflight_domain_rejection_keeps_owner(self):
        with CircuitEvaluator(definition(fallback='finite_difference'), self.factory) as evaluator:
            result = evaluator.evaluate({'x': 1.}, parameters=['x'], method='finite_difference')
            self.assertEqual(result.metadata['schemes'], {'x': 'forward'})
            self.assertAlmostEqual(result.jacobian['f']['x'], 2.)
            calls = len(self.providers[0].calls)
            with self.assertRaisesRegex(ValueError, 'prepared domain'):
                evaluator.evaluate({'z': 9.9995}, parameters=['z'])
            self.assertEqual(len(self.providers[0].calls), calls)
            self.assertFalse(self.providers[0].closed)
            evaluator.evaluate()

    def test_provider_solver_restore_and_contract_failures_close_without_restart(self):
        for mode in ('solve', 'restore', 'omitted', 'native_axes', 'snapshot', 'bad_snapshot'):
            with self.subTest(mode=mode):
                evaluator = CircuitEvaluator(definition(fallback='finite_difference'), self.factory)
                evaluator.evaluate()
                worker = self.providers[-1]
                if mode == 'solve':
                    worker.failure = RuntimeError('solver failed')
                elif mode == 'restore':
                    def broken(state):
                        raise RuntimeError('restore failed')
                    worker.restore = broken
                elif mode == 'omitted':
                    worker.performance = lambda state: {'f': 1.}
                elif mode == 'native_axes':
                    worker.native = lambda *a: JacobianResult({}, {}, {}, 'native_chain')
                elif mode == 'snapshot':
                    worker.snapshot = lambda: (_ for _ in ()).throw(RuntimeError('snapshot failed'))
                else:
                    worker.snapshot = lambda: {'bad': float('nan')}
                with self.assertRaises((ValueError, RuntimeError, TypeError)):
                    evaluator.evaluate(parameters=['z'] if mode == 'native_axes' else ())
                self.assertTrue(worker.closed)
                count = len(self.providers)
                with self.assertRaisesRegex(RuntimeError, 'failed'):
                    evaluator.evaluate()
                self.assertEqual(len(self.providers), count)
                evaluator.close()

    def test_batch_reuses_one_provider_and_aborts_on_failure(self):
        with CircuitEvaluator(definition(), self.factory) as evaluator:
            results = evaluator.evaluate_many([{'x': 3.}, {}], parameters=['x'])
            self.assertEqual([r.values['f'] for r in results], [9.25, 4.25])
            self.assertEqual(len(self.providers), 1)
            self.providers[0].failure = RuntimeError('stop batch')
            calls = len(self.providers[0].calls)
            with self.assertRaisesRegex(RuntimeError, 'stop batch'):
                evaluator.evaluate_many([{}, {}, {}])
            self.assertEqual(len(self.providers[0].calls), calls+1)

    def test_request_lock_covers_callbacks_through_restore(self):
        entered, release = threading.Event(), threading.Event()
        class Slow(Provider):
            def native(self, *args):
                entered.set()
                if not release.wait(2):
                    raise TimeoutError('test release')
                return super().native(*args)
        with CircuitEvaluator(definition(), Slow) as evaluator, ThreadPoolExecutor(2) as pool:
            first = pool.submit(evaluator.evaluate, {'x': 3.}, parameters=['x'])
            self.assertTrue(entered.wait(2))
            second = pool.submit(evaluator.evaluate, {'x': 2.})
            time.sleep(.02)
            self.assertFalse(second.done())
            release.set()
            self.assertEqual(first.result().values['f'], 9.25)
            self.assertEqual(second.result().values['f'], 4.25)

    def test_config_is_immutable_and_fingerprint_covers_semantics(self):
        config = definition()
        with self.assertRaises(FrozenInstanceError):
            config.parameters[0].default = 1.
        self.assertNotEqual(config.fingerprint, replace(config, fallback='finite_difference').fingerprint)
        self.assertNotEqual(config.fingerprint, replace(config, revision='other').fingerprint)
        for kwargs in ({'source_identity': 'unversioned'}, {'metrics': ()},
                       {'parameters': (config.parameters[0],)*2}):
            with self.assertRaises(ValueError):
                replace(config, **kwargs)
        for kwargs in ({'absolute_step': True}, {'absolute_step': 0.}, {'absolute_step': -1.},
                       {'absolute_step': .1, 'scheme': 'clip'}):
            with self.assertRaises(ValueError):
                DifferencePolicy(**kwargs)
        with self.assertRaisesRegex(ValueError, 'resolution'):
            replace(config.parameters[0], difference=DifferencePolicy(1e-300)).stencil(2.)

    def test_factory_failure_and_cleanup_failure_preserve_original_error(self):
        def broken(state):
            raise RuntimeError('preparation failed')
        evaluator = CircuitEvaluator(definition(), broken)
        with self.assertRaisesRegex(RuntimeError, 'preparation failed'):
            evaluator.evaluate()
        self.assertEqual(evaluator.get_stats_snapshot()['phase'], 'failed')
        evaluator.close()
        class CleanupFailure(Provider):
            def performance(self, state):
                raise RuntimeError('original solver failure')
            def close(self):
                raise RuntimeError('cleanup failed')
        with self.assertLogs(level='ERROR') as logs:
            with self.assertRaisesRegex(RuntimeError, 'original solver failure'):
                with CircuitEvaluator(definition(), CleanupFailure) as owned:
                    owned.evaluate()
        self.assertTrue(any('cleanup failed' in line for line in logs.output))

    def test_backward_stencil_and_unfit_stencil_do_not_clip(self):
        spec = definition().parameters[0]
        _, scheme, probes = spec.stencil(4.)
        self.assertEqual(scheme, 'backward')
        self.assertTrue(all(value < 4. for value in probes))
        with self.assertRaisesRegex(ValueError, 'outside configured bounds'):
            replace(spec, difference=DifferencePolicy(10., scheme='auto')).stencil(2.)

    def test_stencil_rejects_invalid_center_even_if_probes_would_be_legal(self):
        spec = replace(definition().parameters[0], difference=DifferencePolicy(.1, scheme='forward'))
        with self.assertRaisesRegex(ValueError, 'Parameter outside configured bounds'):
            spec.stencil(.95)

    def test_two_one_sided_probes_must_remain_distinct_before_startup(self):
        # Both offsets round to the next representable value above 1.
        base = definition()
        x = replace(base.parameters[0], difference=DifferencePolicy(1.3e-16, scheme='forward'))
        with CircuitEvaluator(replace(base, parameters=(x,)), self.factory) as evaluator:
            with self.assertRaisesRegex(ValueError, 'collapses'):
                evaluator.evaluate({'x': 1.}, parameters=('x',), method='finite_difference')
        self.assertFalse(self.providers)

    def test_provider_solves_the_preflighted_states_once_for_all_metrics(self):
        checked, solved = [], []

        class RecordingProvider(Provider):
            def validate_state(self, state):
                checked.append(dict(state))

            def performance(self, state):
                solved.append(dict(state))
                return super().performance(state)

        with CircuitEvaluator(definition(), RecordingProvider) as evaluator:
            result = evaluator.evaluate({'x': 4.}, parameters=('x', 'z'), method='finite_difference')
        self.assertEqual(result.metadata['schemes'], {'x': 'backward', 'z': 'central'})
        self.assertEqual(result.metadata['solver_groups'], 5)
        self.assertEqual(checked, solved)
        self.assertEqual([r['sign'] for r in result.metadata['stencil_responses']], [-1, -2, -1, 1])

    def test_bounds_apply_to_both_methods_and_performance_before_start(self):
        with CircuitEvaluator(definition(), self.factory) as evaluator:
            for value in (.9, 4.1):
                for method, parameters in (('native_chain', ()), ('native_chain', ('x',)),
                                           ('finite_difference', ('x',))):
                    with self.subTest(value=value, method=method, parameters=parameters):
                        with self.assertRaisesRegex(ValueError, 'Parameter outside configured bounds'):
                            evaluator.evaluate({'x': value}, method=method, parameters=parameters)
            self.assertEqual(self.providers, [])
            for value, scheme in ((1., 'forward'), (4., 'backward')):
                result = evaluator.evaluate({'x': value}, parameters=('x',), method='finite_difference')
                self.assertEqual(result.metadata['schemes'], {'x': scheme})
                self.assertAlmostEqual(result.jacobian['f']['x'], 2*value)
            self.assertEqual(len(self.providers), 1)

    def test_probe_subdomain_can_exclude_default_but_never_widen_physical_limits(self):
        with CircuitEvaluator(definition(), self.factory) as evaluator:
            request = dict(method='finite_difference', parameters=('x',))
            for bounds in ({'absent': (1, 2)}, {'x': (0, 3)}, {'x': (3, 2)}, {'x': (3,)},
                           {'x': (3, 3.0015)}):
                with self.assertRaises(ValueError):
                    evaluator.evaluate({'x': 3.}, probe_bounds=bounds, **request)
            with self.assertRaises(ValueError):
                evaluator.evaluate_many([{'x': 3.}, {'x': 2.}], probe_bounds={'x': (3., 4.)}, **request)
            self.assertFalse(self.providers)
            result = evaluator.evaluate({'x': 3.}, probe_bounds={'x': (3., 4.)}, **request)
            self.assertEqual(result.metadata['schemes'], {'x': 'forward'})
            self.assertAlmostEqual(result.jacobian['f']['x'], 6.)
            again = evaluator.evaluate({'x': 3.}, **request)
            self.assertEqual(again.metadata['schemes'], {'x': 'central'})
            self.assertEqual(evaluator.definition.parameters[0].default, 2.)

    def test_isolated_stencils_overlap_and_keep_center_plan_and_order(self):
        barrier = threading.Barrier(2, timeout=5)
        plans, probes = [], {}

        def probe(key, state, rows):
            probes[key] = rows
            barrier.wait()
            values = {'f': state['x']**2+state['z'], 'g': 3*state['x']+2*state['z']}
            return {m: values[m] for m in rows}

        def factory(state):
            provider = self.factory(state)
            provider.select_plan = plans.append
            provider.performance_probe = probe
            return provider

        with CircuitEvaluator(definition(), factory, probe_workers=2,
                              plan_request=lambda request, _: request.metrics) as evaluator:
            result = evaluator.evaluate(parameters={'f': ('x', 'z'), 'g': ('z',)}, method='finite_difference')
            self.assertEqual(plans, [('f', 'g')])
            self.assertEqual(probes, {('x', -1): ('f',), ('x', 1): ('f',),
                                      ('z', -1): ('f', 'g'), ('z', 1): ('f', 'g')})
            self.assertEqual([(p['direction'], p['sign']) for p in result.metadata['stencil_responses']],
                             [('x', -1), ('x', 1), ('z', -1), ('z', 1)])
            self.assertEqual(result.metadata['raw_result_state'], result.metadata['state'])
            self.assertAlmostEqual(result.jacobian['g']['z'], 2.)
            self.assertAlmostEqual(result.jacobian['f']['x'], 4.)
            self.assertEqual(evaluator.get_stats_snapshot()['solver_groups'], 5)
            self.assertEqual(len(self.providers[0].calls), 1)

    def test_isolated_probe_failure_drains_workers_before_close(self):
        barrier = threading.Barrier(2, timeout=5)
        exited = threading.Event()

        def probe(key, state, plan):
            barrier.wait()
            if key[1] < 0:
                raise RuntimeError('probe failed')
            time.sleep(.02)
            exited.set()
            return {'f': 0., 'g': 0.}

        def factory(state):
            provider = self.factory(state)
            provider.performance_probe = probe
            return provider

        with CircuitEvaluator(definition(), factory, probe_workers=2) as evaluator:
            with self.assertRaisesRegex(RuntimeError, 'probe failed'):
                evaluator.evaluate(parameters=('x',), method='finite_difference')
            self.assertTrue(exited.is_set())
            self.assertTrue(self.providers[0].closed)
            self.assertEqual(evaluator.get_stats_snapshot()['phase'], 'failed')

    def test_isolated_probes_require_explicit_worker_limit_and_provider(self):
        for count in (0, 41, True):
            with self.assertRaises(ValueError):
                CircuitEvaluator(definition(), self.factory, probe_workers=count)
        with CircuitEvaluator(definition(), self.factory, probe_workers=1) as evaluator:
            with self.assertRaisesRegex(TypeError, 'performance_probe'):
                evaluator.evaluate(parameters=('x',), method='finite_difference')
        self.assertTrue(self.providers[0].closed)


if __name__ == '__main__':
    unittest.main()
