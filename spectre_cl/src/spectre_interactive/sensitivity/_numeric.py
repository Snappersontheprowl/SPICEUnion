"""Strict scalar validation shared by derivative calculations."""

import math
from numbers import Complex, Real


def finite_scalar(value, name):
    if isinstance(value, bool) or not isinstance(value, Complex):
        raise ValueError(f"{name} must be a finite numeric scalar")
    number = float(value) if isinstance(value, Real) else complex(value)
    if not (math.isfinite(number.real) and math.isfinite(number.imag)):
        raise ValueError(f"{name} must be finite")
    return number


def positive_step(value):
    value = finite_scalar(value, "step")
    if isinstance(value, complex) or value <= 0:
        raise ValueError("step must be finite, real and positive")
    return value


def finite_sum(values):
    values = list(values)
    if any(isinstance(value, complex) for value in values):
        total = complex(math.fsum(value.real for value in values),
                        math.fsum(value.imag for value in values))
    else:
        total = math.fsum(values)
    return finite_scalar(total, "derivative sum")
