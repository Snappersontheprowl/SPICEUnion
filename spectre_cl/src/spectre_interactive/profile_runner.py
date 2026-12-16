"""Generic loader for repository-local external profiles."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .psf_ascii_reader import find_raw_dir


def load_profile(profile_id: str):
    """Resolve a registered ID only when optional materials are requested."""
    from external.evaluators.registry import load_profile as resolve

    return resolve(profile_id)


def extract_profile_metrics(
    profile_id: str,
    work_dir: str | Path,
    **profile_options: Any,
) -> dict[str, Any]:
    """Run a profile, forwarding options supported by that profile's extractor."""
    module = load_profile(profile_id)
    raw_dir = find_raw_dir(work_dir)
    return module.extract_metrics_from_raw(raw_dir, **profile_options)
