import re
from decimal import Decimal
from functools import lru_cache
from typing import Self

from babel import Locale, UnknownLocaleError
from babel.numbers import get_currency_name, get_currency_precision, get_currency_symbol

from money.exceptions import InvalidCurrencyFormat

CURRENCY_REGEX = re.compile(r"[A-Z]{3}")


@lru_cache(maxsize=1)
def _known_currency_codes() -> frozenset[str]:
    return frozenset(
        code for code in Locale("en").currencies if isinstance(code, str) and CURRENCY_REGEX.fullmatch(code)
    )


class Currency:
    """
    Represents an immutable, hashable currency identified by its ISO 4217 code.

    Parameters
    ----------
    currency_code: Currency | str
        The ISO 4217 3-letter uppercase code of the currency.

    Raises
    ------
    InvalidCurrencyFormat
        If the given currency_code isn't a valid ISO 4217 format.
    """

    __slots__ = ("_code",)

    _code: str

    def __new__(cls, currency_code: "Currency | str") -> Self:
        if type(currency_code) is cls:
            return currency_code

        code = currency_code.code if isinstance(currency_code, Currency) else currency_code
        if not isinstance(code, str) or not CURRENCY_REGEX.fullmatch(code):
            raise InvalidCurrencyFormat(currency_code)

        instance = super().__new__(cls)
        object.__setattr__(instance, "_code", code)
        return instance

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"'{type(self).__name__}' object is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"'{type(self).__name__}' object is immutable")

    @property
    def code(self) -> str:
        """Returns the ISO 4217 code of this currency."""
        return self._code

    @property
    def precision(self) -> int:
        """Returns the decimal precision of this currency."""
        return get_currency_precision(self._code)

    @property
    def is_known(self) -> bool:
        """Returns whether this code is present in Babel's CLDR currency data."""
        return self._code in _known_currency_codes()

    def display_name(self, locale: Locale | str = "en_US", *, count: float | Decimal | None = None) -> str:
        """Returns the name used by the locale for this currency."""
        return get_currency_name(self._code, count=count, locale=locale)

    def symbol(self, locale: Locale | str = "en_US") -> str:
        """Returns the symbol used by the locale for this currency."""
        return get_currency_symbol(self._code, locale=locale)

    @classmethod
    def all(cls) -> tuple[Self, ...]:
        """Returns a sorted tuple of all known ISO 4217 currencies from Babel."""
        return tuple(cls(code) for code in sorted(_known_currency_codes()))

    @classmethod
    def choices(cls, locale: Locale | str = "en_US") -> list[tuple[str, str]]:
        """Returns sorted (code, label) pairs for all known currencies, suitable for Django choices."""
        try:
            if isinstance(locale, Locale):
                loc = locale
            else:
                sep = "-" if "-" in locale and "_" not in locale else "_"
                loc = Locale.parse(locale, sep=sep)
        except (UnknownLocaleError, ValueError, TypeError):
            loc = Locale.parse("en_US")

        result: list[tuple[str, str]] = []
        for code in sorted(_known_currency_codes()):
            name = loc.currencies.get(code)
            label = f"{code} - {name}" if name and name != code else code
            result.append((code, label))
        return result

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._code!r})"

    def __str__(self) -> str:
        return self._code

    def __reduce__(self) -> tuple[type[Self], tuple[str]]:
        return self.__class__, (self._code,)

    def __hash__(self) -> int:
        return hash(self._code)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Currency):
            return self._code == other._code
        if isinstance(other, str):
            return self._code == other
        return NotImplemented

    def __lt__(self, other: object) -> bool:
        if isinstance(other, Currency):
            return self._code < other._code
        return NotImplemented

    def __le__(self, other: object) -> bool:
        if isinstance(other, Currency):
            return self._code <= other._code
        return NotImplemented

    def __gt__(self, other: object) -> bool:
        if isinstance(other, Currency):
            return self._code > other._code
        return NotImplemented

    def __ge__(self, other: object) -> bool:
        if isinstance(other, Currency):
            return self._code >= other._code
        return NotImplemented
