"""Structured physical responses; specification and optimization decisions stay with callers."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from numbers import Real
import threading
from typing import Any, Callable

from .generic_evaluator import GenericEvaluator
from .operating_point import read_operating_points
from .psf_ascii_reader import find_raw_dir


@dataclass
class PhysicalEvaluation:
    execution_status: str
    parse_status: str = "not_run"
    payload: dict[str, Any] | None = None
    parse_error: str = ""
    operating_point_status: str = "not_requested"
    operating_points: dict[str, dict[str, float]] = field(default_factory=dict)
    operating_point_error: str = ""
    execution_error: str = ""


def collect_physical_result(work_dir: str, parse_func: Callable, devices: tuple[str, ...]) -> PhysicalEvaluation:
    result = PhysicalEvaluation(execution_status="success")
    try:
        payload = parse_func(work_dir)
        if not isinstance(payload, dict):
            raise TypeError("Physical parser must return a dictionary")
        result.payload = payload
        if payload.get("status", "success") != "success":
            raise ValueError(f"Physical parser returned unsuccessful status: {payload.get('status')}")
        result.parse_status = "success"
    except Exception as error:
        result.parse_status = "failed"
        result.parse_error = f"{type(error).__name__}: {error}"
    if devices:
        result.operating_point_status = "missing"
        try:
            result.operating_points = read_operating_points(find_raw_dir(work_dir)/"dcOpInfo.info", devices)
            result.operating_point_status = "success"
        except Exception as error:
            result.operating_point_error = f"{type(error).__name__}: {error}"
    return result


class PhysicalEvaluator(GenericEvaluator):
    """Execute SI parameter states and collect independent parser/OP outcomes.

    Parsed payloads may contain optional unavailable metrics. This layer does not
    select required metrics, test specifications, produce derivatives or infer
    the cause of a missing result from the underlying interactive runtime.
    """

    result_type = PhysicalEvaluation

    def __init__(self, netlist_path: str, **kwargs):
        self._request_lock = threading.RLock()
        self._physical_stats = {"batch_calls": 0, "state_attempts": 0}
        super().__init__(netlist_path=netlist_path, **kwargs)

    def run(self, states, parse_func: Callable, *, operating_point_devices=()) -> list[PhysicalEvaluation]:
        if not callable(parse_func):
            raise TypeError("parse_func must be callable")
        if not isinstance(operating_point_devices, (list, tuple)):
            raise TypeError("operating_point_devices must be a list or tuple")
        devices = tuple(operating_point_devices)
        if any(not isinstance(name, str) or not name for name in devices) or len(set(devices)) != len(devices):
            raise ValueError("Operating-point devices must be nonempty names and unique")
        prepared = []
        for state in states:
            if not isinstance(state, dict):
                raise TypeError("Physical parameter state must be a dictionary")
            if any(not isinstance(k, str) or not k or isinstance(v, bool) or not isinstance(v, Real)
                   or not math.isfinite(v) for k, v in state.items()):
                raise ValueError("Physical parameter names/values must be nonempty and finite numeric values")
            prepared.append({k: float(v) for k, v in state.items()})
        if not prepared:
            return []
        with self._request_lock:
            self._physical_stats["batch_calls"] += 1
            self._physical_stats["state_attempts"] += len(prepared)
            results = super().run(prepared, lambda path: collect_physical_result(path, parse_func, devices))
            if len(results) != len(prepared):
                raise RuntimeError("Physical evaluator returned an incorrect batch length")
            collected = []
            for result in results:
                if result is None:
                    result = PhysicalEvaluation(execution_status="result_unavailable",
                        execution_error="Interactive evaluator returned no result; solver/transport/collection cause unavailable",
                        operating_point_status="missing" if devices else "not_requested",
                        operating_point_error="No simulator result" if devices else "")
                if not isinstance(result, PhysicalEvaluation):
                    raise RuntimeError("Invalid physical evaluator result contract")
                collected.append(result)
            return collected

    def get_stats_snapshot(self) -> dict[str, int]:
        with self._request_lock:
            return dict(self._physical_stats)
