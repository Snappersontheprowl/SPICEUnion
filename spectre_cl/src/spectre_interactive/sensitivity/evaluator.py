"""Directional Jacobians with explicit, cell-selective difference fallback."""

from dataclasses import dataclass, field
from numbers import Real
import time

from ._numeric import finite_scalar, positive_step
from .finite_difference import central_difference, forward_difference_second_order
from .native_chain import combine_partials


@dataclass
class JacobianResult:
    values: dict
    jacobian: dict
    status: dict
    method: str
    metadata: dict = field(default_factory=dict)

    @property
    def complete(self):
        return all(v is not None for v in self.values.values()) and all(
            s == "complete" for row in self.status.values() for s in row.values())


def _real(value, name):
    if not isinstance(value, Real):
        raise ValueError(name+" must be real")
    return finite_scalar(value, name)


def validate_result(result, metrics, parameters):
    if not isinstance(result, JacobianResult):
        raise TypeError("Provider must return JacobianResult")
    if set(result.values) != set(metrics) or set(result.jacobian) != set(metrics) or set(result.status) != set(metrics):
        raise ValueError("Provider metric axes differ")
    for metric in metrics:
        if result.values[metric] is not None:
            _real(result.values[metric], metric)
        if set(result.jacobian[metric]) != set(parameters) or set(result.status[metric]) != set(parameters):
            raise ValueError("Provider parameter axes differ")
        for parameter in parameters:
            value, status = result.jacobian[metric][parameter], result.status[metric][parameter]
            if not isinstance(status, str) or not status:
                raise ValueError("Derivative status must be explicit")
            if status == "complete":
                _real(result.values[metric], metric)
                _real(value, metric+":"+parameter)
            elif value is not None:
                raise ValueError("Unavailable derivatives must be None, not a diagnostic value")


class SensitivityEvaluator:
    """Callbacks own physics; this service owns stencils and coordinate pullback.

    performance(state) returns named physical metrics. native(state, parameters,
    metrics) returns physical-coordinate derivatives with explicit statuses.
    Each named direction contains d(physical_parameter)/d(request_coordinate).
    No unit, probability scale, bound clipping or hidden difference fallback is inferred.
    Explicit fallback replaces unavailable directional derivatives, not model inputs.
    """

    def __init__(self, performance, native=None):
        self.performance, self.native = performance, native

    def evaluate(self, state, directions, metrics, *, method, steps=None, fallback=None, schemes=None):
        start = time.perf_counter()
        if method not in ("finite_difference", "native_chain"):
            raise ValueError("Only finite_difference and native_chain are supported")
        if fallback not in (None, "finite_difference") or (fallback and method != "native_chain"):
            raise ValueError("Only native_chain can explicitly fall back to finite_difference")
        state = {name: _real(v, name) for name, v in state.items()}
        if not state or any(not isinstance(n, str) or not n for n in state):
            raise ValueError("State needs nonempty physical parameter names")
        if isinstance(metrics, str):
            raise ValueError("metrics must be a sequence")
        metrics = tuple(metrics)
        if not metrics or len(set(metrics)) != len(metrics) or any(not isinstance(m, str) or not m for m in metrics):
            raise ValueError("Metrics must be nonempty and unique")
        if not directions or any(not isinstance(n, str) or not n for n in directions):
            raise ValueError("Directions must have nonempty names")
        directions = {n: {p: _real(c, n+":"+p) for p, c in row.items()} for n, row in directions.items()}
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
            if set(schemes) != set(directions) or any(s not in ("central", "forward", "backward") for s in schemes.values()):
                raise ValueError("Each direction needs a central, forward or backward stencil")
            for name, row in directions.items():
                offsets = {"central": (-1, 1), "forward": (1, 2), "backward": (-1, -2)}[schemes[name]]
                for offset in offsets:
                    probe = {p: _real(v+offset*steps[name]*row.get(p, 0.), p) for p, v in state.items()}
                    if any(c and probe[p] == state[p] for p, c in row.items()):
                        raise ValueError("Difference step is below state floating-point resolution")
                    probes[name, offset] = probe
                if all(probes[name, offsets[0]][p] == probes[name, offsets[1]][p] for p in row):
                    raise ValueError("Difference stencil collapses at state floating-point resolution")
        elif steps is not None or schemes is not None:
            raise ValueError("Difference steps/schemes require finite_difference or explicit fallback")
        if method == "native_chain":
            if self.native is None:
                raise ValueError("Native provider required")
            raw = self.native(dict(state), parameters, metrics)
            validate_result(raw, metrics, parameters)
            if raw.method != method:
                raise ValueError("Native provider method differs")
            jacobian, statuses = {}, {}
            for metric in metrics:
                jacobian[metric], statuses[metric] = {}, {}
                for name, coefficients in directions.items():
                    pulled = combine_partials(raw.jacobian[metric], coefficients)
                    jacobian[metric][name] = pulled.value
                    statuses[metric][name] = "complete" if pulled.complete else ";".join(
                        p+":"+raw.status[metric][p] for p in pulled.missing_terms)
            result = JacobianResult(dict(raw.values), jacobian, statuses, method,
                                    {"provider": raw.metadata, "physical_status": raw.status})
        else:
            center = self.performance(dict(state))
            values = {m: None if center.get(m) is None else _real(center[m], m) for m in metrics}
            result = JacobianResult(values,
                {m: dict.fromkeys(directions) for m in metrics},
                {m: dict.fromkeys(directions, "not_evaluated") for m in metrics}, method)
        provenance = {m: {n: "native_chain" if result.status[m][n] == "complete" else None
                          for n in directions} for m in metrics}
        reasons = {m: {n: result.status[m][n] for n in directions if result.status[m][n] != "complete"}
                   for m in metrics} if fallback else {}
        if needs_stencils:
            # One full-state stencil per needed coordinate serves every missing metric.
            needed = {n for n in directions if any(result.status[m][n] != "complete" for m in metrics)}
            responses = {key: self.performance(probe) for key, probe in probes.items() if key[0] in needed}
            for row in responses.values():
                for m in metrics:
                    if row.get(m) is not None:
                        _real(row[m], m)
            stencil_jacobian = {m: {} for m in metrics}
            for metric in metrics:
                for name in needed:
                    offsets = {"central": (-1, 1), "forward": (1, 2), "backward": (-1, -2)}[schemes[name]]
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
                stencil_responses=[{"direction": n, "sign": offset, "metrics": {m: row.get(m) for m in metrics}}
                                   for (n, offset), row in responses.items()])
        result.metadata['provenance'] = provenance
        result.metadata.update(seconds=time.perf_counter()-start, directions=directions,
                               derivative_definition="dy/dcoordinate; SI state; no response normalization")
        validate_result(result, metrics, tuple(directions))
        return result
