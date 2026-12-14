"""Solver-free definition publication, capability selection and identity locks."""

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.spectre_interactive.circuit_evaluator import (
    CircuitDefinition, CircuitEvaluator, DerivativeCapability, DifferencePolicy, MetricSpec, ParameterSpec,
)
from src.spectre_interactive.service import read_circuit_definition, open_circuit


class CircuitDefinitionTests(unittest.TestCase):
    def definition(self):
        return CircuitDefinition('synthetic', 'r', 'a'*64,
            (ParameterSpec('w', 'm', 1., lower=.5, upper=2., difference=DifferencePolicy(relative_step=.01)),
             ParameterSpec('z', '1', 0., kind='process', difference=DifferencePolicy(absolute_step=.001))),
            (MetricSpec('v', 'V', 'fixed bias voltage'), MetricSpec('i', 'A', 'fixed bias current')),
            'synthetic only', derivative_capabilities=(
                DerivativeCapability('native_chain', ('w',), ('v',), ('accuracy_unvalidated',)),
                DerivativeCapability('finite_difference', ('w', 'z'), ('v', 'i'), ('local_difference',))))

    def test_read_is_immutable_and_has_no_evaluator_or_output(self):
        definition = self.definition()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'circuit.json'
            path.write_text(json.dumps(dict(schema='spiceunion.circuit/1', provider='external.evaluators.synthetic')))
            factory = Mock(side_effect=AssertionError('must not create owner'))
            module = SimpleNamespace(read_definition=Mock(return_value=definition), create_evaluator=factory)
            with patch('src.spectre_interactive.service.import_module', return_value=module):
                actual = read_circuit_definition(path, expected_definition_id=definition.fingerprint)
            self.assertIs(actual, definition)
            factory.assert_not_called()
            self.assertEqual(list(Path(directory).iterdir()), [path])
            with self.assertRaises(FrozenInstanceError):
                actual.name = 'changed'
            self.assertEqual(actual.validate_request(metrics=('v',), parameters=('w',)), (('v',), ('w',)))

    def test_unknown_and_unpublished_pairs_fail_without_provider(self):
        definition = self.definition()
        for rows, columns, method in ((('unknown',), (), 'native_chain'), (('v',), ('unknown',), 'native_chain'),
                                      (('i',), ('w',), 'native_chain'), (('v',), ('z',), 'native_chain'),
                                      (('v',), ('w',), 'unknown')):
            with self.assertRaises(ValueError):
                definition.validate_request(metrics=rows, parameters=columns, method=method)
        definition.validate_request(parameters=('w', 'z'), method='finite_difference')
        factory = Mock()
        with CircuitEvaluator(definition, factory) as owner:
            with self.assertRaisesRegex(ValueError, 'not published'):
                owner.evaluate(parameters=('z',))
        factory.assert_not_called()

    def test_capability_axes_overlap_and_quality_are_checked(self):
        definition = self.definition()
        for capabilities in ((definition.derivative_capabilities[0],)*2,
                             (DerivativeCapability('native_chain', ('bad',), ('v',), ('candidate',)),)):
            with self.assertRaises(ValueError):
                replace(definition, derivative_capabilities=capabilities)
        with self.assertRaises(ValueError):
            DerivativeCapability('native_chain', ('w',), ('v',), ())
        self.assertNotEqual(definition.fingerprint, replace(definition,
            derivative_capabilities=definition.derivative_capabilities[:1]).fingerprint)

    def test_identity_drift_rejected_on_read_and_open_without_start(self):
        definition = self.definition()
        evaluator = CircuitEvaluator(definition, Mock(side_effect=AssertionError('no startup')))
        module = SimpleNamespace(read_definition=lambda _: definition, create_evaluator=lambda *a, **k: evaluator)
        with patch('src.spectre_interactive.service._recipe', return_value=(Path('/synthetic'), module)):
            for expected in ('b'*64, '', True):
                with self.assertRaises(ValueError):
                    read_circuit_definition('/synthetic', expected_definition_id=expected)
            with self.assertRaisesRegex(ValueError, 'identity mismatch'):
                open_circuit('/synthetic', '/unused', sensitivity=False, expected_definition_id='b'*64)
        self.assertEqual(evaluator.get_stats_snapshot()['provider_starts'], 0)
        self.assertEqual(evaluator.get_stats_snapshot()['phase'], 'closed')

    def test_unsupported_recipe_missing_material_and_invalid_type_do_not_fallback(self):
        module = SimpleNamespace(create_evaluator=Mock())
        with patch('src.spectre_interactive.service._recipe', return_value=(Path('/missing'), module)):
            with self.assertRaisesRegex(ValueError, 'not published'):
                read_circuit_definition('/missing')
            module.read_definition = lambda _: None
            with self.assertRaises(TypeError):
                read_circuit_definition('/missing')
            module.read_definition = Mock(side_effect=FileNotFoundError('private source missing'))
            with self.assertRaises(FileNotFoundError):
                read_circuit_definition('/missing')
        module.create_evaluator.assert_not_called()
