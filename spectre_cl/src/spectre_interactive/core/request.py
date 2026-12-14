"""A normalized physical request used between preflight and execution."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EvaluationRequest:
    """Caller-independent snapshot. Empty parameters select performance only."""

    center: dict[str, float]
    metrics: tuple[str, ...]
    parameters: tuple[str, ...]
    method: str
    steps: dict[str, float]
    schemes: dict[str, str]
    probes: tuple[dict[str, float], ...]
