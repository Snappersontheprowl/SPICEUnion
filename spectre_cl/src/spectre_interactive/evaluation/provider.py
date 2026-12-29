"""Boundary implemented by a circuit recipe."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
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


def isolated_probes(solve, keys, workers):
    """Bound in-flight calls and drain running ones before propagating failures."""
    if workers == 1:
        return {key: solve(key) for key in keys}
    results = {}
    remaining = iter(keys)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {}
        while len(results) < len(keys):
            while len(pending) < workers:
                key = next(remaining, None)
                if key is None:
                    break
                pending[pool.submit(solve, key)] = key
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                results[pending.pop(future)] = future.result()
    return {key: results[key] for key in keys}
