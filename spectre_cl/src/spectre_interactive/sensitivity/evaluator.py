"""Directional Jacobians with explicit, cell-selective difference fallback."""

import time

from ..core.request import EvaluationRequest
from ..core.result import JacobianResult, validate_result
from ..core.values import finite_real
from .stencil import fill_missing, prepare_directions
from .native_chain import combine_partials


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
        request = prepare_directions(state, directions, metrics, method, steps, fallback, schemes)
        return self.evaluate_prepared(request)

    def evaluate_prepared(self, request: EvaluationRequest, *, probe_performance=None, probe_batch=None) -> JacobianResult:
        """Execute the exact states checked during preflight, including one-sided probes."""
        start = time.perf_counter()
        state, directions, metrics = request.center, request.directions, request.metrics
        method, parameters, fallback = request.method, request.parameters, request.fallback
        selected = request.parameters_by_metric
        axes = selected or dict.fromkeys(metrics, tuple(directions))
        if method == "native_chain":
            if self.native is None:
                raise ValueError("Native provider required")
            raw = self.native(dict(state), parameters, metrics)
            validate_result(raw, metrics, selected or parameters)
            if raw.method != method:
                raise ValueError("Native provider method differs")
            jacobian, statuses = {}, {}
            for metric in metrics:
                jacobian[metric], statuses[metric] = {}, {}
                for name in axes[metric]:
                    coefficients = directions[name]
                    pulled = combine_partials(raw.jacobian[metric], coefficients)
                    jacobian[metric][name] = pulled.value
                    statuses[metric][name] = "complete" if pulled.complete else ";".join(
                        p+":"+raw.status[metric][p] for p in pulled.missing_terms)
            result = JacobianResult(dict(raw.values), jacobian, statuses, method,
                                    {"provider": raw.metadata, "physical_status": raw.status})
        else:
            center = self.performance(dict(state))
            values = {m: None if center.get(m) is None else finite_real(center[m], m) for m in metrics}
            result = JacobianResult(values,
                {m: dict.fromkeys(axes[m]) for m in metrics},
                {m: dict.fromkeys(axes[m], "not_evaluated") for m in metrics}, method)
        provenance = {m: {n: "native_chain" if result.status[m][n] == "complete" else None
                          for n in axes[m]} for m in metrics}
        reasons = {m: {n: result.status[m][n] for n in axes[m] if result.status[m][n] != "complete"}
                   for m in metrics} if fallback else {}
        if request.probes:
            fill_missing(request, self.performance, result, provenance, reasons,
                         probe_performance=probe_performance, probe_batch=probe_batch)
        result.metadata['provenance'] = provenance
        result.metadata.update(seconds=time.perf_counter()-start, directions=directions,
                               derivative_definition="dy/dcoordinate; SI state; no response normalization")
        validate_result(result, metrics, axes)
        return result
