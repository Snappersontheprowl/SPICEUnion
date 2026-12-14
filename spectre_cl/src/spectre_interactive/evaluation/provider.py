"""Boundary implemented by a circuit recipe."""

from typing import Protocol

from ..core.result import JacobianResult


class CircuitProvider(Protocol):
    """Factory returns an owned provider, already prepared for the initial state.

    validate_state is side-effect free and checks the prepared physical domain.
    snapshot returns JSON-compatible identity/cost/raw-state metadata, not results
    that depend on later reads of overwritten raw files. Factory failures must
    clean up resources before raising. Other failures are closed by the evaluator.
    """

    def validate_state(self, state: dict) -> None: ...
    def performance(self, state: dict) -> dict: ...
    def native(self, state: dict, parameters: tuple, metrics: tuple) -> JacobianResult: ...
    def restore(self, state: dict) -> None: ...
    def snapshot(self) -> dict: ...
    def close(self) -> None: ...
