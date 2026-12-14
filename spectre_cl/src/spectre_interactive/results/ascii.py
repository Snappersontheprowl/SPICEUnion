"""PSF ASCII records without NumPy or circuit-specific measurement rules."""

from __future__ import annotations

import math
from pathlib import Path
import re


NumericValue = float | str
_VALUE_RE = re.compile(
    r'^"(?P<name>[^"]+)"\s+"(?P<type>[^"]+)"\s+(?P<value>[-+0-9.eE]+|nan|".*?")'
)
_PAIR_RE = re.compile(r'^"(?P<name>[^"]+)"\s+(?P<value>[-+0-9.eE]+|nan)')
_COMPLEX_RE = re.compile(
    r'^"(?P<name>[^"]+)"\s+\((?P<real>[-+0-9.eE]+|nan|[-+]?inf)\s+'
    r'(?P<imag>[-+0-9.eE]+|nan|[-+]?inf)\)', re.IGNORECASE
)


def as_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _parse_value(raw: str) -> NumericValue:
    if raw.startswith('"') and raw.endswith('"'):
        return raw.strip('"')
    if raw == "nan":
        return math.nan
    return float(raw)


def _value_lines(path, *, first_section=True):
    in_value = False
    for raw_line in as_path(path).read_text().splitlines():
        line = raw_line.strip()
        if line == "VALUE":
            in_value = True
        elif line == "END":
            if first_section:
                break
            in_value = False
        elif in_value:
            yield line


def scalar_records(path):
    for line in _value_lines(path, first_section=False):
        match = _VALUE_RE.match(line) or _PAIR_RE.match(line)
        if match:
            yield match["name"], _parse_value(match["value"])


def vector_records(path):
    for line in _value_lines(path):
        match = _PAIR_RE.match(line)
        if match:
            yield match["name"], float(match["value"])


def complex_records(path, sweep_name, trace_name):
    pending = None
    for line in _value_lines(path):
        if line.startswith(f'"{sweep_name}"'):
            pending = float(line.split()[1])
            continue
        match = _COMPLEX_RE.match(line)
        if match and match["name"] == trace_name and pending is not None:
            yield pending, complex(float(match["real"]), float(match["imag"]))
            pending = None
