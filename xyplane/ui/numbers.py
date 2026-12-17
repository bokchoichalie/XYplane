"""How numbers read on screen: the Data reader and analysis results. Only the text changes; stored values and
calculations stay as they are. The Settings dialog (Numbers tab) sets the digits and the scientific limit."""

import math

from xyplane import prefs

# Auto reader digits beyond the tick step, so that a value reads finer than the axis labels.
EXTRA_DECIMALS = 1
# Auto digits of a value without a usable tick step (a log axis) and of a point on the curve.
FALLBACK_DIGITS = 4
POINT_DIGITS = 6
SCI_DIGITS = 4
MAX_DECIMALS = 12


def tick_decimals(step):
    """Decimals that write the tick step exactly: 0.5 gives 1, 2 gives 0, 0.025 gives 3."""
    step = abs(float(step))
    for d in range(MAX_DECIMALS + 1):
        if abs(round(step, d) - step) <= 1e-9 * max(step, 1e-300):
            return d
    return MAX_DECIMALS


def _strip(text):
    return text.rstrip("0").rstrip(".") if "." in text else text


def _tidy_zero(text):
    return text[1:] if text.startswith("-") and not any(c in "123456789" for c in text) else text


def is_scientific(value, sci_exp):
    """True when |value| is at or above 10**sci_exp, or below its reciprocal (zero never is)."""
    a = abs(value)
    return a != 0 and (a >= 10.0 ** sci_exp or a < 10.0 ** -sci_exp)


def scientific(value, digits, keep_zeros=False):
    """"1.235e5" for 123456 with 4 digits; the mantissa loses trailing zeros unless `keep_zeros`."""
    mantissa, _, exponent = f"{value:.{digits - 1}e}".partition("e")
    return f"{mantissa if keep_zeros else _strip(mantissa)}e{int(exponent)}"


def format_value(value, digits, sci_exp, keep_zeros=False):
    """`value` with `digits` significant digits. Past the scientific limit it reads as 1.235e5. Trailing zeros
    are kept for a fixed digit count ("2.20") and dropped otherwise ("2.2"). A number that is not finite reads
    as an empty text."""
    value = float(value)
    if not math.isfinite(value):
        return ""
    if is_scientific(value, sci_exp):
        return scientific(value, digits, keep_zeros)
    if value == 0:
        return f"{0:.{digits - 1}f}" if keep_zeros else "0"
    # The exponent after rounding: 9.9996 with 4 digits is 10.00, not 9.9996.
    exponent = int(f"{abs(value):.{digits - 1}e}".partition("e")[2])
    text = f"{value:.{max(0, digits - 1 - exponent)}f}"
    return _tidy_zero(text if keep_zeros else _strip(text))


def format_result(value):
    """A value of an analysis result, with the result digits of Settings."""
    return format_value(value, prefs.result_digits(), prefs.sci_exponent())


def format_reader(value, step=None, on_point=False):
    """A value of the Data reader. With Settings on Auto the decimals follow the tick step of the axis
    (step 0.5 reads 2.20). A point on a curve shows its own value, up to 6 digits. A fixed digit count applies
    to both."""
    digits, sci_exp = prefs.reader_digits(), prefs.sci_exponent()
    if digits is not None:
        return format_value(value, digits, sci_exp, keep_zeros=True)
    if on_point:
        return format_value(value, POINT_DIGITS, sci_exp)
    value = float(value)
    if step is None or not (step > 0) or not math.isfinite(step):
        return format_value(value, FALLBACK_DIGITS, sci_exp)
    if not math.isfinite(value):
        return ""
    if is_scientific(value, sci_exp):
        return scientific(value, SCI_DIGITS)
    return _tidy_zero(f"{value:.{min(tick_decimals(step) + EXTRA_DECIMALS, MAX_DECIMALS)}f}")
