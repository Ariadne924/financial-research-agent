"""Precision-aware matching for financial numbers written as strings."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
import re


class NumericMatchStatus(str, Enum):
    """Machine-readable outcome for validator-agent routing."""

    MATCH = "match"
    VALUE_MISMATCH = "value_mismatch"
    UNIT_MISMATCH = "unit_mismatch"


@dataclass(frozen=True)
class NormalizedNumeric:
    """A parsed numeric expression converted to its base magnitude."""

    raw: str
    value: Decimal
    precision: Decimal
    currency: str | None
    magnitude: str | None


@dataclass(frozen=True)
class NumericMatchResult:
    """Structured numeric comparison result consumed by a validator."""

    matched: bool
    status: NumericMatchStatus
    actual: NormalizedNumeric
    reference: NormalizedNumeric
    comparison_precision: Decimal | None
    message: str


_NUMBER_PATTERN = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")
_MAGNITUDES = {
    "千万": Decimal("1e7"),
    "百万": Decimal("1e6"),
    "亿": Decimal("1e8"),
    "万": Decimal("1e4"),
}
_CURRENCY_TOKENS = {
    "USD": ("美元", "US$", "USD", "$"),
    "CNY": ("人民币", "CNY", "RMB", "￥", "¥", "元"),
}


def normalize_numeric(text: str) -> NormalizedNumeric:
    """Normalize a financial number to its base value and reported precision.

    >>> normalize_numeric("12.3亿元").value
    Decimal('1.23E+9')
    >>> normalize_numeric("12.3亿元").precision
    Decimal('1E+7')
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("numeric text must be a non-empty string")
    compact = re.sub(r"[\s,，]", "", text).upper()
    matches = list(_NUMBER_PATTERN.finditer(compact))
    if len(matches) != 1:
        raise ValueError(f"expected exactly one number: {text!r}")
    match = matches[0]
    number_text = match.group(0)
    unit_text = compact[: match.start()] + compact[match.end() :]
    try:
        coefficient = Decimal(number_text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid number: {text!r}") from exc

    currency = None
    for canonical, tokens in _CURRENCY_TOKENS.items():
        for token in tokens:
            normalized_token = token.upper()
            if normalized_token in unit_text:
                if currency is not None and currency != canonical:
                    raise ValueError(f"multiple currencies: {text!r}")
                currency = canonical
                unit_text = unit_text.replace(normalized_token, "")

    magnitude = None
    multiplier = Decimal(1)
    for marker, candidate in _MAGNITUDES.items():
        if marker in unit_text:
            if magnitude is not None:
                raise ValueError(f"multiple magnitude units: {text!r}")
            magnitude = marker
            multiplier = candidate
            unit_text = unit_text.replace(marker, "")
    if unit_text:
        raise ValueError(f"unsupported unit {unit_text!r} in {text!r}")

    last_nonzero_place = Decimal(1).scaleb(
        coefficient.normalize().as_tuple().exponent
    )
    return NormalizedNumeric(
        raw=text,
        value=coefficient * multiplier,
        precision=last_nonzero_place * multiplier,
        currency=currency,
        magnitude=magnitude,
    )


def match_numeric(actual: str, reference: str) -> NumericMatchResult:
    """Compare numeric strings at their coarser reported precision.

    >>> match_numeric("12300万", "1.23亿").matched
    True
    """
    normalized_actual = normalize_numeric(actual)
    normalized_reference = normalize_numeric(reference)
    if (
        normalized_actual.currency is not None
        and normalized_reference.currency is not None
        and normalized_actual.currency != normalized_reference.currency
    ):
        return NumericMatchResult(
            matched=False,
            status=NumericMatchStatus.UNIT_MISMATCH,
            actual=normalized_actual,
            reference=normalized_reference,
            comparison_precision=None,
            message=(
                "currency mismatch: "
                f"{normalized_actual.currency} != {normalized_reference.currency}"
            ),
        )
    comparison_precision = max(
        normalized_actual.precision, normalized_reference.precision
    )
    rounded_actual = normalized_actual.value.quantize(
        comparison_precision, rounding=ROUND_HALF_UP
    )
    rounded_reference = normalized_reference.value.quantize(
        comparison_precision, rounding=ROUND_HALF_UP
    )
    matched = rounded_actual == rounded_reference
    magnitude_mismatch = (
        not matched and normalized_actual.magnitude != normalized_reference.magnitude
    )
    if matched:
        status = NumericMatchStatus.MATCH
        message = "values match at the coarser reported precision"
    elif magnitude_mismatch:
        status = NumericMatchStatus.UNIT_MISMATCH
        message = "magnitude units differ and normalized values do not match"
    else:
        status = NumericMatchStatus.VALUE_MISMATCH
        message = "values differ at the coarser reported precision"
    return NumericMatchResult(
        matched=matched,
        status=status,
        actual=normalized_actual,
        reference=normalized_reference,
        comparison_precision=comparison_precision,
        message=message,
    )
