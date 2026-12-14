"""Immutable circuit declarations. Reading these types needs no simulator."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from types import MappingProxyType

from .values import axis_names, digest, finite_real


STENCIL_OFFSETS = MappingProxyType({"central": (-1, 1), "forward": (1, 2), "backward": (-1, -2)})


@dataclass(frozen=True)
class DifferencePolicy:
    absolute_step: float = 0.
    relative_step: float = 0.
    scheme: str = 'central'

    def __post_init__(self):
        for key in ('absolute_step', 'relative_step'):
            object.__setattr__(self, key, finite_real(getattr(self, key), key))
        if min(self.absolute_step, self.relative_step) < 0 or not max(self.absolute_step, self.relative_step):
            raise ValueError('Difference policy requires a positive step')
        if self.scheme != 'auto' and self.scheme not in STENCIL_OFFSETS:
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
        axis_names((self.name,), 'Parameter')
        if not isinstance(self.unit, str) or not self.unit or self.kind not in ('design', 'process', 'condition'):
            raise ValueError('Parameter needs a unit and design/process/condition kind')
        for key in ('default', 'lower', 'upper'):
            if getattr(self, key) is not None:
                object.__setattr__(self, key, finite_real(getattr(self, key), self.name+':'+key))
        if self.difference is not None and not isinstance(self.difference, DifferencePolicy):
            raise TypeError('difference must be DifferencePolicy or None')
        if self.default is None or (self.lower is not None and self.upper is not None and self.lower > self.upper):
            raise ValueError('Invalid parameter default/bounds')
        self.check(self.default)

    def check(self, value):
        value = finite_real(value, self.name)
        if (self.lower is not None and value < self.lower) or (self.upper is not None and value > self.upper):
            raise ValueError('Parameter outside configured bounds: '+self.name)
        return value

    def stencil(self, value):
        value = self.check(value)
        policy = self.difference
        if policy is None:
            raise ValueError('No derivative policy configured: '+self.name)
        step = finite_real(max(policy.absolute_step, abs(value)*policy.relative_step), self.name+':step')
        if step <= 0:
            raise ValueError('Difference step must be positive: '+self.name)
        candidates = STENCIL_OFFSETS if policy.scheme == 'auto' else (policy.scheme,)
        for scheme in candidates:
            probes = []
            for offset in STENCIL_OFFSETS[scheme]:
                try:
                    probe = self.check(value+offset*step)
                except ValueError:
                    break
                if probe == value:
                    raise ValueError('Difference step below floating-point resolution: '+self.name)
                probes.append(probe)
            if len(probes) == 2:
                if probes[0] == probes[1]:
                    raise ValueError('Difference stencil collapses at state floating-point resolution')
                return step, scheme, probes
        raise ValueError('Difference stencil outside configured bounds: '+self.name)


@dataclass(frozen=True)
class MetricSpec:
    name: str
    unit: str
    definition: str

    def __post_init__(self):
        axis_names((self.name,), 'Metric')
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
            object.__setattr__(self, key, axis_names(getattr(self, key), 'Capability '+key))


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
            axis_names(tuple(row.name for row in rows), key)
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
        rows = axis_names(tuple(m.name for m in self.metrics) if metrics is None else metrics, 'metrics')
        columns = axis_names(parameters, 'parameters', empty=True)
        if set(rows)-{m.name for m in self.metrics} or set(columns)-{p.name for p in self.parameters}:
            raise ValueError('Unknown metric/derivative parameter')
        supported = {(c.method, m, p) for c in self.derivative_capabilities for m in c.metrics for p in c.parameters}
        if any((method, m, p) not in supported for m in rows for p in columns):
            raise ValueError('Requested derivative capability is not published')
        return rows, columns

    @property
    def fingerprint(self):
        return digest(asdict(self))
