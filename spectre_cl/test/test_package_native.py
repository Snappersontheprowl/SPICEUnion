"""Exercise installed imports without a checkout or PYTHONPATH on sys.path."""

import subprocess
import sys
import tempfile
import unittest


class InstalledPackageTest(unittest.TestCase):
    def test_standalone_imports(self):
        script = """
from importlib.metadata import distribution
import sys

before = sys.path.copy()
import spectre_interactive as api
from spectre_interactive import service
import spectre_interactive.runtime.process
import spectre_interactive.results
from spectre_interactive.sensitivity.finite_difference import central_difference

dist = distribution('spiceunion-spectre')
assert dist.version
for path in dist.files or ():
    assert path.parts[0] not in {'external', 'pdk', 'src', 'test', 'tests'}, path
assert api.open_circuit is service.open_circuit
assert api.read_circuit_definition is service.read_circuit_definition
assert central_difference(1., 3., 0.5) == 2.
assert sys.path == before
assert not {'external', 'src', 'spiceunion'} & sys.modules.keys()
"""
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run([sys.executable, "-I", "-c", script], cwd=directory, check=True)
