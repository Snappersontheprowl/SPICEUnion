import cmath
import math
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.spectre_interactive.sensitivity.finite_difference import (
    central_difference, forward_difference, forward_difference_second_order,
)
from src.spectre_interactive.sensitivity.metric_derivatives import (
    db_phase_derivatives, ratio_with_derivative, slope_with_derivative,
)
from src.spectre_interactive.sensitivity.native_chain import combine_partials


class FiniteDifferenceTest(unittest.TestCase):
    def test_result_is_derivative_not_response_or_response_increment(self):
        self.assertAlmostEqual(central_difference(9.98, 10.02, .01), 2.)
        self.assertAlmostEqual(forward_difference(10., 10.02, .01), 2.)
        self.assertEqual(central_difference(3+2j, 7-2j, 2.), 1-1j)

    def test_second_order_forward_stencil_and_large_center(self):
        x, step = 2., .25
        function = lambda v: v*v
        self.assertEqual(forward_difference_second_order(
            function(x), function(x+step), function(x+2*step), step), 4.)
        self.assertEqual(forward_difference_second_order(1e16, 1e16+2, 1e16+8, 1.), 0.)

    def test_invalid_step_and_nonfinite_samples_cannot_produce_labels(self):
        for step in (0., -1., math.nan, math.inf, True, "1", 1j, 1e308):
            with self.subTest(step=step), self.assertRaises(ValueError):
                central_difference(1., 2., step)
        for value in (math.nan, math.inf, complex(0, math.inf), True, "2"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                central_difference(1., value, .1)
            with self.assertRaises(ValueError):
                forward_difference_second_order(value, 2., 3., .1)

    def test_result_overflow_is_not_a_valid_zero(self):
        with self.assertRaises(ValueError):
            central_difference(-1e308, 1e308, 1.)
        with self.assertRaises(ValueError):
            forward_difference(0., 1e308, 1e-308)


class NativeChainTest(unittest.TestCase):
    def test_direct_signed_terms_and_cancellation(self):
        result = combine_partials({"a": 4., "b": 3.}, {"a": 2., "b": -3.}, direct=5.)
        self.assertTrue(result.complete)
        self.assertEqual(result.value, 4.)
        self.assertEqual(result.terms, {"a": 8., "b": -9.})
        result = combine_partials({"a": 1e16, "b": 1., "c": -1e16}, dict.fromkeys("abc", 1.))
        self.assertEqual(result.value, 1.)

    def test_known_unavailable_zero_and_missing_partial_are_incomplete(self):
        coefficients = {"width_offset": 2., "threshold": 3.}
        for partials, unavailable in (({"threshold": 4.}, ()),
                                      ({"width_offset": None, "threshold": 4.}, ()),
                                      ({"width_offset": 0., "threshold": 4.}, ("width_offset",))):
            result = combine_partials(partials, coefficients, unavailable=unavailable)
            self.assertFalse(result.complete)
            self.assertIsNone(result.value)
            self.assertEqual(result.diagnostic_value, 12.)
            self.assertEqual(result.missing_terms, ("width_offset",))

    def test_valid_zero_and_independent_inputs_are_not_missing(self):
        result = combine_partials({"a": 0.}, {"a": 3., "b": 0.}, unavailable=("b",))
        self.assertTrue(result.complete)
        self.assertEqual(result.value, 0.)
        self.assertEqual(combine_partials({}, {}, direct=2.).value, 2.)

    def test_complex_chain_preserves_both_components(self):
        result = combine_partials({"a": 1+2j, "b": 3-4j}, {"a": 2., "b": -1.}, direct=1j)
        self.assertEqual(result.value, -1+9j)

    def test_invalid_chain_does_not_pass_as_a_partial_success(self):
        for partials, coefficients, kwargs in (({"a": math.nan}, {"a": 1.}, {}),
                                               ({"a": 1.}, {"a": math.inf}, {}),
                                               ({"a": 1.}, {"a": 1.}, {"unavailable": ("other",)}),
                                               ({}, {"": 1.}, {})):
            with self.assertRaises(ValueError):
                combine_partials(partials, coefficients, **kwargs)


class MetricDerivativeTest(unittest.TestCase):
    def test_fixed_interval_and_reference_derivative_match_difference(self):
        value, gradient = slope_with_derivative(1.799, 1.8, 3., 4., .1)
        self.assertAlmostEqual(value, .01)
        self.assertEqual(gradient, 10.)
        normalized, dnormalized = ratio_with_derivative(value, 1.81, gradient, 5., scale=100.)
        h = 1e-7
        function = lambda t: 100*((1.8+4*t)-(1.799+3*t))/.1/(1.81+5*t)
        self.assertAlmostEqual(normalized, function(0))
        self.assertTrue(math.isclose(dnormalized, central_difference(function(-h), function(h), h), rel_tol=1e-8))

    def test_complex_metric_rules_match_local_difference(self):
        x, h = 1.4, 1e-5
        response = lambda t: (t+2)*cmath.exp(.2j*t)
        value = response(x)
        derivative = value*(1/(x+2)+.2j)
        db, phase = db_phase_derivatives(value, derivative)
        db_fd = central_difference(20*math.log10(abs(response(x-h))), 20*math.log10(abs(response(x+h))), h)
        phase_fd = central_difference(math.degrees(cmath.phase(response(x-h))), math.degrees(cmath.phase(response(x+h))), h)
        self.assertTrue(math.isclose(db, db_fd, rel_tol=1e-9))
        self.assertTrue(math.isclose(phase, phase_fd, rel_tol=1e-9))

    def test_undefined_metric_derivatives_are_rejected(self):
        with self.assertRaises(ValueError):
            slope_with_derivative(1., 2., 1., 2., 0.)
        with self.assertRaises(ValueError):
            ratio_with_derivative(1., 0., 1., 1.)
        for response, floor in ((0., 0.), (1e-16, 1e-15), (1., -1.), (math.inf, 0.)):
            with self.assertRaises(ValueError):
                db_phase_derivatives(response, 1., magnitude_floor=floor)


if __name__ == "__main__":
    unittest.main()
