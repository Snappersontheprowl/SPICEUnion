"""Machine-local hard limits shared by managed sessions and batch workers."""

import fcntl
import os
from pathlib import Path
import tempfile


MAX_SPECTRE_PROCESSES = 40
MAX_THREADS_PER_PROCESS = 1


class ResourceLimitError(RuntimeError):
    """No managed process capacity is available; callers must not retry or queue."""


def validate_workers(count):
    if type(count) is not int or not 1 <= count <= MAX_SPECTRE_PROCESSES:
        raise ValueError(f'Simulator workers must be between 1 and {MAX_SPECTRE_PROCESSES}')
    return count


class ProcessSlot:
    """Nonblocking OS lease; never unlink lock files while other owners exist."""

    def __init__(self):
        self.stream = None

    def acquire(self):
        if self.stream is not None:
            raise RuntimeError('Process slot already acquired')
        root = Path(tempfile.gettempdir()) / f'spiceunion-spectre-slots-{os.getuid()}'
        root.mkdir(mode=0o700, exist_ok=True)
        for index in range(MAX_SPECTRE_PROCESSES):
            stream = (root / str(index)).open('a+')
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                stream.close()
                continue
            self.stream = stream
            return
        raise ResourceLimitError(f'Simulator hard process limit exceeded: {MAX_SPECTRE_PROCESSES}')

    def release(self):
        if self.stream is not None:
            fcntl.flock(self.stream, fcntl.LOCK_UN)
            self.stream.close()
            self.stream = None
