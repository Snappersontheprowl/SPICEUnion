import os
import sys
import unittest


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src import spectre_interactive


class SrcPackageLayoutTest(unittest.TestCase):
    def test_src_package_exists_as_canonical_target(self) -> None:
        self.assertEqual(
            spectre_interactive.MIGRATION_STATUS,
            "canonical_only",
        )
        self.assertTrue(spectre_interactive.PACKAGE_ROOT.is_dir())
        self.assertTrue(spectre_interactive.REPO_ROOT.is_dir())


if __name__ == "__main__":
    unittest.main()
