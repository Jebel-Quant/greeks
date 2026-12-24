"""Black-Scholes option pricing and Greeks.

All pricing and Greek functions share the market parameters
``(S, K, T, r, sigma)`` and validate them up front: ``S``, ``K``, ``T`` and
``sigma`` must be finite and strictly positive, and ``r`` must be finite (it may
be negative). Booleans are rejected even though ``bool`` subclasses ``int``.
Any other value raises :class:`ValueError` rather than silently returning a
NaN/inf result, and so does a combination of valid values whose arithmetic
overflows or produces a non-finite result, so a degenerate input always fails
loudly at the call site instead of propagating through downstream calculations.

The same holds for ``option_type``: it is coerced to :class:`OptionType`, so
``"call"`` and ``"put"`` are accepted and anything else raises
:class:`ValueError` rather than being priced as a put.
"""

import math
from enum import StrEnum
from typing import Literal

from scipy.stats import norm

# Theta is reported as decay per calendar day, so the annualised derivative is
# divided by the number of days in a year.
_CALENDAR_DAYS_PER_YEAR = 365


class OptionType(StrEnum):
    """Option type: call or put."""

    CALL = "call"
    PUT = "put"


def _validate(S: float, K: float, T: float, r: float, sigma: float) -> None:
    """Validate Black-Scholes market parameters.

    Raises:
        ValueError: If any parameter is a ``bool`` or non-finite, or if ``S``,
            ``K``, ``T`` or ``sigma`` is not strictly positive.
    """
    for name, value in (("S", S), ("K", K), ("T", T), ("r", r), ("sigma", sigma)):
        if isinstance(value, bool):
            msg = f"{name} must be a number, got {value!r}"
            raise ValueError(msg)  # noqa: TRY004 - the documented contract is ValueError
    for name, value in (("S", S), ("K", K), ("T", T), ("r", r), ("sigma", sigma)):
        if not math.isfinite(value):
            msg = f"{name} must be finite, got {value!r}"
            raise ValueError(msg)
    for name, value in (("S", S), ("K", K), ("T", T), ("sigma", sigma)):
        if value <= 0.0:
            msg = f"{name} must be strictly positive, got {value!r}"
            raise ValueError(msg)


def _range_error(S: float, K: float, T: float, r: float, sigma: float) -> ValueError:
    """Build the ``ValueError`` for a numerically out-of-range calculation."""
    msg = (
        f"market parameters (S={S!r}, K={K!r}, T={T!r}, r={r!r}, sigma={sigma!r}) "
        "do not produce a finite Black-Scholes result"
    )
    return ValueError(msg)


def _checked(result: float, S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Return ``result`` as a float, rejecting NaN and infinity.

    Raises:
        ValueError: If ``result`` is not finite; the message names the inputs.
    """
    if not math.isfinite(result):
        raise _range_error(S, K, T, r, sigma)
    return float(result)


def _d1(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Compute d1 of the Black-Scholes formula.

    The ``0.5 * sigma**2`` term is the variance drift adjustment of the
    log-moneyness numerator.
    """
    vol_sqrt_t = sigma * math.sqrt(T)
    return (math.log(S / K) + (r + 0.5 * sigma**2) * T) / vol_sqrt_t


def _d2(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Compute d2 of the Black-Scholes formula (d1 minus sigma*sqrt(T))."""
    return _d1_d2(S, K, T, r, sigma)[1]


def _d1_d2(S: float, K: float, T: float, r: float, sigma: float) -> tuple[float, float]:
    """Compute d1 and d2 of the Black-Scholes formula.

    ``d2`` is derived from ``d1`` (``d2 = d1 - sigma*sqrt(T)``). This is the one
    place that step is written, so :func:`_d2` delegates here rather than
    repeating it.
    """
    d1 = _d1(S, K, T, r, sigma)
    d2 = d1 - sigma * math.sqrt(T)
    return d1, d2


def price(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: OptionType | Literal["call", "put"] = OptionType.CALL,
) -> float:
    """Black-Scholes option price.

    Args:
        S: Spot price.
        K: Strike price.
        T: Time to expiry in years.
        r: Risk-free rate (continuously compounded).
        sigma: Volatility (annualised).
        option_type: OptionType.CALL or OptionType.PUT, or its string value
            ``"call"`` or ``"put"``.

    Returns:
        Option price.

    Raises:
        ValueError: If any market parameter is invalid or the calculation does
            not produce a finite result (see the module docstring), or if
            ``option_type`` is not a valid :class:`OptionType`.

    Examples:
        >>> float(round(price(100, 100, 1.0, 0.05, 0.20, OptionType.CALL), 2))
        10.45
        >>> float(round(price(100, 100, 1.0, 0.05, 0.20, OptionType.PUT), 2))
        5.57
    """
    _validate(S, K, T, r, sigma)
    option_type = OptionType(option_type)
    try:
        d1, d2 = _d1_d2(S, K, T, r, sigma)
        discount = math.exp(-r * T)
        if option_type == OptionType.CALL:
            result = S * norm.cdf(d1) - K * discount * norm.cdf(d2)
        else:
            result = K * discount * norm.cdf(-d2) - S * norm.cdf(-d1)
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise _range_error(S, K, T, r, sigma) from exc
    return _checked(result, S, K, T, r, sigma)


def delta(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: OptionType | Literal["call", "put"] = OptionType.CALL,
) -> float:
    """First derivative of price with respect to spot.

    Raises:
        ValueError: If any market parameter is invalid or the calculation does
            not produce a finite result (see the module docstring), or if
            ``option_type`` is not a valid :class:`OptionType`.

    Examples:
        >>> float(round(delta(100, 100, 1.0, 0.05, 0.20, OptionType.CALL), 4))
        0.6368
        >>> float(round(delta(100, 100, 1.0, 0.05, 0.20, OptionType.PUT), 4))
        -0.3632
    """
    _validate(S, K, T, r, sigma)
    option_type = OptionType(option_type)
    try:
        d1 = _d1(S, K, T, r, sigma)
        result = norm.cdf(d1) if option_type == OptionType.CALL else norm.cdf(d1) - 1
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise _range_error(S, K, T, r, sigma) from exc
    return _checked(result, S, K, T, r, sigma)


def gamma(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Second derivative of price with respect to spot (same for calls and puts).

    Raises:
        ValueError: If any market parameter is invalid or the calculation does
            not produce a finite result (see the module docstring).

    Examples:
        >>> float(round(gamma(100, 100, 1.0, 0.05, 0.20), 4))
        0.0188
    """
    _validate(S, K, T, r, sigma)
    try:
        d1 = _d1(S, K, T, r, sigma)
        result = norm.pdf(d1) / (S * sigma * math.sqrt(T))
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise _range_error(S, K, T, r, sigma) from exc
    return _checked(result, S, K, T, r, sigma)


def vega(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """First derivative of price with respect to volatility (same for calls and puts).

    Returns vega per 1-point move in volatility (not per percentage point).

    Raises:
        ValueError: If any market parameter is invalid or the calculation does
            not produce a finite result (see the module docstring).

    Examples:
        >>> float(round(vega(100, 100, 1.0, 0.05, 0.20), 3))
        37.524
    """
    _validate(S, K, T, r, sigma)
    try:
        d1 = _d1(S, K, T, r, sigma)
        result = S * norm.pdf(d1) * math.sqrt(T)
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise _range_error(S, K, T, r, sigma) from exc
    return _checked(result, S, K, T, r, sigma)


def theta(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: OptionType | Literal["call", "put"] = OptionType.CALL,
) -> float:
    """First derivative of price with respect to time (per calendar day).

    Theta is usually negative (daily time decay), but it can be positive, e.g.
    for a deep in-the-money put, or for a call when ``r`` is negative.

    Raises:
        ValueError: If any market parameter is invalid or the calculation does
            not produce a finite result (see the module docstring), or if
            ``option_type`` is not a valid :class:`OptionType`.

    Examples:
        >>> float(round(theta(100, 100, 1.0, 0.05, 0.20, OptionType.CALL), 5))
        -0.01757
        >>> float(round(theta(100, 100, 1.0, 0.05, 0.20, OptionType.PUT), 5))
        -0.00454
    """
    _validate(S, K, T, r, sigma)
    option_type = OptionType(option_type)
    try:
        d1, d2 = _d1_d2(S, K, T, r, sigma)
        discount = math.exp(-r * T)
        decay = -(S * norm.pdf(d1) * sigma) / (2 * math.sqrt(T))
        if option_type == OptionType.CALL:
            result = (decay - r * K * discount * norm.cdf(d2)) / _CALENDAR_DAYS_PER_YEAR
        else:
            result = (decay + r * K * discount * norm.cdf(-d2)) / _CALENDAR_DAYS_PER_YEAR
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise _range_error(S, K, T, r, sigma) from exc
    return _checked(result, S, K, T, r, sigma)


def rho(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: OptionType | Literal["call", "put"] = OptionType.CALL,
) -> float:
    """First derivative of price with respect to the risk-free rate.

    Returns rho per 1-point move in rate (not per basis point).

    Raises:
        ValueError: If any market parameter is invalid or the calculation does
            not produce a finite result (see the module docstring), or if
            ``option_type`` is not a valid :class:`OptionType`.

    Examples:
        >>> float(round(rho(100, 100, 1.0, 0.05, 0.20, OptionType.CALL), 2))
        53.23
        >>> float(round(rho(100, 100, 1.0, 0.05, 0.20, OptionType.PUT), 2))
        -41.89
    """
    _validate(S, K, T, r, sigma)
    option_type = OptionType(option_type)
    try:
        d2 = _d2(S, K, T, r, sigma)
        discount = math.exp(-r * T)
        if option_type == OptionType.CALL:
            result = K * T * discount * norm.cdf(d2)
        else:
            result = -K * T * discount * norm.cdf(-d2)
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise _range_error(S, K, T, r, sigma) from exc
    return _checked(result, S, K, T, r, sigma)
