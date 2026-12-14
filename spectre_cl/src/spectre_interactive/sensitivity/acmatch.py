"""Recover signed complex native derivatives from two native sigma reports."""

import math

from ..results.acmatch import sigma_traces

__all__ = ["sigma_traces", "recover"]


def recover(base, shifted, sigma, reference=1.):
    """a=((|a+c|**2-|a|**2)-c**2)/(2*c), independently for Re/Im.

    Two independent native match reports supply the magnitudes, not two
    Python-side parameter perturbations. Accuracy still needs circuit tests.
    """
    if not math.isfinite(sigma) or sigma <= 0 or not math.isfinite(reference) or reference == 0:
        raise ValueError('Positive sigma and nonzero reference required')
    values = []
    for a, b in ((base.real, shifted.real), (base.imag, shifted.imag)):
        if not all(math.isfinite(v) and v >= 0 for v in (a, b)):
            raise ValueError('Invalid sigma components')
        values.append(math.fsum(((b/sigma)**2, -(a/sigma)**2, -reference**2))/(2*reference))
    return complex(*values)
