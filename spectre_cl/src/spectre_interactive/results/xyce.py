"""Strict readers for Xyce scalar .mtN files and indexed ASCII .prn sweeps."""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path


@dataclass(frozen=True)
class Sweep:
    columns: tuple[str, ...]
    rows: tuple[tuple[float, ...], ...]


def _number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(f'Nonfinite Xyce result: {token}')
    return value


def read_measurements(path, *, required=()):
    """Keep explicit FAILED markers only for measurements the caller did not require."""
    values = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith(('*', '#', '//')):
            continue
        name, _, token = line.partition('=')
        name = name.strip()
        if not name or name in values or not token.strip():
            raise ValueError(f'Invalid or duplicate Xyce measurement: {line}')
        token = token.strip()
        values[name] = None if token.upper() == 'FAILED' else _number(token)
    missing = [name for name in required if values.get(name) is None]
    if not values or missing:
        raise ValueError(f'Empty or missing Xyce measurements in {path}: {missing}')
    return values


def read_sweeps(path):
    """Separate indexed parameter sweeps at each reset, checking every point and footer."""
    runs, rows = [], []
    finished = False
    with Path(path).open() as stream:
        header = stream.readline().split()
        if len(header) < 2 or header[0] != 'Index' or len(set(header)) != len(header):
            raise ValueError(f'Expected indexed Xyce table in {path}')
        columns = tuple(header[1:])
        for line in stream:
            line = line.strip()
            if not line:
                continue
            if finished:
                raise ValueError('Unexpected data after Xyce footer')
            if line in ('End of Xyce(TM) Simulation', 'End of Xyce(TM) Parameter Sweep'):
                finished = True
                continue
            fields = line.split()
            if len(fields) != len(header):
                raise ValueError(f'Wrong Xyce column count: {line}')
            index = int(fields[0])
            if index == 0 and rows:
                runs.append(Sweep(columns, tuple(rows)))
                rows = []
            if index != len(rows):
                raise ValueError(f'Noncontiguous Xyce index: {index}')
            rows.append(tuple(map(_number, fields[1:])))
    if not finished or not rows:
        raise ValueError(f'Incomplete Xyce sweep in {path}')
    runs.append(Sweep(columns, tuple(rows)))
    return tuple(runs)
