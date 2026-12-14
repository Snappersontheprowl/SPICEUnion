"""Small PSF ASCII readers used as generic result parsing primitives."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Mapping

import numpy as np

from .results.ascii import NumericValue, as_path, complex_records, scalar_records, vector_records

VectorMap = Dict[str, np.ndarray]


def read_scalar_values(path: str | Path) -> Dict[str, NumericValue]:
    """Read scalar VALUE entries from a PSFASCII file.

    This is intentionally format-level only. It does not know whether a value is
    a voltage, current, margin, or circuit specification.
    """
    return dict(scalar_records(path))


def read_vector_values(path: str | Path) -> VectorMap:
    """Read repeated scalar traces from a PSFASCII transient-like file."""
    data: dict[str, list[float]] = {}
    for name, value in vector_records(path):
        data.setdefault(name, []).append(value)

    return {name: np.asarray(values, dtype=float) for name, values in data.items()}


def read_complex_sweep(
    path: str | Path,
    *,
    sweep_name: str = "freq",
    trace_name: str = "loopGain",
) -> tuple[np.ndarray, np.ndarray]:
    """Read one complex trace indexed by one scalar sweep from PSFASCII."""
    sweep: list[float] = []
    trace: list[complex] = []
    for frequency, value in complex_records(path, sweep_name, trace_name):
        sweep.append(frequency)
        trace.append(value)

    return np.asarray(sweep, dtype=float), np.asarray(trace, dtype=complex)


def find_raw_dir(work_dir: str | Path) -> Path:
    """Return the first ``*.raw`` child directory, or ``work_dir`` itself."""
    root = as_path(work_dir)
    for child in sorted(root.iterdir()):
        if child.is_dir() and child.name.endswith(".raw"):
            return child
    return root


def require_numeric(values: Mapping[str, NumericValue], name: str) -> float:
    """Fetch a numeric scalar value and fail loudly if it is absent or textual."""
    value = values[name]
    if isinstance(value, str):
        raise TypeError(f"PSFASCII value {name!r} is textual, not numeric")
    return float(value)
