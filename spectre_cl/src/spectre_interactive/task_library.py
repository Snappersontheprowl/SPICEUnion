"""Legacy convenience facade over PSFASCII/libpsf readers and metric primitives."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from .libpsf_reader import (
    read_all_signals as read_libpsf_all_signals,
    read_scalar_value as read_libpsf_scalar_value,
    read_sweep_signal,
)
from .metric_primitives import final_value_settling_time
from .psf_ascii_reader import read_complex_sweep, read_scalar_values, read_vector_values, require_numeric


def get_result_dir(work_dir: str) -> str:
    """
    定位结果文件夹的绝对路径。
    并不做任何解析，仅仅是找到存放 .dc / .ac 文件的那个目录。
    """
    for item in os.listdir(work_dir):
        if item.endswith(".raw") and os.path.isdir(os.path.join(work_dir, item)):
            return os.path.join(work_dir, item)
    return work_dir


def fetch_dc_value(result_dir: str, signal_name: str) -> float:
    """
    从 dcOp.dc 文件中读取单个信号的静态工作点数值。
    :param signal_name: 网表中的信号名，如 'V0:p' 或 'net5'
    :return: 信号值 (float)，读取失败返回 0.0
    """
    dc_file = Path(result_dir) / "dcOp.dc"
    if not dc_file.exists():
        return 0.0

    try:
        return require_numeric(read_scalar_values(dc_file), signal_name)
    except Exception:
        pass

    try:
        return read_libpsf_scalar_value(dc_file, signal_name)
    except Exception:
        return 0.0


def fetch_ac_curves(
    result_dir: str,
    signal_name: str,
    filename: str = "ac.ac",
) -> Dict[str, np.ndarray]:
    """
    从 ac.ac 文件中提取频率响应曲线（原始数据）。
    :return: 包含 'freq', 'mag_db', 'phase_deg' 的字典
    """
    empty_res = {
        "freq": np.array([]),
        "mag_db": np.array([]),
        "phase_deg": np.array([]),
    }
    ac_file = Path(result_dir) / filename
    if not ac_file.exists():
        return empty_res

    try:
        freq, raw_complex = read_complex_sweep(ac_file, trace_name=signal_name)
        if len(freq) and len(raw_complex):
            return _ac_curve_result(freq, raw_complex)
    except Exception:
        pass

    try:
        freq, raw_complex = read_sweep_signal(ac_file, signal_name)
        return _ac_curve_result(freq, raw_complex)
    except Exception:
        return empty_res


def _ac_curve_result(freq: np.ndarray, raw_complex: np.ndarray) -> Dict[str, np.ndarray]:
    return {
        "freq": freq,
        "mag_db": 20 * np.log10(np.abs(raw_complex)),
        "phase_deg": np.rad2deg(np.angle(raw_complex)),
    }


def calc_ugbw_and_pm(ac_data: Dict[str, np.ndarray]) -> Dict[str, float]:
    """
    纯数学计算工具：输入 AC 数据，输出带宽和相位裕度。
    """
    freq = ac_data.get("freq")
    mag = ac_data.get("mag_db")
    phase = ac_data.get("phase_deg")

    if freq is None or len(freq) == 0:
        return {"ugbw": 0.0, "pm": 0.0}

    try:
        idx = np.where(mag < 0.0)[0]
        if len(idx) == 0:
            return {"ugbw": freq[-1], "pm": 0.0}

        i = idx[0]
        if i == 0:
            return {"ugbw": freq[0], "pm": phase[0]}

        f1, f2 = freq[i - 1], freq[i]
        m1, m2 = mag[i - 1], mag[i]
        ugbw = np.interp(0.0, [m2, m1], [f2, f1])

        pm_at_ugbw = np.interp(ugbw, freq, phase)
        final_pm = 180 + pm_at_ugbw

        return {"ugbw": float(ugbw), "pm": float(final_pm)}
    except Exception:
        return {"ugbw": 0.0, "pm": 0.0}


def fetch_tran_settling(
    result_dir: str,
    signal_name: str,
    target_val: float,
    error_band: float = 0.01,
) -> float:
    """
    从 tran.tran 计算建立时间。
    """
    tran_file = _first_existing_path(
        Path(result_dir) / "tran.tran",
        Path(result_dir) / "tran.tran.tran",
    )
    if tran_file is None:
        return 0.0

    try:
        tran = read_vector_values(tran_file)
        return _settling_to_target(tran["time"], tran[signal_name], target_val, error_band)
    except Exception:
        pass

    try:
        time, wave = read_sweep_signal(tran_file, signal_name)
        return _settling_to_target(time, wave, target_val, error_band)
    except Exception:
        return 0.0


def _settling_to_target(
    time: np.ndarray,
    wave: np.ndarray,
    target_val: float,
    error_band: float,
) -> float:
    if target_val == 0:
        return final_value_settling_time(time, wave, tolerance=error_band)

    upper = target_val * (1 + error_band)
    lower = target_val * (1 - error_band)
    out_of_band = np.where((wave > upper) | (wave < lower))[0]

    if len(out_of_band) == 0:
        return 0.0

    last_idx = out_of_band[-1]
    if last_idx >= len(time) - 1:
        return float(time[-1])

    return float(time[last_idx + 1])


def _first_existing_path(*paths: Path) -> Path | None:
    for path in paths:
        if path.exists():
            return path
    return None


def parse_sens_legacy_format(work_dir: str) -> Optional[Dict[str, Dict[str, Any]]]:
    """
    低层灵敏度结果读取函数。

    功能：
    从 Spectre sensitivity 结果文件中提取原始条目，并统一整理为结构化字典。

    返回格式：
    {
        "net1:I5.M3:w": {"sens": 1.2, "value": 2e-6, "node": "net1", "param": "I5.M3:w"},
        ...
    }
    """
    try:
        raw_dir = work_dir
        for item in os.listdir(work_dir):
            if item.endswith(".raw") and os.path.isdir(os.path.join(work_dir, item)):
                raw_dir = os.path.join(work_dir, item)
                break

        sens_file = None
        if os.path.exists(raw_dir):
            candidates = [f for f in os.listdir(raw_dir) if "sens" in f]
            candidates.sort(key=lambda x: 0 if "dcOp.sens.dc" in x else 1)
            if candidates:
                sens_file = os.path.join(raw_dir, candidates[0])

        if not sens_file or not os.path.exists(sens_file):
            return None

        info_file = os.path.join(raw_dir, "dcOpInfo.info")
        if not os.path.exists(info_file):
            for file_name in os.listdir(raw_dir):
                if file_name.endswith(".info"):
                    info_file = os.path.join(raw_dir, file_name)
                    break

        has_info = os.path.exists(info_file)
        info_values = read_libpsf_all_signals(info_file) if has_info else {}
        results = {}

        for sig_name, raw_data in read_libpsf_all_signals(sens_file).items():
            if isinstance(raw_data, dict):
                for key, value in raw_data.items():
                    _process_sens_item(results, key, value, info_values)
            elif isinstance(raw_data, (np.ndarray, float, int)):
                _process_sens_item(results, sig_name, raw_data, info_values)

        return results
    except Exception:
        return None


def _process_sens_item(
    results: dict[str, dict[str, Any]],
    raw_key: Any,
    raw_sens_val: Any,
    info_values: dict[str, Any],
) -> None:
    full_name = raw_key.decode("utf-8", errors="ignore") if isinstance(raw_key, bytes) else str(raw_key)

    if "," in full_name:
        node_name, param_name = [part.strip() for part in full_name.split(",", 1)]
    else:
        node_name = "Default"
        param_name = full_name.strip()

    param_val = 0.0
    if param_name in info_values:
        param_val = _extract_val(info_values[param_name])

    unique_key = f"{node_name}:{param_name}"
    results[unique_key] = {
        "sens": _extract_val(raw_sens_val),
        "value": param_val,
        "node": node_name,
        "param": param_name,
    }


def _extract_val(raw_val: Any) -> float:
    if isinstance(raw_val, (int, float)):
        return float(raw_val)
    if isinstance(raw_val, np.ndarray):
        return float(raw_val.item(0)) if raw_val.size > 0 else 0.0
    return 0.0
