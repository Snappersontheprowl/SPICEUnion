"""The package API works without private materials or a live simulator."""

from pathlib import Path
import subprocess
import sys
import unittest

from src import spectre_interactive as api
from src.spectre_interactive import circuit_evaluator as recipes
from src.spectre_interactive import service
from src.spectre_interactive.evaluation.validation import prepare_request
from src.spectre_interactive.sensitivity import evaluator as sensitivity


class PublicApiTests(unittest.TestCase):
    def test_one_service_and_one_type_per_contract(self):
        self.assertIs(api.open_circuit, service.open_circuit)
        self.assertIs(api.read_circuit_definition, service.read_circuit_definition)
        self.assertIs(api.CircuitService, service.CircuitService)
        self.assertIs(api.CircuitDefinition, recipes.CircuitDefinition)
        self.assertIs(api.JacobianResult, sensitivity.JacobianResult)
        self.assertTrue(issubclass(api.ResourceLimitError, RuntimeError))

    def test_import_does_not_load_materials_or_solver(self):
        script = """
import sys
from src.spectre_interactive import open_circuit, read_circuit_definition
assert 'external' not in sys.modules
assert 'src.spectre_interactive.session' not in sys.modules
assert 'numpy' not in sys.modules
"""
        subprocess.run([sys.executable, "-S", "-c", script], check=True,
                       cwd=Path(__file__).resolve().parents[1])

    def test_definition_identity_survives_module_split(self):
        definition = api.CircuitDefinition(
            'example', 'r', 'a'*64, (recipes.ParameterSpec('x', 'm', 1.),),
            (recipes.MetricSpec('y', 'V', 'output'),), 'dc')
        # Fingerprint of the same declaration before the contract extraction.
        self.assertEqual(definition.fingerprint,
                         'd2173922ac2ff938c9ea57807b3dc1b5a531ded312101c0bb7fe80c2e2980e5c')

    def test_preflight_snapshots_state_and_axes(self):
        definition = api.CircuitDefinition(
            'example', 'r', 'a'*64,
            (recipes.ParameterSpec('x', 'm', 1., difference=recipes.DifferencePolicy(.25)),),
            (recipes.MetricSpec('y', 'V', 'output'),), 'dc')
        state, columns = {'x': 2.}, ['x']
        request = prepare_request(definition, state, None, columns, 'finite_difference')
        state['x'] = 3.
        columns.clear()
        self.assertEqual(request.center, {'x': 2.})
        self.assertEqual(request.parameters, ('x',))
        self.assertEqual(request.probes, {('x', -1): {'x': 1.75}, ('x', 1): {'x': 2.25}})
