from pathlib import Path
import tempfile
import unittest

from src.spectre_interactive.operating_point import read_operating_points


OP = '''HEADER
TYPE
"bsim4" STRUCT(
"region" INT
"vds" FLOAT
"vdsat" FLOAT
"gm" FLOAT
)
VALUE
"M0" "bsim4" (
2
-0.8
-0.2
nan
) PROP(
)
END
'''


class OperatingPointTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_operating_point_reader_is_strict_about_schema_and_required_fields(self):
        path = self.root/"dcOpInfo.info"
        path.write_text(OP)
        self.assertEqual(read_operating_points(path, ["M0"])["M0"]["region"], 2.)
        with self.assertRaises(TypeError):
            read_operating_points(path, "M0")
        for text in (OP.replace("END", ""), OP.replace('"gm" FLOAT\n', ''),
                     OP.replace("2\n-0.8", "1.5\n-0.8"), OP.replace("-0.8", "nan"),
                     OP.replace('"gm" FLOAT', '"vds" FLOAT')):
            path.write_text(text)
            with self.assertRaises(ValueError):
                read_operating_points(path, ["M0"])
        path.write_text(OP)
        with self.assertRaisesRegex(ValueError, "Missing operating-point devices"):
            read_operating_points(path, ["other"])


if __name__ == "__main__":
    unittest.main()
