"""Generic loader for repository-local external profiles."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

from .psf_ascii_reader import find_raw_dir


def load_profile(profile_id: str):
    """Load ``external.profiles.<profile_id>.extract_metrics``."""
    safe_id = profile_id.replace("-", "_")
    return importlib.import_module(f"external.profiles.{safe_id}.extract_metrics")


def extract_profile_metrics(
    profile_id: str,
    work_dir: str | Path,
    **profile_options: Any,
) -> dict[str, Any]:
    """Run a profile, forwarding options supported by that profile's extractor."""
    module = load_profile(profile_id)
    raw_dir = find_raw_dir(work_dir)
    return module.extract_metrics_from_raw(raw_dir, **profile_options)
