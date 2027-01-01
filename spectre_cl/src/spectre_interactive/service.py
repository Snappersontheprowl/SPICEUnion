"""Published circuit entry: physical state in, named values/Jacobian out."""

from importlib import import_module
import json
from pathlib import Path
import re

from .resources import validate_workers
from .core.definition import CircuitDefinition
from .core.result import JacobianResult
from .evaluation.validation import complete_states, select_samples, validate_service_request


class CircuitService:
    def __init__(self, evaluator, *, sensitivity, method='native_chain'):
        self.evaluator = evaluator
        self.sensitivity = sensitivity
        self.method = method

    @property
    def definition(self):
        return self.evaluator.definition

    def evaluate(self, state, *, sensitivity, metrics=None, parameters=(), method=None,
                 operating_point_devices=()) -> JacobianResult:
        return self.evaluate_many(
            [state], sensitivity=sensitivity, metrics=metrics, parameters=parameters,
            method=method, operating_point_devices=operating_point_devices,
        )[0]

    def evaluate_many(self, states, *, sensitivity, metrics=None, parameters=(), method=None,
                      operating_point_devices=(), sample_ids=None, only_ids=None):
        """Preflight every selected state, preserving the original sample IDs and order."""
        method = validate_service_request(
            sensitivity=sensitivity, parameters=parameters,
            method=method, operating_point_devices=operating_point_devices,
            enabled=self.sensitivity, default_method=self.method,
        )
        if only_ids is not None:
            states, sample_ids = select_samples(states, sample_ids, only_ids)
        return self.evaluator.evaluate_many(
            complete_states(self.definition, states), metrics=metrics, parameters=parameters,
            method=method, operating_point_devices=tuple(operating_point_devices), sample_ids=sample_ids,
        )

    def get_stats_snapshot(self):
        return self.evaluator.get_stats_snapshot()

    def close(self):
        self.evaluator.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.evaluator.__exit__(*exc)


def _recipe(configuration):
    path = Path(configuration).resolve()
    config = json.loads(path.read_text())
    if config.get('schema') != 'spiceunion.circuit/1':
        raise ValueError('Unknown circuit configuration schema')
    module = config['provider']
    if not module.startswith('external.evaluators.') or not all(p.isidentifier() for p in module.split('.')):
        raise ValueError('Circuit provider must be a published external.evaluators module')
    return path, import_module(module)


def _check_identity(definition, expected):
    if not isinstance(definition, CircuitDefinition):
        raise TypeError('Published recipe must return CircuitDefinition')
    if expected is not None:
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('expected_definition_id must be a SHA256 fingerprint')
        if definition.fingerprint != expected:
            raise ValueError('Circuit definition identity mismatch')
    return definition


def read_circuit_definition(configuration, *, expected_definition_id=None) -> CircuitDefinition:
    """Read and verify physical declarations without allocating a solver owner."""
    path, module = _recipe(configuration)
    reader = getattr(module, 'read_definition', None)
    if not callable(reader):
        raise ValueError('Read-only circuit definition is not published by this recipe')
    return _check_identity(reader(path), expected_definition_id)


def open_circuit(configuration, output, *, sensitivity, max_workers=8, method='native_chain',
                 expected_definition_id=None) -> CircuitService:
    """Load a project-owned recipe, never a caller-supplied parser or algorithm."""
    if type(sensitivity) is not bool:
        raise TypeError('sensitivity must be an explicit boolean')
    validate_workers(max_workers)
    if method not in ('native_chain', 'finite_difference'):
        raise ValueError('Unknown derivative method')
    path, module = _recipe(configuration)
    evaluator = module.create_evaluator(path, Path(output),
        sensitivity=sensitivity, max_workers=max_workers, method=method)
    try:
        _check_identity(evaluator.definition, expected_definition_id)
    except BaseException:
        evaluator.close()
        raise
    return CircuitService(evaluator, sensitivity=sensitivity, method=method)
