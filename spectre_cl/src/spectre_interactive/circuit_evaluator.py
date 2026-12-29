"""Own a physical provider and serialize update, solve, read and restore."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from itertools import chain
import logging
import threading
import time

from .core.definition import (
    CircuitDefinition, DerivativeCapability, DifferencePolicy, MetricSpec, ParameterSpec,
)
from .core.request import EvaluationRequest
from .core.result import JacobianResult, validate_result
from .core.values import digest, finite_real
from .evaluation.provider import CircuitProvider, isolated_probes
from .resources import validate_workers
from .evaluation.validation import prepare_batch
from .sensitivity.evaluator import SensitivityEvaluator

# Public construction surface used by circuit recipes.
__all__ = [
    "CircuitDefinition", "CircuitEvaluator", "CircuitProvider", "DerivativeCapability",
    "DifferencePolicy", "MetricSpec", "ParameterSpec",
]


class CircuitEvaluator:
    """Lazy provider lifecycle; a whole request owns update/solve/read/restore."""

    def __init__(self, definition: CircuitDefinition, provider_factory, *, plan_request=None, probe_workers=None):
        if not isinstance(definition, CircuitDefinition) or not callable(provider_factory):
            raise TypeError('CircuitDefinition and provider factory are required')
        if plan_request is not None and not callable(plan_request):
            raise TypeError('plan_request must be callable')
        self._probe_workers = None if probe_workers is None else validate_workers(probe_workers)
        self._definition = definition
        self._factory = provider_factory
        self._plan_request = plan_request
        self._parameters = {p.name: p for p in definition.parameters}
        self._metrics = {m.name: m for m in definition.metrics}
        self._identity = definition.fingerprint
        self._provider: CircuitProvider | None = None
        self._lock = threading.RLock()
        self._phase = 'idle'
        self._stats = dict(provider_starts=0, requests_completed=0, requests_failed=0, solver_groups=0)
        self._initialization_seconds = 0.

    @property
    def definition(self):
        return self._definition

    def _start(self, center):
        if self._provider is not None:
            return
        started = time.perf_counter()
        try:
            self._provider = self._factory(dict(center))
            for method in ('validate_state', 'performance', 'native', 'restore', 'snapshot', 'close'):
                if not callable(getattr(self._provider, method, None)):
                    raise TypeError('Provider missing method: '+method)
            if self._probe_workers is not None and not callable(getattr(self._provider, 'performance_probe', None)):
                raise TypeError('Isolated probes require performance_probe')
            self._stats['provider_starts'] += 1
            self._phase = 'ready'
        except BaseException:
            self._invalidate()
            raise
        finally:
            self._initialization_seconds = time.perf_counter()-started

    def _invalidate(self):
        self._phase = 'failed'
        if self._provider is not None:
            try:
                self._provider.close()
            except Exception:
                logging.exception('Provider cleanup failed while invalidating evaluator')
            else:
                self._provider = None

    def _evaluate(self, request: EvaluationRequest, operating_point_devices=(), plan=None) -> JacobianResult:
        center, metrics = request.center, request.metrics
        parameters = request.parameters
        self._start(center)
        # Check center and every possible configured probe before touching solver
        # inputs. Domain rejection leaves an existing healthy worker available.
        try:
            for state in chain((center,), request.probes.values()):
                self._provider.validate_state(dict(state))
        except ValueError:
            raise
        except BaseException:
            self._invalidate()
            raise
        started = time.perf_counter()
        groups = 0
        raw_state = None

        def checked(values, rows):
            if not isinstance(values, Mapping) or set(rows)-values.keys():
                raise ValueError('Performance provider omitted requested metrics')
            return {m: None if values[m] is None else finite_real(values[m], m) for m in rows}

        def performance(state, rows=metrics):
            nonlocal groups, raw_state
            values = self._provider.performance(dict(state))
            groups += 1
            self._stats['solver_groups'] += 1
            raw_state = dict(state)
            return checked(values, rows)

        def native(state, columns, rows):
            nonlocal groups, raw_state
            result = self._provider.native(dict(state), columns, rows)
            groups += 1
            self._stats['solver_groups'] += 1
            raw_state = dict(state)
            return result

        try:
            probe_batch = probe_performance = None
            isolated = self._probe_workers is not None and request.method == 'finite_difference'
            center_plan, probes = None, {}
            if self._plan_request is not None:
                select = getattr(self._provider, 'select_plan', None)
                if not callable(select):
                    raise TypeError('Planned provider requires select_plan')
                center_plan, probes = plan
                select(center_plan)

                if probes and not isolated:
                    def probe_performance(key, state):
                        rows, probe_plan = probes[key]
                        select(probe_plan)
                        return performance(state, rows)

            if isolated:
                # Independent batches keep the center's raw result intact. No
                # worker calls select_plan or mutates the serial solver session.
                def solve(key):
                    rows, probe_plan = probes.get(key, (metrics, center_plan))
                    values = self._provider.performance_probe(key, request.probes[key], probe_plan)
                    return checked(values, rows)

                def probe_batch(keys):
                    nonlocal groups
                    responses = isolated_probes(solve, keys, self._probe_workers)
                    groups += len(responses)
                    self._stats['solver_groups'] += len(responses)
                    return responses

            if parameters:
                result = SensitivityEvaluator(performance, native).evaluate_prepared(
                    request, probe_performance=probe_performance, probe_batch=probe_batch)
            else:
                result = JacobianResult(performance(center), {m: {} for m in metrics},
                                        {m: {} for m in metrics}, 'performance')
            restore_started = time.perf_counter()
            self._provider.restore(dict(center))
            restore_seconds = time.perf_counter()-restore_started
            validate_result(result, metrics, request.parameters_by_metric or parameters)
            result = deepcopy(result)
            snapshot = self._provider.snapshot()
            if not isinstance(snapshot, dict):
                raise TypeError('Provider snapshot must be a JSON-compatible dictionary')
            digest(snapshot)
            result.metadata.update(definition_id=self._identity, circuit=self.definition.name,
                revision=self.definition.revision, source_identity=self.definition.source_identity,
                state=dict(center), state_id=digest(center), metrics=metrics, parameters=parameters,
                metric_units={m: self._metrics[m].unit for m in metrics},
                metric_status={m: 'available' if result.values[m] is not None else 'unavailable' for m in metrics},
                parameter_units={p: self._parameters[p].unit for p in parameters},
                metric_definitions={m: self._metrics[m].definition for m in metrics},
                solver_groups=groups, provider=deepcopy(snapshot),
                initialization_seconds=self._initialization_seconds,
                seconds=time.perf_counter()-started, restore_seconds=restore_seconds,
                restored_input_state=True, raw_result_state=raw_state,
                request_index=self._stats['requests_completed'])
            if request.parameters_by_metric:
                result.metadata['parameters_by_metric'] = dict(request.parameters_by_metric)
            if operating_point_devices:
                from .operating_point import collect_operating_points
                result.metadata.update(collect_operating_points(result.metadata, operating_point_devices))
            self._stats['requests_completed'] += 1
            return result
        except BaseException:
            self._stats['requests_failed'] += 1
            self._invalidate()
            raise

    def _compile(self, request, devices):
        if self._plan_request is None:
            if request.parameters_by_metric:
                raise ValueError('This recipe does not support sparse requests')
            return None
        center = self._plan_request(request, tuple(devices))
        probes = {}
        if request.parameters_by_metric and request.probes:
            # One pair of perturbations per shared physical coordinate. Each
            # perturbation needs only the outputs that depend on that column.
            for key, state in request.probes.items():
                rows = tuple(m for m, row in request.parameters_by_metric.items() if key[0] in row)
                probe = replace(request, center=state, metrics=rows, parameters=(), parameters_by_metric=None,
                                directions={}, schemes={}, steps={}, probes={}, fallback=None)
                probes[key] = rows, self._plan_request(probe, ())
        return center, probes

    def evaluate(self, state=None, *, metrics=None, parameters=(), method='native_chain', probe_bounds=None):
        """Empty parameters requests values only; derivatives use configured steps."""
        return self.evaluate_many([{} if state is None else state], metrics=metrics,
                                  parameters=parameters, method=method, probe_bounds=probe_bounds)[0]

    def evaluate_many(self, states, *, metrics=None, parameters=(), method='native_chain',
                      operating_point_devices=(), probe_bounds=None):
        """Ordered sequential batch, no hidden concurrency or retry after failure."""
        if isinstance(states, (str, Mapping)):
            raise ValueError('Batch must be a sequence of states')
        if operating_point_devices and parameters:
            raise ValueError('Operating-point extraction requires a performance-only request')
        with self._lock:
            if self._phase in ('closed', 'failed'):
                raise RuntimeError('Evaluator is '+self._phase+'; create a new owner explicitly')
            requests = prepare_batch(self.definition, states, metrics, parameters, method,
                                     probe_bounds=probe_bounds)
            # Compile all plans before allocating any solver in the batch.
            plans = [self._compile(req, operating_point_devices) for req in requests]
            return [self._evaluate(req, operating_point_devices, plan)
                    for req, plan in zip(requests, plans)]

    def get_stats_snapshot(self):
        with self._lock:
            return {**self._stats, 'phase': self._phase, 'initialization_seconds': self._initialization_seconds}

    def close(self):
        with self._lock:
            if self._phase != 'closed':
                try:
                    if self._provider is not None:
                        self._provider.close()
                except BaseException:
                    self._phase = 'failed'
                    raise
                self._phase = 'closed'

    def __enter__(self):
        if self._phase in ('closed', 'failed'):
            raise RuntimeError('Evaluator is '+self._phase)
        return self

    def __exit__(self, *exc):
        if exc[0] is None:
            self.close()
        else:
            try:
                self.close()
            except Exception:
                logging.exception('Provider cleanup failed while propagating request failure')
