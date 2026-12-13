import logging
import os
import shutil
import subprocess
import time
from typing import Dict, Optional
from .resources import ProcessSlot, ResourceLimitError


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

DEBUG: bool = False


class SpectreDaemon:
    """
    Spectre 守护进程驱动器 (SKILL Mode 版本)
    """

    def __init__(self, worker_id: int, netlist_path: str, work_dir_base: str = "/dev/shm/rose_workers"):
        self.worker_id = worker_id
        self.netlist_path = netlist_path
        self.work_dir_base = work_dir_base
        self.work_dir = os.path.join(work_dir_base, f"worker_{worker_id}")
        self.process: Optional[subprocess.Popen] = None
        self.is_active = False
        self._slot = ProcessSlot()

    def _prepare_workspace(self) -> None:
        """初始化工作目录"""
        os.makedirs(self.work_dir_base, exist_ok=True)
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

    def _discard_process(self, graceful: bool = False) -> None:
        """回收失效的 Spectre 进程句柄。"""
        process = self.process
        self.is_active = False

        if process is None:
            self._slot.release()
            return

        if process.poll() is None:
            if graceful:
                try:
                    if process.stdin and not process.stdin.closed:
                        process.stdin.write("(sclQuit)\n")
                        process.stdin.flush()
                        process.wait(timeout=2)
                    else:
                        graceful = False
                except Exception:
                    graceful = False
            if not graceful:
                process.kill()
                # Do not remove workspaces until the child has actually exited.
                # On failure retain the handle so cleanup can be retried.
                process.wait(timeout=2)
        self.process = None
        self._slot.release()
        for stream_name in ("stdin", "stdout"):
            stream = getattr(process, stream_name, None)
            if stream is None:
                continue
            try:
                stream.close()
            except Exception:
                pass

    def start(self) -> None:
        """启动 Spectre 进程并初始化 SKILL 环境"""
        self._prepare_workspace()

        cmd = [
            "spectre",
            self.netlist_path,
            "+interactive",
            "+mt=1",
            "-64",
            "-o",
            self.work_dir,
        ]
        if DEBUG:
            logger.info("[Worker %s] Starting daemon...", self.worker_id)

        try:
            self._slot.acquire()
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=self.work_dir,
            )

            handshake_ok = False
            init_output = []
            if DEBUG:
                logger.info("[Worker %s] Handshaking...", self.worker_id)
            while True:
                line = self.process.stdout.readline()
                if not line:
                    break
                line = line.strip()
                init_output.append(line)
                if len(init_output) > 12:
                    init_output.pop(0)
                if DEBUG:
                    print(f"[Spectre Init] {line}")

                if "Entering Skill interactive front end" in line:
                    handshake_ok = True
                    if DEBUG:
                        logger.info("[Worker %s] Handshake successful!", self.worker_id)
                    break

            if not handshake_ok:
                return_code = self.process.poll()
                recent_output = " | ".join(line for line in init_output if line)
                self._discard_process(graceful=False)
                raise RuntimeError(
                    f"Spectre handshake failed (returncode={return_code}, "
                    f"work_dir={self.work_dir}, recent_output={recent_output or 'no output'})"
                )

            if DEBUG:
                logger.info("[Worker %s] Initializing SKILL circuit handle...", self.worker_id)
            if self.process.stdin is None:
                self._discard_process(graceful=False)
                raise RuntimeError("Spectre stdin is unavailable after handshake.")
            self.process.stdin.write('(setq top (sclGetCircuit ""))\n')
            self.process.stdin.flush()

            time.sleep(0.2)
            self.is_active = True
        except Exception as exc:
            self._discard_process(graceful=False)
            logger.error("[Worker %s] Failed to start daemon: %s", self.worker_id, exc)
            raise

    def run_step(self, params: Dict[str, float], timeout: int = 60, restart_attempts: int = 1) -> bool:
        max_attempts = max(1, restart_attempts + 1)

        for attempt in range(1, max_attempts + 1):
            try:
                if not self.is_active or self.process is None or self.process.poll() is not None:
                    self.start()

                if self.process is None or self.process.stdin is None:
                    raise RuntimeError("Spectre process is not available for command dispatch.")

                cmds = ["(progn"]
                for key, val in params.items():
                    cmds.append(
                        f'(sclSetAttribute (sclGetParameter top "{key}") "value" {val:.6e})'
                    )

                cmds.append('(sclRun "all"))\n')

                full_cmd = " ".join(cmds)
                self.process.stdin.write(full_cmd)
                self.process.stdin.flush()

                return self._wait_for_completion(timeout)

            except ResourceLimitError:
                self._discard_process(graceful=False)
                raise
            except TimeoutError as exc:
                logger.error("[Worker %s] %s", self.worker_id, exc)
                return False
            except (BrokenPipeError, OSError, RuntimeError) as exc:
                logger.error("[Worker %s] Error during simulation: %s", self.worker_id, exc)
                self._discard_process(graceful=False)
                if attempt < max_attempts:
                    logger.warning(
                        "[Worker %s] Restarting daemon after transport failure (attempt %s/%s).",
                        self.worker_id,
                        attempt,
                        max_attempts - 1,
                    )
                    continue
                return False
            except Exception as exc:
                logger.error("[Worker %s] Unexpected error during simulation: %s", self.worker_id, exc)
                self._discard_process(graceful=False)
                return False

        return False

    def _wait_for_completion(self, timeout: int) -> bool:
        """解析 stdout 寻找结束标志 (适配 SKILL 模式)"""
        if self.process is None or self.process.stdout is None:
            raise RuntimeError("Spectre process stdout is unavailable while waiting for completion.")

        start_time = time.time()
        seen_resource_stats = False

        while True:
            if time.time() - start_time > timeout:
                self._discard_process(graceful=False)
                raise TimeoutError(f"Simulation timed out after {timeout}s.")

            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("Spectre process terminated before signaling completion.")

            line = line.strip()
            if not line:
                continue

            if DEBUG:
                print(f"[Spectre Run] {line}")

            if line.startswith(("ERROR (", "FATAL (", "Error found by spectre", "Fatal error")):
                logger.error("[Worker %s] Spectre rejected the run: %s", self.worker_id, line)
                self._discard_process(graceful=False)
                return False

            if "Peak resident memory used" in line:
                seen_resource_stats = True

            if seen_resource_stats and line == "t":
                return True

            if "spectre completes" in line and "0 errors" in line:
                return True

            if line == "nil" and seen_resource_stats:
                logger.error("[Worker %s] Simulation command returned nil (failure).", self.worker_id)
                return False

    def stop(self) -> None:
        """优雅关闭"""
        self._discard_process(graceful=True)
