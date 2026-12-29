"""Directional probe planning and evaluation of prevalidated stencils."""

from ..core.definition import STENCIL_OFFSETS
from ..core.request import EvaluationRequest
from ..core.values import finite_real
from ._numeric import positive_step
from .finite_difference import central_difference, forward_difference_second_order


def prepare_directions(state, directions, metrics, method, steps, fallback, schemes):
    """The standalone numerical API accepts arbitrary linear combinations."""
    if method not in ("finite_difference", "native_chain"):
        raise ValueError("Only finite_difference and native_chain are supported")
    if fallback not in (None, "finite_difference") or (fallback and method != "native_chain"):
        raise ValueError("Only native_chain can explicitly fall back to finite_difference")
    state = {name: finite_real(v, name) for name, v in state.items()}
    if not state or any(not isinstance(n, str) or not n for n in state):
        raise ValueError("State needs nonempty physical parameter names")
    if isinstance(metrics, str):
        raise ValueError("metrics must be a sequence")
    metrics = tuple(metrics)
    if not metrics or len(set(metrics)) != len(metrics) or any(not isinstance(m, str) or not m for m in metrics):
        raise ValueError("Metrics must be nonempty and unique")
    if not directions or any(not isinstance(n, str) or not n for n in directions):
        raise ValueError("Directions must have nonempty names")
    directions = {n: {p: finite_real(c, n+":"+p) for p, c in row.items()} for n, row in directions.items()}
    for row in directions.values():
        if not row or set(row)-state.keys() or not any(row.values()):
            raise ValueError("Direction needs nonzero coefficients of known state parameters")
    parameters = tuple(dict.fromkeys(p for row in directions.values() for p, c in row.items() if c))
    needs_stencils = method == "finite_difference" or fallback is not None
    probes = {}
    if needs_stencils:
        if steps is None or set(steps) != set(directions):
            raise ValueError("A positive physical-coordinate step is required for each direction")
        steps = {n: positive_step(h) for n, h in steps.items()}
        schemes = dict.fromkeys(directions, "central") if schemes is None else dict(schemes)
        if set(schemes) != set(directions) or any(s not in STENCIL_OFFSETS for s in schemes.values()):
            raise ValueError("Each direction needs a central, forward or backward stencil")
        for name, row in directions.items():
            offsets = STENCIL_OFFSETS[schemes[name]]
            for offset in offsets:
                probe = {p: finite_real(v+offset*steps[name]*row.get(p, 0.), p) for p, v in state.items()}
                if any(c and probe[p] == state[p] for p, c in row.items()):
                    raise ValueError("Difference step is below state floating-point resolution")
                probes[name, offset] = probe
            if all(probes[name, offsets[0]][p] == probes[name, offsets[1]][p] for p in row):
                raise ValueError("Difference stencil collapses at state floating-point resolution")
    elif steps is not None or schemes is not None:
        raise ValueError("Difference steps/schemes require finite_difference or explicit fallback")
    return EvaluationRequest(
        center=state, metrics=metrics, parameters=parameters, method=method,
        directions=directions, fallback=fallback, steps=steps or {}, schemes=schemes or {}, probes=probes,
    )


def fill_missing(request, performance, result, provenance, reasons, *, probe_performance=None, probe_batch=None):
    """Use each prepared probe at most once, across all requested metrics."""
    directions, metrics = request.directions, request.metrics
    method, fallback = request.method, request.fallback
    steps, schemes, probes = request.steps, request.schemes, request.probes
    # One full-state stencil per needed coordinate serves every missing metric.
    needed = {n for m in metrics for n, status in result.status[m].items() if status != "complete"}
    keys = tuple(key for key in probes if key[0] in needed)
    if probe_batch and keys:
        responses = probe_batch(keys)
        if tuple(responses) != keys:
            raise ValueError('Difference probes do not match the prepared stencil')
    else:
        responses = {key: (probe_performance(key, probes[key]) if probe_performance else performance(probes[key]))
                     for key in keys}
    for row in responses.values():
        for m in metrics:
            if row.get(m) is not None:
                finite_real(row[m], m)
    stencil_jacobian = {m: {} for m in metrics}
    for metric in metrics:
        for name in result.status[metric]:
            if name not in needed:
                continue
            offsets = STENCIL_OFFSETS[schemes[name]]
            a, z = (responses[name, i].get(metric) for i in offsets)
            available = result.values[metric] is not None and a is not None and z is not None
            value = None
            if available:
                if schemes[name] == "central":
                    value = central_difference(a, z, steps[name])
                else:
                    sign = 1 if schemes[name] == "forward" else -1
                    value = sign*forward_difference_second_order(result.values[metric], a, z, steps[name])
            stencil_jacobian[metric][name] = value
            if result.status[metric][name] == "complete":
                continue
            result.jacobian[metric][name] = value
            result.status[metric][name] = "complete" if available else "unavailable_metric_or_stencil"
            provenance[metric][name] = "finite_difference" if available else None
    result.metadata.update(state_evaluations=(1 if method == "finite_difference" else 0)+len(responses),
        steps=steps, schemes=schemes, fallback=fallback, fallback_reasons=reasons,
        stencil_jacobian=stencil_jacobian,
        stencil_responses=[{"direction": n, "sign": offset, "metrics": {m: row.get(m) for m in metrics if n in result.status[m]}}
                           for (n, offset), row in responses.items()])
