"""Validate a complete service request or prepare a low-level evaluation."""

from collections.abc import Mapping

from ..core.definition import CircuitDefinition, STENCIL_OFFSETS
from ..core.request import EvaluationRequest, PhysicalProbes
from ..core.values import parameter_axes


def batch_ids(sample_ids, count):
    """Use positional IDs by default. Repeating an input is valid, repeating its ID is not."""
    if sample_ids is None:
        return tuple(range(count))
    if not isinstance(sample_ids, (list, tuple)) or len(sample_ids) != count:
        raise ValueError('Provide one sample ID per state')
    ids = tuple(sample_ids)
    if any(type(k) is not int and not (isinstance(k, str) and k.strip()) for k in ids):
        raise ValueError('Sample IDs must be integers or nonempty strings')
    if len(set(ids)) != count:
        raise ValueError('Duplicate sample ID')
    return ids


def select_samples(samples, sample_ids, only_ids):
    """Select explicitly requested IDs without renumbering rows or changing input order."""
    if isinstance(samples, (str, bytes, Mapping)):
        raise ValueError('Expected a sequence of samples')
    rows = list(samples)
    ids = batch_ids(sample_ids, len(rows))
    if only_ids is None:
        return rows, ids
    if not isinstance(only_ids, (list, tuple)):
        raise ValueError('Expected a sequence of sample IDs to select')
    selected = set(batch_ids(only_ids, len(only_ids)))
    if not selected.issubset(ids):
        raise ValueError('Unknown sample ID in only_ids')
    indices = [i for i, key in enumerate(ids) if key in selected]
    return [rows[i] for i in indices], tuple(ids[i] for i in indices)


def validate_service_request(*, sensitivity, parameters, method,
                             operating_point_devices, enabled, default_method):
    """Enforce the public service contract before dispatch to a provider."""
    if type(sensitivity) is not bool:
        raise TypeError('sensitivity must be an explicit boolean')
    if sensitivity and not enabled:
        raise ValueError('This owner was opened for performance only')
    if sensitivity != bool(parameters):
        raise ValueError('Sensitivity requests require columns; performance requests forbid columns')
    method = default_method if method is None else method
    if method not in ('native_chain', 'finite_difference'):
        raise ValueError('Unknown derivative method')
    if sensitivity and method == 'native_chain' and default_method != 'native_chain':
        raise ValueError('This owner was prepared for finite differences, not native derivatives')
    if (not isinstance(operating_point_devices, (tuple, list))
            or any(not isinstance(name, str) or not name for name in operating_point_devices)
            or len(set(operating_point_devices)) != len(operating_point_devices)):
        raise ValueError('Operating-point devices must be unique names')
    if operating_point_devices and sensitivity:
        raise ValueError('Operating-point extraction requires a performance-only request')
    return method


def complete_states(definition, states):
    """Require every physical key before the low-level default filling step."""
    if isinstance(states, (str, bytes, Mapping)):
        raise ValueError('Batch must be a sequence of states')
    names = {p.name for p in definition.parameters}
    for state in states:
        if not isinstance(state, Mapping) or state.keys() != names:
            raise ValueError('Submit a complete physical parameter state')
        yield state


def prepare_batch(definition: CircuitDefinition, states, metrics, parameters, method) -> list[EvaluationRequest]:
    """Resolve omitted low-level values and check every stencil before startup."""
    specs = {p.name: p for p in definition.parameters}
    if method not in ('native_chain', 'finite_difference'):
        raise ValueError('Only native_chain and finite_difference are supported')
    metrics, parameters, selected = parameter_axes(metrics, parameters, tuple(m.name for m in definition.metrics))
    if definition.derivative_capabilities:
        definition.validate_request(metrics=metrics, parameters=selected or parameters, method=method)
    elif set(metrics)-{m.name for m in definition.metrics} or set(parameters)-specs.keys():
        raise ValueError('Unknown metric/derivative parameter')
    fallback = definition.fallback if method == 'native_chain' else None
    for name in parameters:
        if specs[name].difference is None:
            raise ValueError('No derivative policy configured: '+name)
    return [_prepare_state(specs, state, metrics, parameters, method, fallback, selected) for state in states]


def _prepare_state(specs, state, metrics, parameters, method, fallback, selected):
    if not isinstance(state, Mapping) or set(state)-specs.keys():
        raise ValueError('State must map known physical parameters to numbers')
    center = {name: spec.check(state.get(name, spec.default)) for name, spec in specs.items()}
    steps, schemes, probes = {}, {}, {}
    if method == 'finite_difference' or fallback:
        for name in parameters:
            spec = specs[name]
            step, scheme, values = spec.stencil(center[name])
            steps[name], schemes[name] = step, scheme
            for offset, value in zip(STENCIL_OFFSETS[scheme], values):
                probes[name, offset] = value
    return EvaluationRequest(
        center=center, metrics=metrics, parameters=parameters, method=method,
        directions={name: {name: 1.} for name in parameters}, fallback=fallback,
        steps=steps, schemes=schemes, probes=PhysicalProbes(center, probes), parameters_by_metric=selected,
    )
