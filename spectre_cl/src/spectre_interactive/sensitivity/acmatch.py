"""Recover signed complex native derivatives from two native sigma reports."""

import math
from pathlib import Path

from ..psf_structures import _tree


def sigma_traces(path, expected):
    expected = tuple(expected)
    if not expected or len(expected) != len(set(expected)):
        raise ValueError('Unique nonempty contributors required')
    header, body = Path(path).read_text().split('\nVALUE\n')
    if '"analysis type" "acmatch"' not in header:
        raise ValueError('Not an ACMatch result')
    if '"sigmaOut" STRUCT(' not in header:
        raise ValueError('Missing sigma schema')
    types = _tree(header.split('\nTYPE\n', 1)[1].split('\nSWEEP\n', 1)[0])
    index = types.index('sigmaOut')
    declared = types[index+2]
    labels = [token for i, token in enumerate(declared) if i+2 < len(declared)
              and declared[i+1:i+3] == ['FLOAT', 'DOUBLE']]
    if labels != [' Real', ' Imag', ' Mag', ' Phase']:
        raise ValueError('Unknown ACMatch sigma schema')
    tokens = _tree(body)
    if not tokens or tokens[-1] != 'END':
        raise ValueError('Incomplete ACMatch values')
    axis, traces, frame, i = [], {n: [] for n in expected}, set(), 0
    while i < len(tokens)-1:
        name, value = tokens[i:i+2]
        i += 2
        if name == 'freq':
            if axis and frame != set(expected):
                raise ValueError('Incomplete ACMatch frame')
            frequency = float(value)
            if not math.isfinite(frequency) or frequency <= 0:
                raise ValueError('Invalid ACMatch frequency')
            axis.append(frequency)
            frame = set()
        elif name == 'totalSigmaOut':
            continue
        elif axis and name in traces and name not in frame and isinstance(value, list) and len(value) == 4:
            numbers = [float(v) for v in value]
            if not all(math.isfinite(v) and v >= 0 for v in numbers):
                raise ValueError('Invalid native sigma')
            traces[name].append(complex(numbers[0], numbers[1]))
            frame.add(name)
        else:
            raise ValueError('Unexpected/duplicate native contributor: '+str(name))
    if not axis or frame != set(expected) or any(b <= a for a, b in zip(axis, axis[1:])):
        raise ValueError('Invalid ACMatch axis or final frame')
    return axis, traces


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
