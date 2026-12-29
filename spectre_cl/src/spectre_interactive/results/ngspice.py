"""Strict readers for named measurements and real single-scale wrdata tables."""

import math
from pathlib import Path
import re

import numpy as np


def measurements(log: str, names: tuple[str, ...]) -> dict[str, float]:
    """Accept print/measure assignments, including extrema and range suffixes."""
    wanted = {key.lower(): key for key in names}
    values = {}
    for match in re.finditer(r'(?im)^[ \t]*(\w+)[ \t]*=[ \t]*(\S+)[ \t]*(?:(?:at|from)[ \t]*=.*)?$', log):
        name = wanted.get(match[1].lower())
        if name is None:
            continue
        value = float(match[2])
        if name in values or not math.isfinite(value):
            raise ValueError(f'Duplicate or nonfinite measurement: {name}')
        values[name] = value
    missing = set(names) - values.keys()
    if missing:
        raise ValueError(f'Missing measurements: {sorted(missing)}')
    return {name: values[name] for name in names}


def read_table(path: Path, columns: tuple[str, ...]) -> np.ndarray:
    """Require wr_singlescale, wr_vecnames and one real value per column."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Missing regular output: {path.name}')
    with path.open() as stream:
        header = tuple(stream.readline().split())
        if header != columns:
            raise ValueError(f'Unexpected {path.name} columns: {header}, expected {columns}')
        data = np.loadtxt(stream, ndmin=2, comments=None)
    if not data.size or data.shape[1] != len(columns) or not np.isfinite(data).all():
        raise ValueError(f'Invalid or incomplete table: {path.name}')
    return data
