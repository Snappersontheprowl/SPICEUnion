from __future__ import annotations

import math
import unittest

import numpy as np

from spectre_interactive.metric_primitives import (
    box_tempco_ppm_per_unit,
    linear_slope,
    linear_tempco_ppm_per_unit,
    nearest_value,
    psrr_db_from_gain,
    unity_gain_frequency,
    validate_stb_crossing,
    window_stats,
)


class MetricPrimitivesTest(unittest.TestCase):
    def test_diagnostic_unity_crossing_needs_both_sides(self):
        freq = np.array([1., 10., 100., 1000.])
        for mag in ([1., .9, .8, .7], [3., 1., 1., .3], [2., 1., 2., 3.]):
            self.assertTrue(math.isnan(unity_gain_frequency(freq, np.array(mag))))
        self.assertAlmostEqual(unity_gain_frequency(freq, np.array([2., .5, 2., .5])), math.sqrt(10.))

    def test_native_frequency_selects_a_measured_branch(self):
        freq = np.array([1., 10., 100., 1000.])
        loop = np.array([2., .5, 2., .5])
        validate_stb_crossing(freq, loop, 300., phase_margin=True)
        for invalid in (1., 10., 1000., math.nan):
            with self.assertRaises(ValueError):
                validate_stb_crossing(freq, loop, invalid, phase_margin=True)
        phase = np.exp(1j * np.radians([170., -170., 20., -20.]))
        validate_stb_crossing(freq, phase, 300., phase_margin=False)
        with self.assertRaises(ValueError):
            validate_stb_crossing(freq, phase, 3., phase_margin=False)

    def test_temperature_coefficient_primitives(self) -> None:
        temp = np.asarray([-40.0, 40.0, 120.0])
        signal = np.asarray([1.0, 1.08, 1.0])

        self.assertAlmostEqual(linear_slope(temp, signal), 0.0)
        self.assertAlmostEqual(linear_tempco_ppm_per_unit(temp, signal, 1.0), 0.0)
        self.assertAlmostEqual(box_tempco_ppm_per_unit(temp, signal, 1.0), 500.0)

    def test_psrr_and_nearest_value(self) -> None:
        freq = np.asarray([1.0, 1e3, 1e6])
        gain = np.asarray([1e-2, 2e-2, 1e-1])
        psrr = psrr_db_from_gain(gain)

        self.assertAlmostEqual(float(psrr[0]), 40.0)
        self.assertAlmostEqual(nearest_value(freq, psrr, 900.0), float(psrr[1]))
        self.assertAlmostEqual(nearest_value(freq, psrr, 1e6), 20.0)

    def test_window_stats(self) -> None:
        time = np.asarray([0.0, 1.0, 2.0, 3.0])
        signal = np.asarray([10.0, 1.0, 2.0, 3.0])

        stats = window_stats(time, signal, start=1.0, stop=3.0)

        self.assertEqual(stats.count, 3)
        self.assertAlmostEqual(stats.mean, 2.0)
        self.assertAlmostEqual(stats.rms, math.sqrt(2.0 / 3.0))
        self.assertAlmostEqual(stats.peak_to_peak, 2.0)
        self.assertAlmostEqual(stats.minimum, 1.0)
        self.assertAlmostEqual(stats.maximum, 3.0)

    def test_window_stats_can_fallback_to_all_samples(self) -> None:
        time = np.asarray([0.0, 1.0])
        signal = np.asarray([1.0, 3.0])

        stats = window_stats(time, signal, start=10.0, stop=20.0)

        self.assertEqual(stats.count, 2)
        self.assertAlmostEqual(stats.mean, 2.0)


if __name__ == "__main__":
    unittest.main()
