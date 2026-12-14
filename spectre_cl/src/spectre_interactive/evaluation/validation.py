"""Validate a complete service request or prepare a low-level evaluation."""

from collections.abc import Mapping

from ..core.definition import CircuitDefinition, STENCIL_OFFSETS
from ..core.request import EvaluationRequest
from ..core.values import axis_names


def validate_service_request(definition, state, *, sensitivity, parameters, method,
                             operating_point_devices, enabled, default_method):
    """Enforce the public service contract before dispatch to a provider."""
    if type(sensitivity) is not bool:
        raise TypeError('sensitivity must be an explicit boolean')
    if sensitivity and not enabled:
        raise ValueError('This owner was opened for performance only')
    if sensitivity != bool(parameters):
        raise ValueError('Sensitivity requests require columns; performance requests forbid columns')
    method = method or default_method
    if sensitivity and method == 'native_chain' and default_method != 'native_chain':
        raise ValueError('This owner was prepared for finite differences, not native derivatives')
    if not isinstance(state, Mapping) or set(state) != {p.name for p in definition.parameters}:
        raise ValueError('Submit a complete physical parameter state')
    if (not isinstance(operating_point_devices, (tuple, list))
            or any(not isinstance(name, str) or not name for name in operating_point_devices)
            or len(set(operating_point_devices)) != len(operating_point_devices)):
        raise ValueError('Operating-point devices must be unique names')
    if operating_point_devices and sensitivity:
        raise ValueError('Operating-point extraction requires a performance-only request')
    return method


def prepare_request(definition: CircuitDefinition, state, metrics, parameters, method) -> EvaluationRequest:
    """Resolve omitted low-level values and check every stencil before startup."""
    specs = {p.name: p for p in definition.parameters}
    if method not in ('native_chain', 'finite_difference'):
        raise ValueError('Only native_chain and finite_difference are supported')
    if not isinstance(state, Mapping) or set(state)-specs.keys():
        raise ValueError('State must map known physical parameters to numbers')
    center = {name: spec.check(state.get(name, spec.default)) for name, spec in specs.items()}
    if definition.derivative_capabilities:
        metrics, parameters = definition.validate_request(metrics=metrics, parameters=parameters, method=method)
    else:
        metrics = axis_names(tuple(m.name for m in definition.metrics) if metrics is None else metrics, 'metrics')
        parameters = axis_names(parameters, 'parameters', empty=True)
        if set(metrics)-{m.name for m in definition.metrics} or set(parameters)-specs.keys():
            raise ValueError('Unknown metric/derivative parameter')
    fallback = definition.fallback if method == 'native_chain' else None
    steps, schemes, probes = {}, {}, {}
    for name in parameters:
        spec = specs[name]
        if spec.difference is None:
            raise ValueError('No derivative policy configured: '+name)
        if method == 'finite_difference' or fallback:
            step, scheme, values = spec.stencil(center[name])
            steps[name], schemes[name] = step, scheme
            for offset, value in zip(STENCIL_OFFSETS[scheme], values):
                probes[name, offset] = {**center, name: value}
    return EvaluationRequest(
        center=center, metrics=metrics, parameters=parameters, method=method,
        directions={name: {name: 1.} for name in parameters}, fallback=fallback,
        steps=steps, schemes=schemes, probes=probes,
    )
