"""Canonical package for the interactive Spectre implementation."""

from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
MIGRATION_STATUS = "canonical_only"

__all__ = [
    "MIGRATION_STATUS",
    "PACKAGE_ROOT",
    "REPO_ROOT",
]
