"""Design/condition grouping, bounded scheduling and explicit row selection."""
from concurrent.futures import CancelledError
from contextvars import ContextVar
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from spectre_interactive.evaluation.validation import select_samples
from spectre_interactive.resources import ProcessSlot, ResourceLimitError
from spectre_interactive.runtime.batch import check_cancelled, grouped_shards, run_jobs
from spectre_interactive.service import CircuitService


class GroupedBatchTests(unittest.TestCase):
    def test_keep_equal_states_and_separate_conditions(self):
        a, b, c = ('a', 27), ('b', 27), ('a', 125)
        plan = grouped_shards([a, b, a, c, b, a, c], 2, max_rows=2)
        self.assertEqual([(s.group, s.positions) for s in plan],
                         [(0, (0,)), (0, (2, 5)), (1, (1, 4)), (2, (3, 6))])
        self.assertEqual(grouped_shards([], 1), ())
        for limit in (0, False, 1.5):
            with self.assertRaises(ValueError):
                grouped_shards([a], 1, max_rows=limit)

    def test_balance_within_one_budget(self):
        self.assertEqual([s.positions for s in grouped_shards([0]*5, 2)], [(0, 1), (2, 3, 4)])
        for count in range(1, 32):
            keys = [i % 3 for i in range(count)]
            for workers in (1, 3, 5, 8):
                plan = grouped_shards(keys, workers, max_rows=4)
                self.assertEqual(sorted(i for s in plan for i in s.positions), list(range(count)))
                self.assertTrue(all(1 <= len(s.positions) <= 4 for s in plan))
                self.assertTrue(all(keys[i] == s.group for s in plan for i in s.positions))

    def test_dynamic_jobs_keep_order_context_and_limits(self):
        marker = ContextVar('marker', default=False)
        marker.set(True)
        ready = Event()

        def solve(i, cancel):
            self.assertTrue(marker.get())
            if i == 0:
                self.assertTrue(ready.wait(2))
            if i == 3:
                ready.set()
            return 2*i

        with TemporaryDirectory() as tmp, patch('spectre_interactive.resources.tempfile.gettempdir', return_value=tmp), \
                patch('spectre_interactive.resources.MAX_SPECTRE_PROCESSES', 2):
            slot = ProcessSlot()
            slot.acquire()
            try:
                with self.assertRaises(ResourceLimitError):
                    run_jobs(range(5), 2, self.fail, Event())
            finally:
                slot.release()
            self.assertEqual(run_jobs(iter(range(5)), 2, solve, Event()), [0, 2, 4, 6, 8])

    def test_failure_cancels_peers_and_pending_work(self):
        started = Event()
        token = Event()

        def solve(i, cancel):
            if i == 0:
                self.assertTrue(started.wait(2))
                raise ValueError('broken job')
            self.assertEqual(i, 1)
            started.set()
            self.assertTrue(cancel.wait(2))
            check_cancelled(cancel)

        with self.assertRaisesRegex(ValueError, 'broken job'):
            run_jobs(range(5), 2, solve, token)
        self.assertTrue(token.is_set())
        with self.assertRaises(CancelledError):
            run_jobs([0], 1, self.fail, token)

    def test_selection_is_stable_and_validated_before_dispatch(self):
        self.assertEqual(select_samples([1], None, []), ([], ()))
        self.assertEqual(select_samples(range(5), None, [4, 1]), ([1, 4], (1, 4)))
        evaluator = Mock()
        evaluator.definition.parameters = [SimpleNamespace(name='x')]
        evaluator.evaluate_many.side_effect = lambda rows, **kw: (list(rows), kw['sample_ids'])
        owner = CircuitService(evaluator, sensitivity=False, method='native_chain')
        rows = [dict(x=0), dict(x=1), dict(x=2)]
        for ids, keep in [([1, 1, 2], [2]), ([1, 2], [2]), ([1, 2, 3], [False]),
                          ([1, 2, 3], [4]), ([1, 2, 3], [1, 1]), ([1, 2, 3], '1')]:
            with self.assertRaises(ValueError):
                owner.evaluate_many(rows, sensitivity=False, sample_ids=ids, only_ids=keep)
        evaluator.evaluate_many.assert_not_called()
        self.assertEqual(owner.evaluate_many(rows, sensitivity=False, sample_ids=[7, '7', 8],
                                             only_ids=[8, '7']), (rows[1:], ('7', 8)))
