"""Scalar, axis and fingerprint rules shared by physical contracts."""

import hashlib
import json
import math
from numbers import Real
import re


def finite_real(value, label):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(label+' must be finite and real')
    return float(value)


def axis_names(values, label, *, empty=False):
    if not isinstance(values, (list, tuple)):
        raise ValueError(label+' must be an ordered list or tuple')
    names = tuple(values)
    if (not names and not empty) or any(not isinstance(n, str) or not re.fullmatch(
            r'[A-Za-z_][A-Za-z0-9_]*', n) for n in names) or len(set(names)) != len(names):
        raise ValueError(label+' must contain unique valid names')
    return names


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode()).hexdigest()
