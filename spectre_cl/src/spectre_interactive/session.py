"""Bounded, explicitly owned Spectre SKILL session without automatic restarts."""

from __future__ import annotations

import logging
import math
import os
from pathlib import Path
import queue
import re
import shutil
import threading
import time
import uuid

from .resources import ProcessSlot
from .runtime import commands, process as child


class InteractiveSession:
    """Run an immutable deck repeatedly; circuit policy and parsing stay outside."""

    def __init__(self, netlist, output, *, timeout=90., executable=None, warning_policy="error"):
        self.netlist, self.output = Path(netlist).resolve(), Path(output).absolute()
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Session timeout must be finite and positive")
        if executable is None:
            executable = os.environ.get("SPICEUNION_SPECTRE") or "spectre"
        self.timeout, self.executable = timeout, executable
        if warning_policy not in ('error', 'record'):
            raise ValueError('warning_policy must be error or record')
        self.warning_policy = warning_policy
        self.warnings = []
        self.process = None
        self._slot = ProcessSlot()
        self._closing = False
        self._events = queue.Queue()
        self._lock = threading.RLock()
        self._reader = None
        self._log = None
        self._sequence = 0
        self._token = "SU_" + uuid.uuid4().hex
        self.startup_seconds = None

    @property
    def pid(self):
        return None if self.process is None else self.process.pid

    def _transport_error(self, message):
        code = self.process.poll() if self.process is not None else None
        return RuntimeError(f"{message} (pid={self.pid}, returncode={code}, "
                            f"sequence={self._sequence}, log={self.output / 'transcript.log'})")

    def _send(self, command):
        try:
            self.process.stdin.write(command)
            self.process.stdin.flush()
        except OSError as error:
            raise self._transport_error(f"Spectre command write failed: {error}") from error

    def _wait(self, marker):
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Spectre response timeout: " + marker)
            try:
                line = self._events.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError("Spectre response timeout: " + marker) from None
            if line is None:
                raise self._transport_error("Spectre exited before response: " + marker)
            if isinstance(line, Exception):
                raise self._transport_error(f"Spectre output reader failed: {line}") from line
            if re.search(r"(?:^|\s)WARNING \(", line):
                self.warnings.append({'request_sequence': self._sequence, 'message': line.strip()})
                if self.warning_policy == 'error':
                    raise RuntimeError("Spectre rejected request: " + line.strip())
            if re.search(r"(?:^|\s)(?:ERROR \(|FATAL \(|Error found by spectre|\*Error\*)", line):
                raise RuntimeError("Spectre rejected request: " + line.strip())
            response = re.sub(r'^(?:> )+', '', line.strip())
            if response == marker or response.startswith(marker+' ') or (
                    marker == 'Entering Skill interactive front end' and marker in line):
                return response

    def start(self):
        with self._lock:
            if self.process is not None:
                raise RuntimeError("Session is already started; restart must be explicit")
            self.output.mkdir(parents=True, exist_ok=False)
            raw = self.output / "raw"
            raw.mkdir()
            self._raw_stat = raw.stat()
            self._log = (self.output / "transcript.log").open("w")
            started = time.perf_counter()
            try:
                self._slot.acquire()
                self.process = child.launch(self.executable, self.netlist, self.output)
                self._reader = threading.Thread(target=child.stream_output,
                    args=(self.process, self._log, self._events), daemon=True)
                self._reader.start()
                self._wait("Entering Skill interactive front end")
                marker = self._token + "_READY"
                self._send(f'(progn (setq top (sclGetCircuit "")) (printf "{marker}\\n"))\n')
                self._wait(marker)
                self.startup_seconds = time.perf_counter() - started
            except BaseException:
                self._close_after_failure()
                raise
            return self

    _updates = staticmethod(commands.parameter_updates)
    _attribute_updates = staticmethod(commands.attribute_updates)

    def run(self, parameters, *, attributes=(), analyses=None, clear_raw=False):
        """Run all analyses, or an explicit ordered selection including controls."""
        return self._request(parameters, analyze=True, attributes=attributes,
                             analyses=analyses, clear_raw=clear_raw)

    def set_parameters(self, parameters, *, attributes=()):
        """Restore inputs without needlessly running another analysis."""
        return self._request(parameters, analyze=False, attributes=attributes)

    def _request(self, parameters, *, analyze, attributes, analyses=None, clear_raw=False):
        updates = self._updates(parameters)+'\n'+self._attribute_updates(attributes)
        selected = commands.analysis_commands(analyses)
        with self._lock:
            if self.process is None or self._closing:
                raise RuntimeError("Spectre session is not running")
            try:
                self._sequence += 1
                if self.process.poll() is not None:
                    raise self._transport_error("Spectre session is not running")
                if clear_raw:
                    self._clear_raw()
                marker = f"{self._token}_{self._sequence}"
                expression = '(sclRun "all")' if analyze and analyses is None else 't'
                command = updates+'\n'+selected+f'\n(printf "{marker} %L\\n" {expression})\n'
                started = time.perf_counter()
                self._send(command)
                response = self._wait(marker)
                if response != marker + " t":
                    raise RuntimeError("Spectre analysis returned failure: " + response)
            except BaseException:
                self._close_after_failure()
                raise
            return time.perf_counter() - started

    def _clear_raw(self):
        # Partial analysis plans may intentionally retain earlier results.
        raw = self.output / "raw"
        if not os.path.samestat(raw.lstat(), self._raw_stat):
            raise RuntimeError("Session raw directory was replaced")
        for child_path in raw.iterdir():
            if child_path.is_symlink() or not child_path.is_dir():
                child_path.unlink()
            else:
                shutil.rmtree(child_path)

    def _close_after_failure(self):
        try:
            self.close()
        except Exception:
            logging.exception("Spectre cleanup failed while handling an earlier error")

    def close(self):
        with self._lock:
            process = self.process
            if process is not None:
                self._closing = True
                child.shutdown(process, self._reader)
                self.process = None
            self._slot.release()
            if self._log:
                self._log.close()
                self._log = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        if exc[0] is None:
            self.close()
        else:
            self._close_after_failure()
