"""One isolated Ngspice batch process per physical state, with explicit inputs."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import numpy as np

from ..core.values import axis_names, finite_real
from ..resources import ProcessSlot
from ..results.ngspice import measurements, read_table


class NgspiceError(RuntimeError):
    """Failed solver process or incomplete analysis, with retained diagnostics."""


@dataclass(frozen=True)
class BatchResult:
    directory: Path
    scalars: dict[str, float]
    tables: dict[str, np.ndarray]


@contextmanager
def _process_slot():
    slot = ProcessSlot()
    slot.acquire()
    try:
        yield
    finally:
        slot.release()


def _relative(name):
    path = Path(name)
    if path.is_absolute() or '..' in path.parts or not path.name:
        raise ValueError(f'Expected a relative batch path: {name}')
    return path


def _names(names):
    names = axis_names(names, 'Ngspice names', empty=True)
    if len(set(n.lower() for n in names)) != len(names):
        raise ValueError('Ngspice names are case insensitive')
    return names


class NgspiceBatch:
    """Run trusted decks. Staging is explicit so previous results cannot be copied in."""

    def __init__(self, executable=None, *, timeout=60.0):
        if executable is None:
            executable = os.environ.get('SPICEUNION_NGSPICE', 'ngspice')
        binary = shutil.which(os.fspath(executable))
        if not binary:
            raise FileNotFoundError(f'No Ngspice executable: {executable}')
        self.executable = str(Path(binary).resolve())
        self.timeout = finite_real(timeout, 'timeout')
        if self.timeout <= 0:
            raise ValueError('timeout must be positive')
        with _process_slot():
            info = subprocess.run([self.executable, '-v'], capture_output=True, text=True,
                                  timeout=10, check=True)
        version = re.search(r'ngspice(?:-| revision )(\d+(?:\.\d+)*)\b', info.stdout + info.stderr, re.I)
        if not version:
            raise ValueError(f'Unrecognized Ngspice version: {self.executable}')
        self.version = version[1]

    def run(self, root, deck, *, inputs, model_dirs=None, parameters=None,
            parameter_file='parameters.inc', scalars=(), tables=None) -> BatchResult:
        """Paths are relative to a fresh run directory. Tables are local to the deck."""
        deck = _relative(deck)
        sources = {_relative(p): Path(src) for p, src in inputs.items()}
        if len(sources) != len(inputs):
            raise ValueError('Multiple inputs map to the same path')
        if deck not in sources:
            raise ValueError('Include the entry deck in inputs')
        scalars = _names(scalars)
        tables = {key: tuple(columns) for key, columns in (tables or {}).items()}
        if not (scalars or tables):
            raise ValueError('Declare at least one output')
        for key, columns in tables.items():
            if _relative(key).name != key or not columns or len(set(columns)) != len(columns):
                raise ValueError(f'Invalid table name or columns: {key}')
        params = ''
        if parameters:
            for key in _names(tuple(parameters)):
                value = finite_real(parameters[key], key)
                params += f'.param {key}={value:.17g}\n'
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix='ngspice_', dir=root))
        work = folder / deck.parent
        # Create ordinary inputs first. Never write through a staged model symlink.
        for name, src in sources.items():
            dst = folder / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        if params:
            dst = folder / _relative(parameter_file)
            dst.parent.mkdir(parents=True, exist_ok=True)
            with dst.open('x') as fp:
                fp.write(params)
        for name, src in (model_dirs or {}).items():
            dst = folder / _relative(name)
            if dst.parent.resolve() != dst.parent or not Path(src).is_dir():
                raise ValueError(f'Invalid model directory: {name}')
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(Path(src).resolve(), target_is_directory=True)
        metadata, log = folder / 'batch.json', folder / 'ngspice.log'
        for name in tables:
            if os.path.lexists(work / name) or work / name in (metadata, log):
                raise ValueError(f'Output collides with an input: {name}')
        command = [self.executable, '-n', '-b', './' + deck.name]
        with metadata.open('x') as fp:
            json.dump(dict(command=command, version=self.version, deck=str(deck),
                           timeout=self.timeout, scalars=scalars, tables=tables), fp, indent=2)
        with _process_slot(), log.open('xb') as output:
            try:
                process = subprocess.run(command, cwd=work, timeout=self.timeout,
                                         env=dict(os.environ, OMP_NUM_THREADS='1', OMP_THREAD_LIMIT='1'),
                                         stdin=subprocess.DEVNULL, stdout=output,
                                         stderr=subprocess.STDOUT)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError(f'Ngspice timed out, see {log}') from exc
        text = log.read_text(errors='replace')
        # Errors inside .control may be followed by a successful quit.
        failure = re.search(
            r'(?im)^[ \t]*(?:fatal\b|error\b|undefined parameter\b|cannot compute substitute|'
            r'.*simulation\(s\) aborted|.*analysis aborted|.*measure\b.*\bfailed\b|'
            r'\w+[ \t]*=[ \t]*failed\b).*', text)
        if process.returncode or failure:
            detail = failure[0].strip() if failure else f'exit {process.returncode}'
            raise NgspiceError(f'{detail}, see {log}')
        try:
            values = measurements(text, scalars)
            data = {key: read_table(work / key, columns) for key, columns in tables.items()}
        except (OSError, ValueError) as exc:
            raise NgspiceError(f'{exc}, see {log}') from exc
        return BatchResult(folder, values, data)
