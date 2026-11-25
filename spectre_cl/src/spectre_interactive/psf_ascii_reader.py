"""Small PSF ASCII readers used as generic result parsing primitives."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, Mapping

import numpy as np


NumericValue = float | str
VectorMap = Dict[str, np.ndarray]

_VALUE_RE = re.compile(
    r'^"(?P<name>[^"]+)"\s+"(?P<type>[^"]+)"\s+(?P<value>[-+0-9.eE]+|nan|".*?")'
)
_PAIR_RE = re.compile(r'^"(?P<name>[^"]+)"\s+(?P<value>[-+0-9.eE]+|nan)')
_COMPLEX_RE = re.compile(
    r'^"(?P<name>[^"]+)"\s+\((?P<real>[-+0-9.eE]+|nan|[-+]?inf)\s+'
    r'(?P<imag>[-+0-9.eE]+|nan|[-+]?inf)\)', re.IGNORECASE
)


def _as_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _parse_value(raw: str) -> NumericValue:
    if raw.startswith('"') and raw.endswith('"'):
        return raw.strip('"')
    if raw == "nan":
        return math.nan
    return float(raw)


def read_scalar_values(path: str | Path) -> Dict[str, NumericValue]:
    """Read scalar VALUE entries from a PSFASCII file.

    This is intentionally format-level only. It does not know whether a value is
    a voltage, current, margin, or circuit specification.
    """
    values: Dict[str, NumericValue] = {}
    in_value = False

    for raw_line in _as_path(path).read_text().splitlines():
        line = raw_line.strip()
        if line == "VALUE":
            in_value = True
            continue
        if line == "END":
            in_value = False
            continue
        if not in_value:
            continue

        match = _VALUE_RE.match(line)
        if match:
            values[match.group("name")] = _parse_value(match.group("value"))
            continue

        match = _PAIR_RE.match(line)
        if match:
            values[match.group("name")] = _parse_value(match.group("value"))

    return values


def read_vector_values(path: str | Path) -> VectorMap:
    """Read repeated scalar traces from a PSFASCII transient-like file."""
    data: dict[str, list[float]] = {}
    in_value = False

    for raw_line in _as_path(path).read_text().splitlines():
        line = raw_line.strip()
        if line == "VALUE":
            in_value = True
            continue
        if line == "END":
            break
        if not in_value:
            continue

        match = _PAIR_RE.match(line)
        if not match:
            continue
        data.setdefault(match.group("name"), []).append(float(match.group("value")))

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
    in_value = False
    pending_sweep: float | None = None

    for raw_line in _as_path(path).read_text().splitlines():
        line = raw_line.strip()
        if line == "VALUE":
            in_value = True
            continue
        if line == "END":
            break
        if not in_value:
            continue

        if line.startswith(f'"{sweep_name}"'):
            pending_sweep = float(line.split()[1])
            continue

        match = _COMPLEX_RE.match(line)
        if match and match.group("name") == trace_name and pending_sweep is not None:
            sweep.append(pending_sweep)
            trace.append(complex(float(match.group("real")), float(match.group("imag"))))
            pending_sweep = None

    return np.asarray(sweep, dtype=float), np.asarray(trace, dtype=complex)


def find_raw_dir(work_dir: str | Path) -> Path:
    """Return the first ``*.raw`` child directory, or ``work_dir`` itself."""
    root = _as_path(work_dir)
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
