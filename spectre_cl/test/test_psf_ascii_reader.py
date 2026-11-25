import math
from pathlib import Path
import tempfile
import unittest

from src.spectre_interactive.psf_ascii_reader import read_complex_sweep


class ComplexSweepReaderTest(unittest.TestCase):
    def test_nonfinite_complex_values_are_preserved_not_dropped(self):
        for value in ('nan 0', '0 NaN', 'inf 0', '0 -Inf'):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'stb.stb'
                path.write_text(f'VALUE\n"freq" 1\n"loopGain" (10 0)\n'
                                f'"freq" 2\n"loopGain" ({value})\nEND\n')
                frequency, gain = read_complex_sweep(path)
                self.assertEqual(frequency.tolist(), [1., 2.])
                self.assertEqual(len(gain), 2)
                self.assertFalse(math.isfinite(gain[1].real) and math.isfinite(gain[1].imag))


if __name__ == '__main__':
    unittest.main()
