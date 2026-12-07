import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "check_materials_boundary.py"
SPEC = importlib.util.spec_from_file_location("materials_boundary", SCRIPT)
boundary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boundary)


class MaterialBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.previous = Path.cwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, self.previous)
        self.git("init", "-q")
        self.git("config", "user.name", "Boundary Test")
        self.git("config", "user.email", "boundary@example.invalid")
        self.git("commit", "--allow-empty", "-qm", "public baseline")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def commit_file(self, file):
        target = Path(file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("synthetic fixture\n")
        self.git("add", "--", file)
        self.git("commit", "-qm", "fixture")

    def test_public_tree_is_allowed(self):
        boundary.check_tree(self.base)

    def test_private_tree_is_rejected(self):
        self.commit_file("external/sentinel.txt")
        with self.assertRaises(ValueError):
            boundary.check_tree("HEAD")

    def test_legacy_material_path_is_rejected(self):
        self.commit_file("spectre_cl/external/sentinel.txt")
        with self.assertRaises(ValueError):
            boundary.check_tree("HEAD")

    def test_gitlink_is_allowed(self):
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},external")
        self.git("commit", "-qm", "material pointer")
        boundary.check_tree("HEAD")

    def test_deleted_material_in_ancestor_is_still_rejected(self):
        self.commit_file("external/sentinel.txt")
        self.git("rm", "-qr", "external")
        self.git("commit", "-qm", "remove fixture")
        tip = self.git("rev-parse", "HEAD")
        boundary.check_tree(tip)
        with self.assertRaises(ValueError):
            boundary.check_push([f"refs/heads/main {tip} refs/heads/main {self.base}"])

    def test_new_branch_checks_full_history(self):
        self.commit_file("external/sentinel.txt")
        tip = self.git("rev-parse", "HEAD")
        with self.assertRaises(ValueError):
            boundary.check_push([f"refs/heads/new {tip} refs/heads/new {'0' * 40}"])

    def test_branch_deletion_does_not_require_tree(self):
        with patch.object(boundary, "git", side_effect=AssertionError("unexpected git call")):
            boundary.check_push([f"refs/heads/main {'0' * 40} refs/heads/main {self.base}"])


if __name__ == "__main__":
    unittest.main()
