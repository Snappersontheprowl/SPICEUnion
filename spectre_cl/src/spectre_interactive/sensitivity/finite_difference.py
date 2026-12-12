"""Difference quotients; responses alone are never reported as sensitivities."""

from ._numeric import finite_scalar, positive_step


def central_difference(minus, plus, step):
    """Derivative from responses at x-step and x+step, including complex AC data."""
    step = positive_step(step)
    minus = finite_scalar(minus, "minus response")
    plus = finite_scalar(plus, "plus response")
    width = finite_scalar(2*step, "stencil width")
    return finite_scalar((plus-minus)/width, "central derivative")


def forward_difference(center, plus, step):
    """First-order one-sided derivative at x."""
    step = positive_step(step)
    center = finite_scalar(center, "center response")
    plus = finite_scalar(plus, "plus response")
    return finite_scalar((plus-center)/step, "forward derivative")


def forward_difference_second_order(center, plus, plus_twice, step):
    """Second-order one-sided derivative from x, x+step and x+2*step."""
    step = positive_step(step)
    center = finite_scalar(center, "center response")
    plus = finite_scalar(plus, "plus response")
    plus_twice = finite_scalar(plus_twice, "twice-step response")
    # Subtract the center before combining nearly equal large responses.
    width = finite_scalar(2*step, "stencil width")
    return finite_scalar((4*(plus-center)-(plus_twice-center))/width,
                         "second-order forward derivative")
