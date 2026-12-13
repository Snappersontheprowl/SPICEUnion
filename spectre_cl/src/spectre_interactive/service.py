"""Published circuit entry: physical state in, named values/Jacobian out."""

from importlib import import_module
import json
from pathlib import Path

from .resources import validate_workers


class CircuitService:
    def __init__(self, evaluator, *, sensitivity):
        self.evaluator = evaluator
        self.sensitivity = sensitivity

    @property
    def definition(self):
        return self.evaluator.definition

    def evaluate(self, state, *, sensitivity, metrics=None, parameters=(), method='native_chain'):
        if type(sensitivity) is not bool:
            raise TypeError('sensitivity must be an explicit boolean')
        if sensitivity and not self.sensitivity:
            raise ValueError('This owner was opened for performance only')
        if sensitivity != bool(parameters):
            raise ValueError('Sensitivity requests require columns; performance requests forbid columns')
        if set(state) != {p.name for p in self.definition.parameters}:
            raise ValueError('Submit a complete physical parameter state')
        return self.evaluator.evaluate(state, metrics=metrics, parameters=parameters, method=method)

    def evaluate_many(self, states, **request):
        return [self.evaluate(state, **request) for state in states]

    def get_stats_snapshot(self):
        return self.evaluator.get_stats_snapshot()

    def close(self):
        self.evaluator.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.evaluator.__exit__(*exc)


def open_circuit(configuration, output, *, sensitivity, max_workers=8):
    """Load a project-owned recipe, never a caller-supplied parser or algorithm."""
    if type(sensitivity) is not bool:
        raise TypeError('sensitivity must be an explicit boolean')
    validate_workers(max_workers)
    path = Path(configuration).resolve()
    config = json.loads(path.read_text())
    if config.get('schema') != 'spiceunion.circuit/1':
        raise ValueError('Unknown circuit configuration schema')
    module = config['provider']
    if not module.startswith('external.evaluators.') or not all(p.isidentifier() for p in module.split('.')):
        raise ValueError('Circuit provider must be a published external.evaluators module')
    evaluator = import_module(module).create_evaluator(path, Path(output),
                                                      sensitivity=sensitivity, max_workers=max_workers)
    return CircuitService(evaluator, sensitivity=sensitivity)
