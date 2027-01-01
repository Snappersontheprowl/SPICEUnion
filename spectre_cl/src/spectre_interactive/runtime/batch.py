"""Bounded batch scheduling and interruptible subprocess groups for file-based solvers."""

from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from contextvars import copy_context
from dataclasses import dataclass
import os
from queue import Empty, SimpleQueue
import signal
import subprocess
import time

from ..resources import ProcessSlot, validate_workers


@dataclass(frozen=True)
class BatchShard:
    """One homogeneous input table. Positions refer to the original request."""
    group: int
    positions: tuple[int, ...]


def grouped_shards(keys, max_workers, *, max_rows=None):
    """Group equal template keys in first-seen order, then balance rows within each key."""
    validate_workers(max_workers)
    if max_rows is not None and (type(max_rows) is not int or max_rows < 1):
        raise ValueError('Expected a positive shard row limit')
    groups = {}
    for i, key in enumerate(keys):
        groups.setdefault(key, []).append(i)
    buckets = list(groups.values())
    counts = [1 if max_rows is None else (len(rows)+max_rows-1)//max_rows for rows in buckets]
    # Row limits may require more jobs than workers. Otherwise split the largest
    # remaining tables until there is enough work for the shared worker pool.
    target = min(max_workers, sum(map(len, buckets)))
    for _ in range(target-sum(counts)):
        g = max(range(len(buckets)), key=lambda i: len(buckets[i])/counts[i])
        counts[g] += 1
    return tuple(BatchShard(g, tuple(rows[i*len(rows)//parts:(i+1)*len(rows)//parts]))
                 for g, (rows, parts) in enumerate(zip(buckets, counts))
                 for i in range(parts))


def check_cancelled(cancellation):
    if cancellation is not None and cancellation.is_set():
        raise CancelledError('Batch cancelled')


def run_child(command, *, cwd, stream, env, timeout, cancellation=None, record=None):
    """Reap the child on cancellation, timeout or interruption, including during compilation."""
    check_cancelled(cancellation)
    proc = subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True,
                            stdout=stream, stderr=subprocess.STDOUT)
    try:
        if record is not None:
            record['pid'] = proc.pid
        deadline = time.monotonic() + timeout
        while True:
            check_cancelled(cancellation)
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                return proc.wait(timeout=left if cancellation is None else min(left, .1))
            except subprocess.TimeoutExpired:
                if cancellation is None:
                    raise
    except BaseException:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        raise
    finally:
        if record is not None:
            record['returncode'] = proc.returncode


def run_shards(count, max_workers, solve, cancellation):
    """Reserve the whole budget before dispatch. Each worker owns one contiguous slice."""
    validate_workers(max_workers)
    if type(count) is not int or count < 0:
        raise ValueError('Expected a nonnegative row count')
    check_cancelled(cancellation)
    workers = min(count, max_workers)
    if not workers:
        return []
    results = [None] * workers
    with ExitStack() as stack:
        for _ in range(workers):
            slot = ProcessSlot()
            slot.acquire()
            stack.callback(slot.release)
        pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='spice-batch')
        stack.callback(pool.shutdown, wait=True, cancel_futures=True)
        try:
            futures = {
                pool.submit(copy_context().run, solve, i, i*count//workers, (i+1)*count//workers, cancellation): i
                for i in range(workers)
            }
            for future in as_completed(futures):
                results[futures[future]] = future.result()
            check_cancelled(cancellation)
        except BaseException:
            cancellation.set()
            raise
    return results


def run_jobs(jobs, max_workers, solve, cancellation):
    """Dispatch preplanned jobs under one reservation and return results in job order."""
    pending = SimpleQueue()
    results = []
    for ordinal, job in enumerate(jobs):
        pending.put((ordinal, job))
        results.append(None)

    def worker(index, start, stop, token):
        while True:
            check_cancelled(token)
            try:
                ordinal, job = pending.get_nowait()
            except Empty:
                return
            results[ordinal] = solve(job, token)

    run_shards(len(results), max_workers, worker, cancellation)
    return results
