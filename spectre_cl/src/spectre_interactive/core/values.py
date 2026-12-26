"""Scalar, axis and fingerprint rules shared by physical contracts."""

from collections.abc import Mapping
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

def parameter_axes(metrics, parameters, defaults):
    """Normalize rectangular axes or an ordered per-metric selection."""
    if not isinstance(parameters, Mapping):
        rows = axis_names(defaults if metrics is None else metrics, 'metrics')
        return rows, axis_names(parameters, 'parameters', empty=True), None
    rows = axis_names(tuple(parameters) if metrics is None else metrics, 'metrics')
    if set(rows) != parameters.keys():
        raise ValueError('Sparse parameter keys must match the requested metrics')
    selected = {m: axis_names(parameters[m], 'parameters for '+m, empty=True) for m in rows}
    columns = tuple(dict.fromkeys(n for row in selected.values() for n in row))
    if not columns:
        raise ValueError('A sparse request requires at least one derivative')
    return rows, columns, selected
