"""Read a strictly ordered ACMatch frequency grid and its sigma contributors."""

import math
from pathlib import Path

from .structures import tokens as parse_tokens


def sigma_traces(path, expected, *, allow_missing=False):
    """Optionally mark omitted contributors as complex NaN, retaining the frequency grid.

    Malformed reports, unexpected contributors and invalid sigmas always fail.
    """
    expected = tuple(expected)
    if not expected or len(expected) != len(set(expected)):
        raise ValueError('Unique nonempty contributors required')
    header, body = Path(path).read_text().split('\nVALUE\n')
    if '"analysis type" "acmatch"' not in header:
        raise ValueError('Not an ACMatch result')
    if '"sigmaOut" STRUCT(' not in header:
        raise ValueError('Missing sigma schema')
    types = parse_tokens(header.split('\nTYPE\n', 1)[1].split('\nSWEEP\n', 1)[0])
    index = types.index('sigmaOut')
    declared = types[index+2]
    labels = [token for i, token in enumerate(declared) if i+2 < len(declared)
              and declared[i+1:i+3] == ['FLOAT', 'DOUBLE']]
    if labels != [' Real', ' Imag', ' Mag', ' Phase']:
        raise ValueError('Unknown ACMatch sigma schema')
    tokens = parse_tokens(body)
    if not tokens or tokens[-1] != 'END':
        raise ValueError('Incomplete ACMatch values')
    axis, traces, frame, i = [], {n: [] for n in expected}, set(), 0

    def finish_frame(message):
        missing = traces.keys() - frame
        if missing and not allow_missing:
            raise ValueError(message)
        for name in missing:
            traces[name].append(complex(math.nan, math.nan))

    while i < len(tokens)-1:
        name, value = tokens[i:i+2]
        i += 2
        if name == 'freq':
            if axis:
                finish_frame('Incomplete ACMatch frame')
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
    finish_frame('Incomplete ACMatch final frame')
    if not axis or any(b <= a for a, b in zip(axis, axis[1:])):
        raise ValueError('Invalid ACMatch axis or final frame')
    return axis, traces
