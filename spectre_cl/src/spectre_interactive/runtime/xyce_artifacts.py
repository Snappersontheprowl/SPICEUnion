"""Defer disposal of Xyce scratch files until the caller validates the whole request."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
from pathlib import Path
from stat import S_ISREG
from threading import Lock

_active = ContextVar('xyce_artifacts', default=None)


def record_run(output, info, values):
    collection = _active.get()
    if collection is not None:
        collection.record(output, info, values)


def _identity(path):
    stat = path.lstat()
    if not S_ISREG(stat.st_mode):
        raise ValueError(f'Expected a regular Xyce file: {path}')
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


@dataclass
class _Run:
    output: Path
    record: dict
    files: dict


class _Collection:
    def __init__(self):
        self._lock = Lock()
        self._runs = []
        self._failed = False

    @property
    def outputs(self):
        with self._lock:
            if self._failed:
                return ()
            return tuple(run.output for run in self._runs)

    def record(self, output, info, values):
        with self._lock:
            if info['status'] != 'completed':
                self._failed = True
                return
            names = ['xyce.log', *(f'result.mt{i}' for i in range(info['measurements']))]
            # A transient .PRINT explicitly requested by a recipe is not a parsed sweep.
            if info['sweeps']:
                names.append('result.prn')
            files = {output/name: _identity(output/name) for name in ['batch.json', *names]}
            record = dict(info, retention='compact', raw_measurements=[dict(row) for row in values],
                          removed=names)
            self._runs.append(_Run(output, record, files))

    def finish(self):
        if self._failed:
            return
        # Never infer ownership by scanning a parent directory or reading old logs.
        for run in self._runs:
            if run.output.resolve() != run.output or any(_identity(p) != v for p, v in run.files.items()):
                raise ValueError(f'Xyce output changed before retention: {run.output}')
        for run in self._runs:
            path = run.output/'batch.json'
            pending = path.with_name('compact.json')
            with pending.open('x') as stream:
                json.dump(run.record, stream, allow_nan=False, indent=2)
                stream.write('\n')
            pending.replace(path)
        for run in self._runs:
            for name in run.record['removed']:
                (run.output/name).unlink()


@contextmanager
def xyce_artifacts(retention='full'):
    """Keep complete results by default. Compact only after a successful validation scope."""
    if retention not in ('full', 'compact'):
        raise ValueError("Xyce retention must be 'full' or 'compact'")
    collection = _Collection() if retention == 'compact' else None
    token = _active.set(collection)
    try:
        yield collection
    finally:
        _active.reset(token)
    if collection is not None:
        collection.finish()
