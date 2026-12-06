import math
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from fractions import Fraction
from typing import Literal, Self, overload

from babel import Locale
from babel.numbers import format_currency

from money.currency import Currency
from money.exceptions import (
    CurrencyMismatch,
    ExchangeBackendNotSet,
    ExchangeRateNotFound,
    InvalidExchangeBackend,
)
from money.exchange import BaseBackend, xrates

type AmountInput = Decimal | int | str
type Scalar = Decimal | int
type CurrencyInput = Currency | str


def _to_decimal(value: object) -> Decimal:
    if isinstance(value, (bool, float)):
        raise TypeError(f"Money amount must be Decimal, int, or str, not {type(value).__name__}.")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, (int, str)):
        try:
            dec = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid Money amount: {value!r}.") from exc
    else:
        raise TypeError(f"Money amount must be Decimal, int, or str, not {type(value).__name__}.")

    if not dec.is_finite():
        raise ValueError(f"Money amount must be finite, got {value!r}.")
    return dec


def _to_scalar(value: object) -> Decimal | None:
    if isinstance(value, (bool, float)):
        return None
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Scalar operand must be finite, got {value!r}.")
        return value
    if isinstance(value, int):
        return Decimal(value)
    return None


class Money:
    """Immutable monetary value pairing an exact Decimal amount with a Currency."""

    __slots__ = ("_amount", "_currency")

    _amount: Decimal
    _currency: Currency

    def __init__(self, amount: AmountInput, currency: CurrencyInput) -> None:
        dec_amount = _to_decimal(amount)
        curr = currency if isinstance(currency, Currency) else Currency(currency)
        object.__setattr__(self, "_amount", dec_amount)
        object.__setattr__(self, "_currency", curr)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"'{type(self).__name__}' object is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"'{type(self).__name__}' object is immutable")

    @property
    def amount(self) -> Decimal:
        """Returns the exact stored decimal amount."""
        return self._amount

    @property
    def currency(self) -> Currency:
        """Returns the currency."""
        return self._currency

    def round(self, ndigits: int | None = None, rounding: str = ROUND_HALF_UP) -> Self:
        """Returns a new Money rounded to currency precision or the given decimal places."""
        places = self._currency.precision if ndigits is None else ndigits
        quantum = Decimal(1).scaleb(-places)
        return self.__class__(self._amount.quantize(quantum, rounding=rounding), self._currency)

    def allocate(self, ratios: Sequence[int | Decimal]) -> list[Self]:
        """Losslessly allocates this monetary amount across proportions using largest-remainder."""
        if not isinstance(ratios, Sequence) or isinstance(ratios, (str, bytes)):
            raise TypeError("ratios must be a sequence of non-negative int or Decimal values.")
        if not ratios:
            raise ValueError("ratios must not be empty.")

        parsed_ratios: list[Fraction] = []
        for ratio in ratios:
            if isinstance(ratio, (bool, float)) or not isinstance(ratio, (int, Decimal)):
                raise TypeError(f"Allocation ratio must be int or Decimal, not {type(ratio).__name__}.")
            if isinstance(ratio, Decimal) and not ratio.is_finite():
                raise ValueError(f"Allocation ratio must be finite, got {ratio!r}.")
            if ratio < 0:
                raise ValueError(f"Allocation ratios must be non-negative, got {ratio!r}.")
            parsed_ratios.append(Fraction(ratio))

        total_ratio = sum(parsed_ratios)
        if total_ratio <= 0:
            raise ValueError("Sum of allocation ratios must be positive.")

        exp = self._amount.as_tuple().exponent
        if not isinstance(exp, int):  # pragma: no cover - finite Decimal guarantees int exponent
            raise ValueError("Cannot allocate non-finite Money amount.")

        scale = max(self._currency.precision, max(0, -exp))
        unit = Decimal(1).scaleb(-scale)
        sign = -1 if self._amount < 0 else 1
        abs_units = int(abs(self._amount).scaleb(scale))

        floors: list[int] = []
        remainders: list[tuple[Fraction, int]] = []
        for index, ratio_frac in enumerate(parsed_ratios):
            exact = abs_units * (ratio_frac / total_ratio)
            floored = exact.numerator // exact.denominator
            floors.append(floored)
            remainders.append((exact - floored, index))

        leftover = abs_units - sum(floors)
        if leftover > 0:
            remainders.sort(key=lambda item: (-item[0], item[1]))
            for _, index in remainders[:leftover]:
                floors[index] += 1

        return [self.__class__(Decimal(sign * units) * unit, self._currency) for units in floors]

    def split(self, parts: int) -> list[Self]:
        """Losslessly splits this monetary amount into `parts` equal portions."""
        if isinstance(parts, bool) or not isinstance(parts, int):
            raise TypeError(f"parts must be a positive int, not {type(parts).__name__}.")
        if parts <= 0:
            raise ValueError(f"parts must be positive, got {parts}.")
        return self.allocate([1] * parts)

    def __composite_values__(self) -> tuple[Decimal, str]:
        # https://docs.sqlalchemy.org/en/20/orm/composites.html
        return self._amount, self._currency.code

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._amount!r}, {self._currency!r})"

    def __str__(self) -> str:
        return self.format()

    def __format__(self, format_spec: str) -> str:
        return format(str(self), format_spec)

    def __reduce__(self) -> tuple[type[Self], tuple[str, Currency]]:
        return self.__class__, (str(self._amount), self._currency)

    def __bool__(self) -> bool:
        return bool(self._amount)

    def __int__(self) -> int:
        return int(self._amount)

    def __float__(self) -> float:
        return float(self._amount)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Money):
            return self._amount == other._amount and self._currency == other._currency
        return NotImplemented

    def __hash__(self) -> int:
        return hash((self._amount, self._currency))

    def _require_same_currency(self, other: "Money", operation: str) -> None:
        if self._currency != other._currency:
            raise CurrencyMismatch(self._currency, other._currency, operation)

    def __lt__(self, other: object) -> bool:
        if isinstance(other, Money):
            self._require_same_currency(other, "<")
            return self._amount < other._amount
        return NotImplemented

    def __le__(self, other: object) -> bool:
        if isinstance(other, Money):
            self._require_same_currency(other, "<=")
            return self._amount <= other._amount
        return NotImplemented

    def __gt__(self, other: object) -> bool:
        if isinstance(other, Money):
            self._require_same_currency(other, ">")
            return self._amount > other._amount
        return NotImplemented

    def __ge__(self, other: object) -> bool:
        if isinstance(other, Money):
            self._require_same_currency(other, ">=")
            return self._amount >= other._amount
        return NotImplemented

    def __add__(self, other: object) -> Self:
        if isinstance(other, Money):
            self._require_same_currency(other, "+")
            return self.__class__(self._amount + other._amount, self._currency)
        return NotImplemented

    def __radd__(self, other: object) -> Self:
        # Support Python's built-in sum(iterable) which starts from literal int 0.
        if type(other) is int and other == 0:
            return self
        return NotImplemented

    def __sub__(self, other: object) -> Self:
        if isinstance(other, Money):
            self._require_same_currency(other, "-")
            return self.__class__(self._amount - other._amount, self._currency)
        return NotImplemented

    def __mul__(self, other: object) -> Self:
        scalar = _to_scalar(other)
        if scalar is not None:
            return self.__class__(self._amount * scalar, self._currency)
        return NotImplemented

    def __rmul__(self, other: object) -> Self:
        scalar = _to_scalar(other)
        if scalar is not None:
            return self.__class__(scalar * self._amount, self._currency)
        return NotImplemented

    @overload
    def __truediv__(self, other: "Money") -> Decimal: ...

    @overload
    def __truediv__(self, other: Scalar) -> Self: ...

    def __truediv__(self, other: object) -> Self | Decimal:
        if isinstance(other, Money):
            self._require_same_currency(other, "/")
            return self._amount / other._amount
        scalar = _to_scalar(other)
        if scalar is not None:
            return self.__class__(self._amount / scalar, self._currency)
        return NotImplemented

    @overload
    def __floordiv__(self, other: "Money") -> Decimal: ...

    @overload
    def __floordiv__(self, other: Scalar) -> Self: ...

    def __floordiv__(self, other: object) -> Self | Decimal:
        if isinstance(other, Money):
            self._require_same_currency(other, "//")
            return self._amount // other._amount
        scalar = _to_scalar(other)
        if scalar is not None:
            return self.__class__(self._amount // scalar, self._currency)
        return NotImplemented

    def __mod__(self, other: object) -> Self:
        if isinstance(other, Money):
            self._require_same_currency(other, "%")
            return self.__class__(self._amount % other._amount, self._currency)
        scalar = _to_scalar(other)
        if scalar is not None:
            return self.__class__(self._amount % scalar, self._currency)
        return NotImplemented

    @overload
    def __divmod__(self, other: "Money") -> tuple[Decimal, Self]: ...

    @overload
    def __divmod__(self, other: Scalar) -> tuple[Self, Self]: ...

    def __divmod__(self, other: object) -> tuple[Decimal, Self] | tuple[Self, Self]:
        if isinstance(other, Money):
            self._require_same_currency(other, "divmod")
            quotient, remainder = divmod(self._amount, other._amount)
            return quotient, self.__class__(remainder, self._currency)
        scalar = _to_scalar(other)
        if scalar is not None:
            quotient, remainder = divmod(self._amount, scalar)
            return self.__class__(quotient, self._currency), self.__class__(remainder, self._currency)
        return NotImplemented

    def __neg__(self) -> Self:
        return self.__class__(-self._amount, self._currency)

    def __pos__(self) -> Self:
        return self.__class__(+self._amount, self._currency)

    def __abs__(self) -> Self:
        return self.__class__(abs(self._amount), self._currency)

    def __round__(self, ndigits: int | None = None) -> Self:
        return self.round(ndigits=ndigits)

    def __floor__(self) -> Self:
        return self.__class__(math.floor(self._amount), self._currency)

    def __ceil__(self) -> Self:
        return self.__class__(math.ceil(self._amount), self._currency)

    def __trunc__(self) -> Self:
        return self.__class__(math.trunc(self._amount), self._currency)

    def to(self, currency: CurrencyInput, *, backend: BaseBackend | None = None) -> Self:
        """Returns the equivalent money object in another currency."""
        target = currency if isinstance(currency, Currency) else Currency(currency)
        if target == self._currency:
            return self

        active_backend: BaseBackend | None
        if backend is not None:
            if not isinstance(backend, BaseBackend):
                raise InvalidExchangeBackend()
            active_backend = backend
        else:
            active_backend = xrates.backend
            if active_backend is None:
                raise ExchangeBackendNotSet()

        rate = active_backend.quotation(self._currency, target)
        if rate is None:
            raise ExchangeRateNotFound(active_backend.__class__.__name__, self._currency, target)

        return self.__class__(self._amount * rate, target)

    def format(
        self,
        locale: Locale | str = "en_US",
        *,
        format: str | None = None,
        currency_digits: bool = True,
        format_type: Literal["name", "standard", "accounting"] = "standard",
        decimal_quantization: bool = True,
        group_separator: bool = True,
    ) -> str:
        """Returns a string of the money formatted for the specified locale."""
        formatted = format_currency(
            self._amount,
            self._currency.code,
            format=format,
            locale=locale,
            currency_digits=currency_digits,
            format_type=format_type,
            decimal_quantization=decimal_quantization,
            group_separator=group_separator,
        )
        return formatted.replace("\xa0", " ").replace("\u202f", " ")
