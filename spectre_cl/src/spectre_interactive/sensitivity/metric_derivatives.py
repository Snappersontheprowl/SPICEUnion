"""Generic derivative rules; circuit names, endpoints and validity stay in profiles."""

import math

from ._numeric import finite_scalar


def slope_with_derivative(left, right, dleft, dright, span):
    """Value and parameter derivative of a slope over a fixed scan interval.

    The scan endpoints are constants with respect to the differentiated parameter.
    This is not the formula for an interval whose endpoints also move.
    """
    left, right, dleft, dright, span = [finite_scalar(v, "slope input")
                                      for v in (left, right, dleft, dright, span)]
    if isinstance(span, complex) or span == 0:
        raise ValueError("Fixed interval span must be real and nonzero")
    return (finite_scalar((right-left)/span, "slope"),
            finite_scalar((dright-dleft)/span, "slope derivative"))


def ratio_with_derivative(numerator, denominator, dnumerator, ddenominator, *, scale=1.):
    """Value and total derivative of scale * numerator / denominator."""
    numerator, denominator, dnumerator, ddenominator, scale = [
        finite_scalar(v, "ratio input")
        for v in (numerator, denominator, dnumerator, ddenominator, scale)]
    if denominator == 0:
        raise ValueError("Ratio denominator must be nonzero")
    value = scale*numerator/denominator
    derivative = scale*(dnumerator/denominator-numerator*ddenominator/denominator**2)
    return finite_scalar(value, "ratio"), finite_scalar(derivative, "ratio derivative")


def db_phase_derivatives(response, derivative, *, magnitude_floor=0.):
    """Local dB and degree-phase derivatives of a complex response."""
    response = finite_scalar(response, "complex response")
    derivative = finite_scalar(derivative, "complex response derivative")
    floor = finite_scalar(magnitude_floor, "magnitude floor")
    if isinstance(floor, complex) or floor < 0 or abs(response) <= floor:
        raise ValueError("Undefined dB/phase chain derivative")
    ratio = finite_scalar(derivative/response, "complex derivative ratio")
    return (finite_scalar(20/math.log(10)*ratio.real, "dB derivative"),
            finite_scalar(180/math.pi*ratio.imag, "phase derivative"))
