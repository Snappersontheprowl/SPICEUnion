"""Published circuit entry: physical state in, named values/Jacobian out."""

from importlib import import_module
import json
from pathlib import Path
import threading
from collections.abc import Mapping

from .resources import validate_workers


class CircuitService:
    def __init__(self, evaluator, *, sensitivity, method='native_chain'):
        self.evaluator = evaluator
        self.sensitivity = sensitivity
        self.method = method
        self._lock = threading.RLock()

    @property
    def definition(self):
        return self.evaluator.definition

    def evaluate(self, state, *, sensitivity, metrics=None, parameters=(), method=None,
                 operating_point_devices=()):
        if type(sensitivity) is not bool:
            raise TypeError('sensitivity must be an explicit boolean')
        if sensitivity and not self.sensitivity:
            raise ValueError('This owner was opened for performance only')
        if sensitivity != bool(parameters):
            raise ValueError('Sensitivity requests require columns; performance requests forbid columns')
        method = method or self.method
        if sensitivity and method == 'native_chain' and self.method != 'native_chain':
            raise ValueError('This owner was prepared for finite differences, not native derivatives')
        if not isinstance(state, Mapping) or set(state) != {p.name for p in self.definition.parameters}:
            raise ValueError('Submit a complete physical parameter state')
        if (not isinstance(operating_point_devices, (tuple, list))
                or any(not isinstance(name, str) or not name for name in operating_point_devices)
                or len(set(operating_point_devices)) != len(operating_point_devices)):
            raise ValueError('Operating-point devices must be unique names')
        if operating_point_devices and sensitivity:
            raise ValueError('Operating-point extraction requires a performance-only request')
        with self._lock:
            result = self.evaluator.evaluate(state, metrics=metrics, parameters=parameters, method=method)
            if operating_point_devices:
                from .operating_point import read_operating_points
                from .psf_ascii_reader import find_raw_dir
                try:
                    raw = find_raw_dir(result.metadata['provider']['raw'])
                    points = read_operating_points(raw/'dcOpInfo.info', operating_point_devices)
                    result.metadata.update(operating_points=points, operating_point_status='success', operating_point_error='')
                except (OSError, ValueError, KeyError) as error:
                    result.metadata.update(operating_points={}, operating_point_status='missing', operating_point_error=str(error))
            return result

    def evaluate_many(self, states, **request):
        return [self.evaluate(state, **request) for state in states]

    def get_stats_snapshot(self):
        return self.evaluator.get_stats_snapshot()

    def close(self):
        with self._lock:
            self.evaluator.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        with self._lock:
            return self.evaluator.__exit__(*exc)


def open_circuit(configuration, output, *, sensitivity, max_workers=8, method='native_chain'):
    """Load a project-owned recipe, never a caller-supplied parser or algorithm."""
    if type(sensitivity) is not bool:
        raise TypeError('sensitivity must be an explicit boolean')
    validate_workers(max_workers)
    if method not in ('native_chain', 'finite_difference'):
        raise ValueError('Unknown derivative method')
    path = Path(configuration).resolve()
    config = json.loads(path.read_text())
    if config.get('schema') != 'spiceunion.circuit/1':
        raise ValueError('Unknown circuit configuration schema')
    module = config['provider']
    if not module.startswith('external.evaluators.') or not all(p.isidentifier() for p in module.split('.')):
        raise ValueError('Circuit provider must be a published external.evaluators module')
    evaluator = import_module(module).create_evaluator(path, Path(output),
                                                      sensitivity=sensitivity, max_workers=max_workers, method=method)
    return CircuitService(evaluator, sensitivity=sensitivity, method=method)
