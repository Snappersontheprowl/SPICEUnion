"""A normalized physical request used between preflight and execution."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


class PhysicalProbes(Mapping):
    """Store one checked coordinate per probe, sharing the batch item's center."""

    def __init__(self, center, coordinates):
        self._center = center
        self._coordinates = coordinates

    def __len__(self):
        return len(self._coordinates)

    def __iter__(self):
        return iter(self._coordinates)

    def __getitem__(self, key):
        return {**self._center, key[0]: self._coordinates[key]}


@dataclass(frozen=True)
class EvaluationRequest:
    """Caller-independent snapshot. Empty parameters select performance only."""

    center: dict[str, float]
    metrics: tuple[str, ...]
    parameters: tuple[str, ...]
    method: str
    directions: dict[str, dict[str, float]]
    fallback: str | None
    steps: dict[str, float]
    schemes: dict[str, str]
    # Keyed by direction and signed step multiple, in solver order.
    probes: Mapping[tuple[str, int], dict[str, float]]
    parameters_by_metric: dict[str, tuple[str, ...]] | None = None
