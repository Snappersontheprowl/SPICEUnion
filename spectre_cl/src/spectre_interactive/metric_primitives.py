"""Generic numerical primitives for result post-processing."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class WindowStats:
    """Mean-centered statistics for a selected signal window."""

    count: int
    mean: float
    rms: float
    peak_to_peak: float
    minimum: float
    maximum: float


def db20(value: np.ndarray | complex | float) -> np.ndarray | float:
    """Return ``20 * log10(abs(value))``."""
    return 20.0 * np.log10(np.abs(value))


def psrr_db_from_gain(gain: np.ndarray | complex | float) -> np.ndarray | float:
    """Return PSRR in dB from a supply-to-output small-signal gain."""
    return -db20(gain)


def nearest_value(x: np.ndarray, y: np.ndarray, target: float) -> float:
    """Return ``y`` at the sample whose ``x`` value is nearest to ``target``."""
    if len(x) == 0 or len(y) == 0 or len(x) != len(y):
        return math.nan
    return float(y[int(np.argmin(np.abs(x - target)))])


def linear_slope(x: np.ndarray, y: np.ndarray) -> float:
    """Return the least-squares linear slope of ``y`` versus ``x``."""
    if len(x) < 2 or len(y) < 2 or len(x) != len(y):
        return math.nan
    slope, _intercept = np.polyfit(x, y, 1)
    return float(slope)


def linear_tempco_ppm_per_unit(x: np.ndarray, y: np.ndarray, nominal: float) -> float:
    """Return linear-fit temperature coefficient as ppm per x-unit."""
    if nominal == 0:
        return math.nan
    return float(linear_slope(x, y) / nominal * 1e6)


def box_tempco_ppm_per_unit(x: np.ndarray, y: np.ndarray, nominal: float) -> float:
    """Return peak-to-peak box temperature coefficient as ppm per x-unit."""
    if len(x) < 2 or len(y) < 2 or len(x) != len(y) or nominal == 0:
        return math.nan
    span = float(np.max(x) - np.min(x))
    if span == 0:
        return math.nan
    return float((np.max(y) - np.min(y)) / (nominal * span) * 1e6)


def unity_gain_frequency(freq: np.ndarray, gain: np.ndarray) -> float:
    """Interpolate the first frequency where ``abs(gain)`` crosses 1."""
    if len(freq) < 2 or len(gain) < 2:
        return math.nan

    mag = np.abs(gain)
    crossings = np.where((mag[:-1] >= 1.0) & (mag[1:] < 1.0))[0]
    if len(crossings) == 0:
        return math.nan

    idx = int(crossings[0])
    x0, x1 = np.log10(freq[idx]), np.log10(freq[idx + 1])
    y0, y1 = np.log10(mag[idx]), np.log10(mag[idx + 1])
    if y1 == y0:
        return float(freq[idx])

    crossing = x0 + (0.0 - y0) * (x1 - x0) / (y1 - y0)
    return float(10**crossing)


def final_value_settling_time(
    time: np.ndarray,
    signal: np.ndarray,
    *,
    step_time: float = 0.0,
    tolerance: float = 0.05,
    subtract_step_time: bool = False,
) -> float:
    """Return first time after which ``signal`` stays near its final value."""
    if len(time) == 0 or len(signal) == 0 or len(time) != len(signal):
        return math.nan

    before_step = np.where(time < step_time)[0]
    if len(before_step) == 0:
        initial = float(signal[0])
    else:
        initial = float(signal[before_step[0]])
    final = float(signal[-1])
    band = abs(final - initial) * tolerance

    after_step = np.where(time >= step_time)[0]
    if len(after_step) == 0:
        return math.nan

    inside = np.abs(signal - final) <= band
    outside_after = [idx for idx in after_step if not inside[idx]]
    if not outside_after:
        value = 0.0 if subtract_step_time else float(step_time)
        return float(value)

    last_outside = outside_after[-1]
    if last_outside + 1 >= len(time):
        return math.nan

    target = final + math.copysign(band, signal[last_outside] - final)
    t0, t1 = float(time[last_outside]), float(time[last_outside + 1])
    y0, y1 = float(signal[last_outside]), float(signal[last_outside + 1])
    crossing = t1 if y1 == y0 else t0 + (target - y0) * (t1 - t0) / (y1 - y0)

    if subtract_step_time:
        crossing -= step_time
    return float(crossing)


def slew_rate_10_90(
    time: np.ndarray,
    signal: np.ndarray,
    *,
    step_time: float = 0.0,
) -> float:
    """Return average 10%-90% slew rate after ``step_time``."""
    if len(time) == 0 or len(signal) == 0 or len(time) != len(signal):
        return math.nan

    before_step = np.where(time < step_time)[0]
    if len(before_step) == 0:
        initial = float(signal[0])
    else:
        initial = float(signal[before_step[0]])
    final = float(signal[-1])
    delta = final - initial
    if delta == 0:
        return math.nan

    sign = math.copysign(1.0, delta)

    def _crossing(frac: float) -> float:
        level = initial + frac * delta
        shifted = sign * (signal - level)
        candidates = np.where(
            (time[:-1] >= step_time) & (shifted[:-1] <= 0.0) & (shifted[1:] >= 0.0)
        )[0]
        if len(candidates) == 0:
            return math.nan

        idx = int(candidates[0])
        y0, y1 = float(signal[idx]), float(signal[idx + 1])
        if y1 == y0:
            return float(time[idx])
        return float(time[idx] + (level - y0) * (time[idx + 1] - time[idx]) / (y1 - y0))

    t10 = _crossing(0.1)
    t90 = _crossing(0.9)
    if math.isnan(t10) or math.isnan(t90) or t90 == t10:
        return math.nan
    return float(0.8 * abs(delta) / (t90 - t10))


def window_stats(
    x: np.ndarray,
    y: np.ndarray,
    *,
    start: float | None = None,
    stop: float | None = None,
    fallback_all: bool = True,
) -> WindowStats:
    """Return mean-centered statistics for ``y`` inside an inclusive ``x`` window."""
    if len(x) == 0 or len(y) == 0 or len(x) != len(y):
        return WindowStats(0, math.nan, math.nan, math.nan, math.nan, math.nan)

    mask = np.ones_like(x, dtype=bool)
    if start is not None:
        mask &= x >= start
    if stop is not None:
        mask &= x <= stop
    if not np.any(mask):
        if fallback_all:
            mask = np.ones_like(x, dtype=bool)
        else:
            return WindowStats(0, math.nan, math.nan, math.nan, math.nan, math.nan)

    values = y[mask]
    mean = float(np.mean(values))
    minimum = float(np.min(values))
    maximum = float(np.max(values))
    return WindowStats(
        count=int(len(values)),
        mean=mean,
        rms=float(np.sqrt(np.mean((values - mean) ** 2))),
        peak_to_peak=float(maximum - minimum),
        minimum=minimum,
        maximum=maximum,
    )
