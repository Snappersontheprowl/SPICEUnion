"""Small libpsf-backed readers used as generic result parsing primitives."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import numpy as np


def _as_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _dataset(path: str | Path) -> Any:
    import libpsf

    return libpsf.PSFDataSet(str(_as_path(path)))


def _to_float(value: Any) -> float:
    if isinstance(value, np.ndarray):
        return float(value.item(0))
    return float(value)


def read_scalar_value(path: str | Path, signal_name: str) -> float:
    """Read one scalar signal from a libpsf-supported PSF dataset."""
    return _to_float(_dataset(path).get_signal(signal_name))


def read_selected_scalar_values(
    path: str | Path,
    signal_names: Iterable[str],
) -> dict[str, float]:
    """Read selected scalar signals from a libpsf-supported PSF dataset."""
    dataset = _dataset(path)
    values: dict[str, float] = {}
    for name in signal_names:
        try:
            values[name] = _to_float(dataset.get_signal(name))
        except Exception:
            continue
    return values


def read_sweep_signal(path: str | Path, signal_name: str) -> tuple[np.ndarray, np.ndarray]:
    """Read sweep values and one signal from a libpsf-supported PSF dataset."""
    dataset = _dataset(path)
    return np.asarray(dataset.get_sweep_values()), np.asarray(dataset.get_signal(signal_name))


def read_signal(path: str | Path, signal_name: str) -> Any:
    """Read one raw signal from a libpsf-supported PSF dataset."""
    return _dataset(path).get_signal(signal_name)


def read_all_signals(path: str | Path) -> dict[str, Any]:
    """Read all raw signals from a libpsf-supported PSF dataset."""
    dataset = _dataset(path)
    return {name: dataset.get_signal(name) for name in dataset.get_signal_names()}


def read_signal_names(path: str | Path) -> list[str]:
    """Read signal names from a libpsf-supported PSF dataset."""
    return list(_dataset(path).get_signal_names())
