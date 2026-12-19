from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from spectre_interactive.task_library import (
    calc_ugbw_and_pm,
    fetch_ac_curves,
    fetch_dc_value,
    fetch_tran_settling,
    get_result_dir,
)


class TaskLibraryFacadeTest(unittest.TestCase):
    def test_rejects_missing_or_ambiguous_unity_crossing(self):
        for mag in ([10, 5, 1, .1], [-1, -2, -3, -4], [1, 0, 0, -1],
                    [2, -1, 2, -1], [2, 1, 0, 1], [1, 1, 1, 0]):
            with self.subTest(mag=mag), self.assertRaises(ValueError):
                calc_ugbw_and_pm(dict(freq=[1, 2, 3, 4], mag_db=mag, phase_deg=[0]*4))
        for freq in ([1, 1], [0, 1], [1, np.nan], [1], []):
            with self.subTest(freq=freq), self.assertRaises(ValueError):
                calc_ugbw_and_pm(dict(freq=freq, mag_db=[1, -1], phase_deg=[0, -10]))

    def test_unwrapped_ac_and_signed_stb_give_same_negative_margin(self):
        for stb, phase in ((False, [-160, 140]), (True, [20, -40])):
            result = calc_ugbw_and_pm(dict(freq=[10, 20], mag_db=[1, -1], phase_deg=phase),
                                      spectre_loop_gain=stb)
            self.assertEqual(result, {"ugbw": 15., "pm": -10.})

    def test_get_result_dir_prefers_raw_child(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "psf.raw"
            raw.mkdir()

            self.assertEqual(get_result_dir(str(root)), str(raw))

    def test_fetch_dc_value_reads_psf_ascii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / "dcOp.dc").write_text(
                "\n".join(
                    [
                        "HEADER",
                        "VALUE",
                        '"vout" "V" 1.23',
                        '"note" "string" "ok"',
                        "END",
                    ]
                )
            )

            self.assertAlmostEqual(fetch_dc_value(str(raw), "vout"), 1.23)
            self.assertEqual(fetch_dc_value(str(raw), "missing"), 0.0)

    def test_fetch_ac_curves_and_ugbw_read_psf_ascii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / "ac.ac").write_text(
                "\n".join(
                    [
                        "HEADER",
                        "VALUE",
                        '"freq" 10',
                        '"out" (10 0)',
                        '"freq" 100',
                        '"out" (1 0)',
                        '"freq" 1000',
                        '"out" (0.1 0)',
                        "END",
                    ]
                )
            )

            curves = fetch_ac_curves(str(raw), "out")
            metrics = calc_ugbw_and_pm(curves)

            self.assertEqual(curves["freq"].tolist(), [10.0, 100.0, 1000.0])
            self.assertAlmostEqual(float(curves["mag_db"][1]), 0.0)
            self.assertAlmostEqual(metrics["ugbw"], 100.0)
            self.assertAlmostEqual(metrics["pm"], 180.0)

    def test_fetch_tran_settling_reads_psf_ascii(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / "tran.tran.tran").write_text(
                "\n".join(
                    [
                        "HEADER",
                        "VALUE",
                        '"time" 0',
                        '"out" 0.0',
                        '"time" 1e-6',
                        '"out" 0.9',
                        '"time" 2e-6',
                        '"out" 0.96',
                        '"time" 3e-6',
                        '"out" 1.0',
                        "END",
                    ]
                )
            )

            settling = fetch_tran_settling(str(raw), "out", target_val=1.0, error_band=0.05)

            self.assertAlmostEqual(settling, 2e-6)


if __name__ == "__main__":
    unittest.main()
