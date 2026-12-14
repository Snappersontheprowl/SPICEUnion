"""Read selected MOS operating-point fields without circuit qualification rules."""

from __future__ import annotations

import math
from pathlib import Path

from .results.operating_point import device_records


FIELDS = ("region", "vds", "vdsat", "vgs", "vth", "gm", "gds", "ids")


def collect_operating_points(metadata, devices):
    """Read the current raw directory while the service still holds the request lock."""
    from .psf_ascii_reader import find_raw_dir

    try:
        raw = find_raw_dir(metadata['provider']['raw'])
        points = read_operating_points(raw / 'dcOpInfo.info', devices)
    except (OSError, ValueError, KeyError) as error:
        return dict(operating_points={}, operating_point_status='missing', operating_point_error=str(error))
    return dict(operating_points=points, operating_point_status='success', operating_point_error='')


def read_operating_points(path: str | Path, devices: list[str] | tuple[str, ...]) -> dict[str, dict[str, float]]:
    if not isinstance(devices, (list, tuple)):
        raise TypeError("Operating-point devices must be a list or tuple")
    if not devices or any(not isinstance(name, str) or not name for name in devices) or len(set(devices)) != len(devices):
        raise ValueError("Operating-point devices must be nonempty and unique")
    result = {}
    requested = set(devices)
    for name, raw in device_records(Path(path), requested).items():
        point = {field: float(raw[field]) for field in FIELDS if field in raw}
        for field in ("region", "vds", "vdsat"):
            if field not in point or not math.isfinite(point[field]):
                raise ValueError(f"Missing or nonfinite operating point: {name}.{field}")
        if not point["region"].is_integer():
            raise ValueError(f"Nonintegral region code: {name}")
        result[name] = {key: value for key, value in point.items() if math.isfinite(value)}
    missing = requested-result.keys()
    if missing:
        raise ValueError(f"Missing operating-point devices: {sorted(missing)}")
    return result
