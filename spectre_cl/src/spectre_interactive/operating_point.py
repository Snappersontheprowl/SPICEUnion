"""Read selected MOS operating-point fields without circuit qualification rules."""

from __future__ import annotations

import math
from pathlib import Path
import re


FIELDS = ("region", "vds", "vdsat", "vgs", "vth", "gm", "gds", "ids")


def read_operating_points(path: str | Path, devices: list[str] | tuple[str, ...]) -> dict[str, dict[str, float]]:
    if not isinstance(devices, (list, tuple)):
        raise TypeError("Operating-point devices must be a list or tuple")
    if not devices or any(not isinstance(name, str) or not name for name in devices) or len(set(devices)) != len(devices):
        raise ValueError("Operating-point devices must be nonempty and unique")
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if "\nTYPE\n" not in text or "\nVALUE\n" not in text or not text.rstrip().endswith("END"):
        raise ValueError(f"Expected complete PSFASCII TYPE/VALUE/END sections: {path}")
    types_text, values_text = text.split("\nTYPE\n", 1)[1].split("\nVALUE\n", 1)
    parts = re.split(r'(?m)^"([^"\n]+)" STRUCT\(', types_text)
    types = {}
    for index in range(1, len(parts), 2):
        name = parts[index]
        fields = re.findall(r'(?m)^"([^"\n]+)" (?:FLOAT|INT|STRING)\b', parts[index+1])
        if name in types or len(fields) != len(set(fields)):
            raise ValueError("Duplicate operating-point schema or fields: "+name)
        types[name] = fields
    result = {}
    requested = set(devices)
    for match in re.finditer(r'(?ms)^"([^"\n]+)" "([^"\n]+)" \(\s*\n(.*?)^\) PROP\(', values_text):
        name, kind, body = match.groups()
        if name not in requested:
            continue
        if name in result:
            raise ValueError(f"Duplicate operating-point device: {name}")
        if kind not in types:
            raise ValueError(f"Unknown operating-point struct: {kind}")
        values = [line.strip() for line in body.splitlines() if line.strip()]
        if len(values) != len(types[kind]):
            raise ValueError(f"Operating-point field count mismatch: {name}")
        raw = dict(zip(types[kind], values))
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
