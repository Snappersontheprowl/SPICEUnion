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
    directions: dict[str, dict[str, float]]
    fallback: str | None
    steps: dict[str, float]
    schemes: dict[str, str]
    # Keyed by direction and signed step multiple, in solver order.
    probes: dict[tuple[str, int], dict[str, float]]
