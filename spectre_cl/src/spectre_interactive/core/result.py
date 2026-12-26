"""Named physical values, derivatives and their availability contract."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from .values import finite_real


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


def validate_result(result, metrics, parameters):
    if not isinstance(result, JacobianResult):
        raise TypeError("Provider must return JacobianResult")
    if set(result.values) != set(metrics) or set(result.jacobian) != set(metrics) or set(result.status) != set(metrics):
        raise ValueError("Provider metric axes differ")
    sparse = isinstance(parameters, Mapping)
    if sparse and parameters.keys() != set(metrics):
        raise ValueError('Sparse derivative metrics differ')
    for metric in metrics:
        columns = parameters[metric] if sparse else parameters
        if result.values[metric] is not None:
            finite_real(result.values[metric], metric)
        if set(result.jacobian[metric]) != set(columns) or set(result.status[metric]) != set(columns):
            raise ValueError("Provider parameter axes differ")
        for parameter in columns:
            value, status = result.jacobian[metric][parameter], result.status[metric][parameter]
            if not isinstance(status, str) or not status:
                raise ValueError("Derivative status must be explicit")
            if status == "complete":
                finite_real(result.values[metric], metric)
                finite_real(value, metric+":"+parameter)
            elif value is not None:
                raise ValueError("Unavailable derivatives must be None, not a diagnostic value")
