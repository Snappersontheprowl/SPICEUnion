import math
from pathlib import Path
import tempfile
import unittest

from spectre_interactive.psf_ascii_reader import read_complex_sweep, read_scalar_values, read_vector_values
from spectre_interactive.psf_structures import read_structures, structure_cache
from spectre_interactive.results.acmatch import sigma_traces


class ComplexSweepReaderTest(unittest.TestCase):
    def test_scalar_sections_and_first_vector_section(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'op.dc'
            path.write_text('VALUE\n"x" 1\n"x" 2\nEND\nVALUE\n"tag" "STRING" "ok"\nEND\n')
            self.assertEqual(read_scalar_values(path), {'x': 2., 'tag': 'ok'})
            self.assertEqual(read_vector_values(path)['x'].tolist(), [1., 2.])

    def test_cached_structures_are_independent(self):
        with tempfile.TemporaryDirectory() as directory, structure_cache() as cache:
            path = Path(directory) / 'element.info'
            path.write_text('HEADER\nTYPE\n"dev" STRUCT("x" FLOAT DOUBLE)\nVALUE\n"M" "dev" (2)\nEND\n')
            read_structures(path)['M']['values']['x'] = 'changed'
            self.assertEqual(read_structures(path)['M']['values'], {'x': '2'})
            self.assertEqual(cache.hits, 1)

    def test_acmatch_detects_incomplete_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.acmatch'
            fields = ' '.join(f'" {label}" FLOAT DOUBLE' for label in ('Real', 'Imag', 'Mag', 'Phase'))
            path.write_text(f'"analysis type" "acmatch"\nTYPE\n"sigmaOut" STRUCT({fields})\n'
                            'SWEEP\nVALUE\n"freq" 10\n"p" (3 4 5 0)\nEND\n')
            self.assertEqual(sigma_traces(path, ('p',)), ([10.], {'p': [3+4j]}))
            with self.assertRaisesRegex(ValueError, 'final frame'):
                sigma_traces(path, ('p', 'q'))
            path.write_text(path.read_text().replace('END', '"freq" 20\n"q" (1 2 3 0)\nEND'))
            axis, data = sigma_traces(path, ('p', 'q'), allow_missing=True)
            self.assertEqual(axis, [10., 20.])
            self.assertEqual((data['p'][0], data['q'][1]), (3+4j, 1+2j))
            self.assertTrue(math.isnan(data['p'][1].real) and math.isnan(data['q'][0].imag))
            path.write_text(path.read_text().replace('END', ''))
            with self.assertRaisesRegex(ValueError, 'Incomplete ACMatch values'):
                sigma_traces(path, ('p', 'q'), allow_missing=True)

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
