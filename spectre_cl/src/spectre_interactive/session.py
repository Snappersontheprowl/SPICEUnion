"""Bounded, explicitly owned Spectre SKILL session without automatic restarts."""

from __future__ import annotations

import math
from numbers import Real
from pathlib import Path
import queue
import re
import subprocess
from .resources import ProcessSlot
import threading
import time
import uuid


class InteractiveSession:
    """Run an immutable deck repeatedly; circuit policy and parsing stay outside."""

    def __init__(self, netlist, output, *, timeout=90., executable="spectre", warning_policy="error"):
        self.netlist, self.output = Path(netlist).resolve(), Path(output).resolve()
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Session timeout must be finite and positive")
        self.timeout, self.executable = timeout, executable
        if warning_policy not in ('error', 'record'):
            raise ValueError('warning_policy must be error or record')
        self.warning_policy = warning_policy
        self.warnings = []
        self.process = None
        self._slot = ProcessSlot()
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

    def _read(self, process, log):
        try:
            for line in process.stdout:
                log.write(line)
                log.flush()
                self._events.put(line)
        finally:
            self._events.put(None)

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
                raise RuntimeError("Spectre exited before response: " + marker)
            if re.search(r"(?:^|\s)WARNING \(", line):
                self.warnings.append({'request_sequence': self._sequence, 'message': line.strip()})
                if self.warning_policy == 'error':
                    raise RuntimeError("Spectre rejected request: " + line.strip())
            if re.search(r"(?:^|\s)(?:ERROR \(|FATAL \(|\*Error\*)", line):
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
            (self.output / "raw").mkdir()
            self._log = (self.output / "transcript.log").open("w")
            command = [self.executable, self.netlist.name, "+interactive", "-64", "+mt=1",
                       "-format", "psfascii", "-raw", str(self.output / "raw"),
                       "+log", str(self.output / "spectre.out"), "+lqtimeout", "30"]
            started = time.perf_counter()
            try:
                self._slot.acquire()
                self.process = subprocess.Popen(command, cwd=self.netlist.parent, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                    errors="replace", bufsize=1)
                self._reader = threading.Thread(target=self._read, args=(self.process, self._log), daemon=True)
                self._reader.start()
                self._wait("Entering Skill interactive front end")
                marker = self._token + "_READY"
                self.process.stdin.write(f'(progn (setq top (sclGetCircuit "")) (printf "{marker}\\n"))\n')
                self.process.stdin.flush()
                self._wait(marker)
                self.startup_seconds = time.perf_counter() - started
            except BaseException:
                self.close()
                raise
            return self

    @staticmethod
    def _updates(parameters):
        commands = []
        for key, value in parameters.items():
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_]\w*", key, flags=re.ASCII):
                raise ValueError("Invalid circuit parameter name")
            if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
                raise ValueError("Circuit parameters must be finite real numbers")
            commands.append(f'(unless (sclSetAttribute (sclGetParameter top "{key}") "value" {value:.17e}) '
                            f'(error "Parameter update failed: {key}"))')
        return " ".join(commands)

    @staticmethod
    def _attribute_updates(attributes):
        commands = []
        for kind, path, parameter, value in attributes:
            if kind not in ('instance', 'model') or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', path):
                raise ValueError('Invalid scoped parameter target')
            InteractiveSession._updates({parameter: value})
            getter = 'sclGetInstance' if kind == 'instance' else 'sclGetModel'
            commands.append(f'(unless (sclSetAttribute (sclGetParameter ({getter} "{path}") "{parameter}") '
                            f'"value" {value:.17e}) (error "Scoped parameter update failed"))')
        return ' '.join(commands)

    def run(self, parameters, *, attributes=(), analyses=None):
        """Run all analyses, or an explicit ordered selection including controls."""
        return self._request(parameters, analyze=True, attributes=attributes, analyses=analyses)

    def set_parameters(self, parameters, *, attributes=()):
        """Restore inputs without needlessly running another analysis."""
        return self._request(parameters, analyze=False, attributes=attributes)

    @staticmethod
    def _analysis_commands(analyses):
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

    def _request(self, parameters, *, analyze, attributes, analyses=None):
        updates = self._updates(parameters)+' '+self._attribute_updates(attributes)
        selected = self._analysis_commands(analyses)
        with self._lock:
            if self.process is None or self.process.poll() is not None:
                raise RuntimeError("Spectre session is not running")
            self._sequence += 1
            marker = f"{self._token}_{self._sequence}"
            expression = '(sclRun "all")' if analyze and analyses is None else 't'
            # SKILL's interactive input buffer cannot accept an arbitrarily long
            # line; each guarded update is a complete, bounded expression.
            updates = updates.replace(') (unless ', ')\n(unless ')
            command = updates+'\n'+selected+f'\n(printf "{marker} %L\\n" {expression})\n'
            started = time.perf_counter()
            try:
                self.process.stdin.write(command)
                self.process.stdin.flush()
                response = self._wait(marker)
                if response != marker + " t":
                    raise RuntimeError("Spectre analysis returned failure: " + response)
            except BaseException:
                self.close()
                raise
            return time.perf_counter() - started

    def close(self):
        with self._lock:
            process = self.process
            if process is not None:
                if process.poll() is None:
                    try:
                        process.stdin.write("(sclQuit)\n")
                        process.stdin.flush()
                        process.wait(timeout=2)
                    except (OSError, subprocess.TimeoutExpired):
                        process.kill()
                        process.wait(timeout=5)
                if self._reader:
                    self._reader.join(timeout=2)
                for stream in (process.stdin, process.stdout):
                    if stream:
                        stream.close()
                self.process = None
            self._slot.release()
            if self._log:
                self._log.close()
                self._log = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()
