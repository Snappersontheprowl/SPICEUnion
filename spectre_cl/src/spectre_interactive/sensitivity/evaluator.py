"""Explicit directional Jacobians, with no perturbation-response or fallback mode."""

from dataclasses import dataclass, field
from numbers import Real
import time

from ._numeric import finite_scalar, positive_step
from .finite_difference import central_difference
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
        return all(s == "complete" for row in self.status.values() for s in row.values())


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
    """

    def __init__(self, performance, native=None):
        self.performance, self.native = performance, native

    def evaluate(self, state, directions, metrics, *, method, steps=None):
        start = time.perf_counter()
        if method not in ("finite_difference", "native_chain"):
            raise ValueError("Only finite_difference and native_chain are supported")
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
        if method == "native_chain":
            if steps is not None or self.native is None:
                raise ValueError("Native provider required; difference steps are not used")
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
            if steps is None or set(steps) != set(directions):
                raise ValueError("A positive physical-coordinate step is required for each direction")
            steps = {n: positive_step(h) for n, h in steps.items()}
            probes = []
            for name, row in directions.items():
                for sign in (-1, 1):
                    probe = {p: _real(v+sign*steps[name]*row.get(p, 0.), p) for p, v in state.items()}
                    if any(c and probe[p] == state[p] for p, c in row.items()):
                        raise ValueError("Difference step is below state floating-point resolution")
                    probes.append((name, sign, probe))
            center = self.performance(dict(state))
            values = {m: None if center.get(m) is None else _real(center[m], m) for m in metrics}
            responses = {(n, sign): self.performance(probe) for n, sign, probe in probes}
            jacobian, statuses = {}, {}
            for metric in metrics:
                jacobian[metric], statuses[metric] = {}, {}
                for name in directions:
                    minus, plus = (responses[name, sign].get(metric) for sign in (-1, 1))
                    available = values[metric] is not None and minus is not None and plus is not None
                    jacobian[metric][name] = central_difference(minus, plus, steps[name]) if available else None
                    statuses[metric][name] = "complete" if available else "unavailable_metric_or_stencil"
            result = JacobianResult(values, jacobian, statuses, method,
                                    {"state_evaluations": 1+len(probes), "steps": steps,
                                     "stencil_responses": [{"direction": n, "sign": sign,
                                          "metrics": {m: row.get(m) for m in metrics}}
                                          for (n, sign), row in responses.items()]})
        result.metadata.update(seconds=time.perf_counter()-start, directions=directions,
                               derivative_definition="dy/dcoordinate; SI state; no response normalization")
        validate_result(result, metrics, tuple(directions))
        return result
