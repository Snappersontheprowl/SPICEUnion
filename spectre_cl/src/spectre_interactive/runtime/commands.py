"""Build guarded SKILL expressions, one per line to bound input buffers."""

import math
from numbers import Real
import re


def _validate_parameter(key, value):
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_]\w*", key, flags=re.ASCII):
        raise ValueError("Invalid circuit parameter name")
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError("Circuit parameters must be finite real numbers")


def parameter_updates(parameters):
    commands = []
    for key, value in parameters.items():
        _validate_parameter(key, value)
        commands.append(f'(unless (sclSetAttribute (sclGetParameter top "{key}") "value" {value:.17e}) '
                        f'(error "Parameter update failed: {key}"))')
    return "\n".join(commands)


def attribute_updates(attributes):
    commands = []
    for kind, path, parameter, value in attributes:
        if kind not in ('instance', 'model') or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', path):
            raise ValueError('Invalid scoped parameter target')
        _validate_parameter(parameter, value)
        getter = 'sclGetInstance' if kind == 'instance' else 'sclGetModel'
        commands.append(f'(unless (sclSetAttribute (sclGetParameter ({getter} "{path}") "{parameter}") '
                        f'"value" {value:.17e}) (error "Scoped parameter update failed"))')
    return "\n".join(commands)


def analysis_commands(analyses):
    if analyses is None:
        return ''
    if isinstance(analyses, str):
        raise ValueError('Analysis selection must be a nonempty sequence of names')
    names = tuple(analyses)
    if not names or any(not isinstance(name, str) or not re.fullmatch(
            r'[A-Za-z_][A-Za-z0-9_.]*', name) for name in names) or len(set(names)) != len(names):
        raise ValueError('Analysis selection requires unique valid names')
    return '\n'.join(
        f'(unless (and (sclGetAnalysis "{name}") (sclRunAnalysis (sclGetAnalysis "{name}"))) '
        f'(error "Analysis failed: {name}"))' for name in names)
