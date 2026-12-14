"""Canonical package for the interactive Spectre implementation."""

from pathlib import Path

from .core.definition import CircuitDefinition
from .core.result import JacobianResult
from .resources import ResourceLimitError
from .service import CircuitService, open_circuit, read_circuit_definition


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
MIGRATION_STATUS = "canonical_only"

__all__ = [
    "read_circuit_definition",
    "open_circuit",
    "CircuitDefinition",
    "CircuitService",
    "JacobianResult",
    "ResourceLimitError",
    "MIGRATION_STATUS",
    "PACKAGE_ROOT",
    "REPO_ROOT",
]
