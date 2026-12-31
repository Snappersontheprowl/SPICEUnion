"""Single-process Xyce execution for caller-owned input decks."""
from __future__ import annotations

from concurrent.futures import CancelledError
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time

from ..results.xyce import Sweep, read_measurements, read_sweeps
from .batch import check_cancelled, run_child
from .xyce_artifacts import record_run, xyce_artifacts

__all__ = ['XyceBatch', 'XyceResult', 'xyce_artifacts']


@dataclass(frozen=True)
class XyceResult:
    output: Path
    measurements: tuple[dict[str, float | None], ...]
    sweeps: tuple[Sweep, ...]


def _digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


class XyceBatch:
    """One isolated Xyce invocation per run. Never reuse an output directory."""

    def __init__(self, executable=None, *, timeout=60.):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('Xyce timeout must be finite and positive')
        if executable is None:
            executable = os.environ.get('SPICEUNION_XYCE') or 'Xyce'
        binary = shutil.which(os.path.expanduser(executable))
        if not binary:
            raise FileNotFoundError(f'Xyce executable not found: {executable}')
        self.executable = Path(binary).resolve()
        self.timeout = timeout
        self.version = subprocess.check_output(
            [self.executable, '-v'], timeout=10, stderr=subprocess.STDOUT, text=True).strip()
        if 'Xyce Release' not in self.version:
            raise ValueError(f'Unrecognized Xyce version: {self.version}')
        self.sha256 = _digest(self.executable)

    def run(self, netlist, output, *, measurements=0, required=(), sweeps=0, cancellation=None):
        """Request exact counts of transient measurement files and/or indexed sweeps."""
        if any(type(n) is not int or n < 0 for n in (measurements, sweeps)) or not (measurements or sweeps):
            raise ValueError('Specify expected Xyce output counts')
        required = tuple(required)
        if required and not measurements:
            raise ValueError('Required measurements need a positive file count')
        deck = Path(netlist).resolve(strict=True)
        output = Path(output).resolve()
        # Xyce searches the original deck directory for relative .include files.
        command = [str(self.executable), '-o', 'result', str(deck)]
        info = dict(command=command, version=self.version, executable_sha256=self.sha256,
                    netlist_sha256=_digest(deck), timeout=self.timeout, measurements=measurements,
                    sweeps=sweeps, required=required, status='failed')
        output.mkdir(parents=True, exist_ok=False)
        started = time.monotonic()
        read_started = None
        values = ()
        try:
            self._solve(output, command, info, cancellation)
            read_started = time.monotonic()
            check_cancelled(cancellation)
            files = {p.name for p in output.glob('result.mt*')}
            if files != {f'result.mt{i}' for i in range(measurements)}:
                raise ValueError(f'Unexpected Xyce measurement files: {sorted(files)}')
            values = tuple(read_measurements(output/f'result.mt{i}', required=required)
                           for i in range(measurements))
            curves = read_sweeps(output/'result.prn') if sweeps else ()
            if len(curves) != sweeps:
                raise ValueError(f'Expected {sweeps} Xyce sweeps, found {len(curves)}')
            info['status'] = 'completed'
            return XyceResult(output, values, curves)
        except BaseException as error:
            if isinstance(error, CancelledError):
                info['status'] = 'cancelled'
            info['error'] = f'{type(error).__name__}: {error}'
            raise
        finally:
            finished = time.monotonic()
            info['solve_seconds'] = (read_started if read_started is not None else finished) - started
            info['read_seconds'] = finished - read_started if read_started is not None else 0.
            info['elapsed_seconds'] = finished - started
            (output/'batch.json').write_text(json.dumps(info, indent=2)+'\n')
            record_run(output, info, values)

    def _solve(self, output, command, info, cancellation):
        env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
        log = output/'xyce.log'
        with log.open('w') as stream:
            code = run_child(command, cwd=output, stream=stream, env=env, timeout=self.timeout,
                             cancellation=cancellation, record=info)
        with log.open(errors='replace') as stream:
            failed = any('DC Operating Point Failed' in line or 'Time step too small' in line
                         for line in stream)
        if code or failed:
            raise RuntimeError(f'Xyce did not complete (exit {code}), see {log}')
