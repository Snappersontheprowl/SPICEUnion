"""Fixed physical-state evaluation; providers own circuit preparation and physics."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import json
import logging
import math
from numbers import Real
import re
import threading
import time
from typing import Protocol

from .sensitivity.evaluator import JacobianResult, SensitivityEvaluator, validate_result


def _real(value, label):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(label+' must be finite and real')
    return float(value)


def _names(values, label, *, empty=False):
    if not isinstance(values, (list, tuple)):
        raise ValueError(label+' must be an ordered list or tuple')
    names = tuple(values)
    if (not names and not empty) or any(not isinstance(n, str) or not re.fullmatch(
            r'[A-Za-z_][A-Za-z0-9_]*', n) for n in names) or len(set(names)) != len(names):
        raise ValueError(label+' must contain unique valid names')
    return names


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class DifferencePolicy:
    absolute_step: float = 0.
    relative_step: float = 0.
    scheme: str = 'central'

    def __post_init__(self):
        for key in ('absolute_step', 'relative_step'):
            object.__setattr__(self, key, _real(getattr(self, key), key))
        if min(self.absolute_step, self.relative_step) < 0 or not max(self.absolute_step, self.relative_step):
            raise ValueError('Difference policy requires a positive step')
        if self.scheme not in ('central', 'forward', 'backward', 'auto'):
            raise ValueError('Unknown difference scheme')


@dataclass(frozen=True)
class ParameterSpec:
    name: str
    unit: str
    default: float
    kind: str = 'design'
    lower: float | None = None
    upper: float | None = None
    difference: DifferencePolicy | None = None

    def __post_init__(self):
        _names((self.name,), 'Parameter')
        if not isinstance(self.unit, str) or not self.unit or self.kind not in ('design', 'process', 'condition'):
            raise ValueError('Parameter needs a unit and design/process/condition kind')
        for key in ('default', 'lower', 'upper'):
            if getattr(self, key) is not None:
                object.__setattr__(self, key, _real(getattr(self, key), self.name+':'+key))
        if self.difference is not None and not isinstance(self.difference, DifferencePolicy):
            raise TypeError('difference must be DifferencePolicy or None')
        if self.default is None or (self.lower is not None and self.upper is not None and self.lower > self.upper):
            raise ValueError('Invalid parameter default/bounds')
        self.check(self.default)

    def check(self, value):
        value = _real(value, self.name)
        if (self.lower is not None and value < self.lower) or (self.upper is not None and value > self.upper):
            raise ValueError('Parameter outside configured bounds: '+self.name)
        return value

    def stencil(self, value):
        value = self.check(value)
        policy = self.difference
        if policy is None:
            raise ValueError('No derivative policy configured: '+self.name)
        step = _real(max(policy.absolute_step, abs(value)*policy.relative_step), self.name+':step')
        if step <= 0:
            raise ValueError('Difference step must be positive: '+self.name)
        candidates = ('central', 'forward', 'backward') if policy.scheme == 'auto' else (policy.scheme,)
        for scheme in candidates:
            probes = []
            for offset in {'central': (-1, 1), 'forward': (1, 2), 'backward': (-1, -2)}[scheme]:
                try:
                    probe = self.check(value+offset*step)
                except ValueError:
                    break
                if probe == value:
                    raise ValueError('Difference step below floating-point resolution: '+self.name)
                probes.append(probe)
            if len(probes) == 2:
                return step, scheme, probes
        raise ValueError('Difference stencil outside configured bounds: '+self.name)


@dataclass(frozen=True)
class MetricSpec:
    name: str
    unit: str
    definition: str

    def __post_init__(self):
        _names((self.name,), 'Metric')
        if any(not isinstance(v, str) or not v.strip() for v in (self.unit, self.definition)):
            raise ValueError('Metric needs a unit and measurement definition')


@dataclass(frozen=True)
class DerivativeCapability:
    """Published candidate pairs, not an assertion of numerical accuracy."""

    method: str
    parameters: tuple[str, ...]
    metrics: tuple[str, ...]
    quality: tuple[str, ...]

    def __post_init__(self):
        if self.method not in ('native_chain', 'finite_difference'):
            raise ValueError('Unknown derivative capability method')
        for key in ('parameters', 'metrics', 'quality'):
            object.__setattr__(self, key, _names(getattr(self, key), 'Capability '+key))


@dataclass(frozen=True)
class CircuitDefinition:
    name: str
    revision: str
    source_identity: str
    parameters: tuple[ParameterSpec, ...]
    metrics: tuple[MetricSpec, ...]
    scope: str
    fallback: str | None = None
    derivative_capabilities: tuple[DerivativeCapability, ...] = ()

    def __post_init__(self):
        if any(not isinstance(v, str) or not v.strip() for v in (self.name, self.revision, self.scope)):
            raise ValueError('Circuit name, revision and scope must be explicit')
        if not isinstance(self.source_identity, str) or not re.fullmatch('[0-9a-f]{64}', self.source_identity):
            raise ValueError('source_identity must identify the source bundle with SHA256')
        for key, cls in (('parameters', ParameterSpec), ('metrics', MetricSpec)):
            rows = tuple(getattr(self, key))
            if any(not isinstance(row, cls) for row in rows):
                raise TypeError('Invalid definition '+key)
            _names(tuple(row.name for row in rows), key)
            object.__setattr__(self, key, rows)
        if self.fallback not in (None, 'finite_difference'):
            raise ValueError('Only explicit finite_difference fallback is supported')
        capabilities = tuple(self.derivative_capabilities)
        parameters = {p.name: p for p in self.parameters}
        metrics = {m.name for m in self.metrics}
        pairs = set()
        for capability in capabilities:
            if not isinstance(capability, DerivativeCapability):
                raise TypeError('Invalid derivative capability')
            if (set(capability.metrics)-metrics or set(capability.parameters)-parameters.keys()
                    or any(parameters[n].difference is None for n in capability.parameters)):
                raise ValueError('Capability refers to unknown or non-derivative axes')
            block = {(capability.method, m, p) for m in capability.metrics for p in capability.parameters}
            if pairs & block:
                raise ValueError('Overlapping derivative capabilities')
            pairs.update(block)
        object.__setattr__(self, 'derivative_capabilities', capabilities)

    def validate_request(self, *, metrics=None, parameters=(), method='native_chain'):
        """Validate named selections without owning a solver or a runtime state."""
        if method not in ('native_chain', 'finite_difference'):
            raise ValueError('Unknown derivative method')
        rows = _names(tuple(m.name for m in self.metrics) if metrics is None else metrics, 'metrics')
        columns = _names(parameters, 'parameters', empty=True)
        if set(rows)-{m.name for m in self.metrics} or set(columns)-{p.name for p in self.parameters}:
            raise ValueError('Unknown metric/derivative parameter')
        supported = {(c.method, m, p) for c in self.derivative_capabilities for m in c.metrics for p in c.parameters}
        if any((method, m, p) not in supported for m in rows for p in columns):
            raise ValueError('Requested derivative capability is not published')
        return rows, columns

    @property
    def fingerprint(self):
        return _digest(asdict(self))


class CircuitProvider(Protocol):
    """Factory returns an owned provider, already prepared for the initial state.

    validate_state is side-effect free and checks the prepared physical domain.
    snapshot returns JSON-compatible identity/cost/raw-state metadata, not results
    that depend on later reads of overwritten raw files. Factory failures must
    clean up resources before raising. Other failures are closed by the evaluator.
    """

    def validate_state(self, state: dict) -> None: ...
    def performance(self, state: dict) -> dict: ...
    def native(self, state: dict, parameters: tuple, metrics: tuple) -> JacobianResult: ...
    def restore(self, state: dict) -> None: ...
    def snapshot(self) -> dict: ...
    def close(self) -> None: ...


class CircuitEvaluator:
    """Lazy single-worker service; a whole request owns update/solve/read/restore."""

    def __init__(self, definition: CircuitDefinition, provider_factory):
        if not isinstance(definition, CircuitDefinition) or not callable(provider_factory):
            raise TypeError('CircuitDefinition and provider factory are required')
        self._definition = definition
        self._factory = provider_factory
        self._parameters = {p.name: p for p in definition.parameters}
        self._metrics = {m.name: m for m in definition.metrics}
        self._identity = definition.fingerprint
        self._provider = None
        self._lock = threading.RLock()
        self._phase = 'idle'
        self._stats = dict(provider_starts=0, requests_completed=0, requests_failed=0, solver_groups=0)
        self._initialization_seconds = 0.

    @property
    def definition(self):
        return self._definition

    def _request(self, state, metrics, parameters, method):
        if self._phase in ('closed', 'failed'):
            raise RuntimeError('Evaluator is '+self._phase+'; create a new owner explicitly')
        if method not in ('native_chain', 'finite_difference'):
            raise ValueError('Only native_chain and finite_difference are supported')
        if not isinstance(state, Mapping) or set(state)-self._parameters.keys():
            raise ValueError('State must map known physical parameters to numbers')
        center = {name: spec.check(state.get(name, spec.default)) for name, spec in self._parameters.items()}
        metrics = _names(tuple(self._metrics) if metrics is None else metrics, 'metrics')
        parameters = _names(parameters, 'parameters', empty=True)
        if set(metrics)-self._metrics.keys() or set(parameters)-self._parameters.keys():
            raise ValueError('Unknown metric/derivative parameter')
        if self.definition.derivative_capabilities:
            self.definition.validate_request(metrics=metrics, parameters=parameters, method=method)
        steps, schemes, probes = {}, {}, []
        for name in parameters:
            spec = self._parameters[name]
            if spec.difference is None:
                raise ValueError('No derivative policy configured: '+name)
            if method == 'finite_difference' or self.definition.fallback:
                step, scheme, values = spec.stencil(center[name])
                steps[name], schemes[name] = step, scheme
                probes.extend({**center, name: value} for value in values)
        return center, metrics, parameters, method, steps, schemes, probes

    def _start(self, center):
        if self._provider is not None:
            return
        started = time.perf_counter()
        try:
            self._provider = self._factory(dict(center))
            for method in ('validate_state', 'performance', 'native', 'restore', 'snapshot', 'close'):
                if not callable(getattr(self._provider, method, None)):
                    raise TypeError('Provider missing method: '+method)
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

    def _evaluate(self, request):
        center, metrics, parameters, method, steps, schemes, probes = request
        self._start(center)
        # Check center and every possible configured probe before touching solver
        # inputs. Domain rejection leaves an existing healthy worker available.
        try:
            for state in (center, *probes):
                self._provider.validate_state(dict(state))
        except ValueError:
            raise
        except BaseException:
            self._invalidate()
            raise
        started = time.perf_counter()
        groups = 0
        raw_state = None

        def performance(state):
            nonlocal groups, raw_state
            values = self._provider.performance(dict(state))
            groups += 1
            self._stats['solver_groups'] += 1
            raw_state = dict(state)
            if not isinstance(values, Mapping) or set(metrics)-values.keys():
                raise ValueError('Performance provider omitted requested metrics')
            return {m: None if values[m] is None else _real(values[m], m) for m in metrics}

        def native(state, columns, rows):
            nonlocal groups, raw_state
            result = self._provider.native(dict(state), columns, rows)
            groups += 1
            self._stats['solver_groups'] += 1
            raw_state = dict(state)
            return result

        try:
            if parameters:
                fallback = self.definition.fallback if method == 'native_chain' else None
                result = SensitivityEvaluator(performance, native).evaluate(center,
                    {name: {name: 1.} for name in parameters}, metrics, method=method,
                    steps=steps or None, schemes=schemes or None, fallback=fallback)
            else:
                result = JacobianResult(performance(center), {m: {} for m in metrics},
                                        {m: {} for m in metrics}, 'performance')
            restore_started = time.perf_counter()
            self._provider.restore(dict(center))
            restore_seconds = time.perf_counter()-restore_started
            validate_result(result, metrics, parameters)
            result = deepcopy(result)
            snapshot = self._provider.snapshot()
            if not isinstance(snapshot, dict):
                raise TypeError('Provider snapshot must be a JSON-compatible dictionary')
            _digest(snapshot)
            result.metadata.update(definition_id=self._identity, circuit=self.definition.name,
                revision=self.definition.revision, source_identity=self.definition.source_identity,
                state=dict(center), state_id=_digest(center), metrics=metrics, parameters=parameters,
                metric_units={m: self._metrics[m].unit for m in metrics},
                metric_status={m: 'available' if result.values[m] is not None else 'unavailable' for m in metrics},
                parameter_units={p: self._parameters[p].unit for p in parameters},
                metric_definitions={m: self._metrics[m].definition for m in metrics},
                solver_groups=groups, provider=deepcopy(snapshot),
                initialization_seconds=self._initialization_seconds,
                seconds=time.perf_counter()-started, restore_seconds=restore_seconds,
                restored_input_state=True, raw_result_state=raw_state,
                request_index=self._stats['requests_completed'])
            self._stats['requests_completed'] += 1
            return result
        except BaseException:
            self._stats['requests_failed'] += 1
            self._invalidate()
            raise

    def evaluate(self, state=None, *, metrics=None, parameters=(), method='native_chain'):
        """Empty parameters requests values only; derivatives use configured steps."""
        with self._lock:
            return self._evaluate(self._request({} if state is None else state, metrics, parameters, method))

    def evaluate_many(self, states, *, metrics=None, parameters=(), method='native_chain'):
        """Ordered sequential batch, no hidden concurrency or retry after failure."""
        if isinstance(states, (str, Mapping)):
            raise ValueError('Batch must be a sequence of states')
        with self._lock:
            requests = [self._request(state, metrics, parameters, method) for state in states]
            return [self._evaluate(request) for request in requests]

    def get_stats_snapshot(self):
        with self._lock:
            return {**self._stats, 'phase': self._phase, 'initialization_seconds': self._initialization_seconds}

    def close(self):
        with self._lock:
            if self._phase != 'closed':
                try:
                    if self._provider is not None:
                        self._provider.close()
                finally:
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
