"""Combine native partials with an explicit, caller-supplied parameter map."""

from dataclasses import dataclass
from typing import Mapping

from ._numeric import finite_scalar, finite_sum


@dataclass(frozen=True)
class ChainDerivative:
    value: float | complex | None
    diagnostic_value: float | complex
    terms: dict[str, float | complex]
    missing_terms: tuple[str, ...]

    @property
    def complete(self):
        return not self.missing_terms


def combine_partials(partials: Mapping, coefficients: Mapping, *, direct=0., unavailable=()):
    """Compute direct + sum(partial[q] * dq/dx) without inventing missing terms.

    Zero coefficients do not require a partial. A zero partial is valid unless
    the caller explicitly marks that input unavailable. No difference fallback
    is performed. The diagnostic sum of available terms is not a full gradient.
    """
    direct = finite_scalar(direct, "direct derivative")
    if any(not isinstance(name, str) or not name for name in coefficients):
        raise ValueError("Chain input names must be nonempty strings")
    if isinstance(unavailable, str):
        raise ValueError("unavailable must contain input names, not a string")
    unavailable = set(unavailable)
    if unavailable - coefficients.keys():
        raise ValueError("Unavailable inputs must belong to the dependency map")
    terms, missing = {}, []
    for name, coefficient in coefficients.items():
        coefficient = finite_scalar(coefficient, f"coefficient {name}")
        if coefficient == 0:
            terms[name] = 0.
            continue
        if name in unavailable or name not in partials or partials[name] is None:
            missing.append(name)
            continue
        partial = finite_scalar(partials[name], f"partial {name}")
        terms[name] = finite_scalar(partial*coefficient, f"chain term {name}")
    diagnostic = finite_sum([direct, *terms.values()])
    return ChainDerivative(None if missing else diagnostic, diagnostic, terms, tuple(missing))
