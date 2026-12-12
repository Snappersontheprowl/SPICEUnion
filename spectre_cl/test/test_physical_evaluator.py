import sys
from pathlib import Path
import tempfile
import unittest
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.spectre_interactive import generic_evaluator
from src.spectre_interactive.physical_evaluator import PhysicalEvaluator, collect_physical_result
from src.spectre_interactive.operating_point import read_operating_points


OP = '''HEADER
TYPE
"bsim4" STRUCT(
"region" INT
"vds" FLOAT
"vdsat" FLOAT
"gm" FLOAT
)
VALUE
"M0" "bsim4" (
2
-0.8
-0.2
nan
) PROP(
)
END
'''


class FakePool:
    paths = []
    def __init__(self, **kwargs):
        self.workspace_root = "fake_workspace"
        self.states = []
        self.stopped = False

    def start_all(self):
        pass

    def shutdown_all(self):
        self.stopped = True

    def evaluate_batch(self, states, parse):
        self.states.extend(states)
        return [parse(path) if path is not None else None for path in self.paths]


class PhysicalEvaluatorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.patch = mock.patch.object(generic_evaluator, "DaemonPool", FakePool)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.evaluator = PhysicalEvaluator("unused.scs", num_workers=1)
        self.addCleanup(self.evaluator.cleanup)
        FakePool.paths = []

    def test_success_keeps_payload_and_optional_nulls_without_spec_rules(self):
        FakePool.paths = [str(self.root)]
        result, = self.evaluator.run([{"w": 1e-6}], lambda _: {"vout": -2., "optional": None})
        self.assertEqual(result.execution_status, "success")
        self.assertEqual(result.parse_status, "success")
        self.assertEqual(result.payload, {"vout": -2., "optional": None})
        self.assertEqual(result.operating_point_status, "not_requested")

    def test_parse_failure_does_not_hide_available_operating_point(self):
        (self.root/"dcOpInfo.info").write_text(OP)
        FakePool.paths = [str(self.root)]
        def broken(_):
            raise ValueError("missing response")
        result, = self.evaluator.run([{}], broken, operating_point_devices=["M0"])
        self.assertEqual(result.parse_status, "failed")
        self.assertIn("missing response", result.parse_error)
        self.assertEqual(result.operating_point_status, "success")
        self.assertEqual(result.operating_points["M0"], {"region": 2., "vds": -.8, "vdsat": -.2})

    def test_operating_point_failure_does_not_invalidate_performance(self):
        FakePool.paths = [str(self.root)]
        result, = self.evaluator.run([{}], lambda _: {"value": 1.}, operating_point_devices=["M0"])
        self.assertEqual(result.parse_status, "success")
        self.assertEqual(result.operating_point_status, "missing")
        self.assertTrue(result.operating_point_error)

    def test_unavailable_runtime_result_has_no_fabricated_solver_diagnostic(self):
        FakePool.paths = [None]
        result, = self.evaluator.run([{}], lambda _: self.fail("no parser call"), operating_point_devices=["M0"])
        self.assertEqual(result.execution_status, "result_unavailable")
        self.assertEqual(result.parse_status, "not_run")
        self.assertIsNone(result.payload)
        self.assertIn("cause unavailable", result.execution_error)
        self.assertEqual(result.operating_point_status, "missing")

    def test_order_duplicates_and_counters_count_real_dispatches(self):
        FakePool.paths = ["a", "b", None]
        results = self.evaluator.run([{"w": 1.}, {"w": 1.}, {"w": 2.}], lambda p: {"directory": p})
        self.assertEqual([r.payload for r in results], [{"directory": "a"}, {"directory": "b"}, None])
        self.assertEqual(self.evaluator.get_stats_snapshot(), {"batch_calls": 1, "state_attempts": 3})
        FakePool.paths = ["a"]
        self.evaluator.run([{"w": 1.}], lambda _: {})
        self.assertEqual(self.evaluator.get_stats_snapshot()["state_attempts"], 4)
        self.assertEqual(len(self.evaluator.pool.states), 4)

    def test_empty_and_invalid_requests_do_not_dispatch(self):
        self.assertEqual(self.evaluator.run([], lambda _: {}), [])
        for state in ({"w": float("nan")}, {"w": True}, {"w": "1"}, {"": 1.}, []):
            with self.assertRaises((ValueError, TypeError)):
                self.evaluator.run([state], lambda _: {})
        for devices in (["M", "M"], [""], [None], "M0"):
            with self.assertRaises((ValueError, TypeError)):
                self.evaluator.run([{}], lambda _: {}, operating_point_devices=devices)
        self.assertEqual(self.evaluator.get_stats_snapshot(), {"batch_calls": 0, "state_attempts": 0})

    def test_malformed_parser_payloads_are_explicit_and_failed_payload_survives(self):
        a = collect_physical_result(str(self.root), lambda _: [], ())
        self.assertEqual(a.parse_status, "failed")
        payload = {"status": "partial", "valid_metric": 1.}
        b = collect_physical_result(str(self.root), lambda _: payload, ())
        self.assertEqual(b.parse_status, "failed")
        self.assertEqual(b.payload, payload)

    def test_batch_contract_errors_are_not_per_item_failures(self):
        FakePool.paths = []
        with self.assertRaisesRegex(RuntimeError, "batch length"):
            self.evaluator.run([{}], lambda _: {})
        with mock.patch.object(self.evaluator.pool, "evaluate_batch", return_value=[{}]):
            with self.assertRaisesRegex(RuntimeError, "result contract"):
                self.evaluator.run([{}], lambda _: {})

    def test_operating_point_reader_is_strict_about_schema_and_required_fields(self):
        path = self.root/"dcOpInfo.info"
        path.write_text(OP)
        self.assertEqual(read_operating_points(path, ["M0"])["M0"]["region"], 2.)
        with self.assertRaises(TypeError):
            read_operating_points(path, "M0")
        for text in (OP.replace("END", ""), OP.replace('"gm" FLOAT\n', ''),
                     OP.replace("2\n-0.8", "1.5\n-0.8"), OP.replace("-0.8", "nan"),
                     OP.replace('"gm" FLOAT', '"vds" FLOAT')):
            path.write_text(text)
            with self.assertRaises(ValueError):
                read_operating_points(path, ["M0"])
        path.write_text(OP)
        with self.assertRaisesRegex(ValueError, "Missing operating-point devices"):
            read_operating_points(path, ["other"])


if __name__ == "__main__":
    unittest.main()
