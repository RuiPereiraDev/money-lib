import abc
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from importlib import import_module

from money.currency import Currency
from money.exceptions import ExchangeBackendNotSet, InvalidExchangeBackend

type CurrencyInput = Currency | str
type RateInput = Decimal | int | str
type BackendInput = BaseBackend | type[BaseBackend] | str | None


class _UnsetType:
    pass


_UNSET = _UnsetType()


def _to_positive_decimal(value: object) -> Decimal:
    if isinstance(value, (bool, float)):
        raise TypeError(f"Exchange rate must be Decimal, int, or str, not {type(value).__name__}.")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, (int, str)):
        try:
            dec = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid exchange rate value: {value!r}.") from exc
    else:
        raise TypeError(f"Exchange rate must be Decimal, int, or str, not {type(value).__name__}.")

    if not dec.is_finite():
        raise ValueError(f"Exchange rate must be finite, got {value!r}.")
    if dec <= 0:
        raise ValueError(f"Exchange rate must be positive, got {value!r}.")
    return dec


class BaseBackend(abc.ABC):
    """Abstract base class API for exchange backends."""

    @property
    @abc.abstractmethod
    def base(self) -> Currency | None:
        """Returns the base currency."""

    @abc.abstractmethod
    def rate(self, currency: CurrencyInput) -> Decimal | None:
        """Returns quotation between the base and another currency."""

    def quotation(self, origin: CurrencyInput, target: CurrencyInput) -> Decimal | None:
        """Returns quotation between two currencies (origin, target)."""
        origin_curr = origin if isinstance(origin, Currency) else Currency(origin)
        target_curr = target if isinstance(target, Currency) else Currency(target)
        if origin_curr == target_curr:
            return Decimal(1)

        a = self.rate(origin_curr)
        b = self.rate(target_curr)
        if a is not None and b is not None:
            if a <= 0:
                raise ValueError(f"Exchange rate for {origin_curr} must be positive, got {a!r}.")
            return b / a
        return None


class SimpleBackend(BaseBackend):
    """In-memory exchange backend storing rates relative to a base currency."""

    def __init__(
        self,
        base: CurrencyInput | None = None,
        rates: Mapping[CurrencyInput, RateInput] | None = None,
    ) -> None:
        self._base: Currency | None = None
        self._rates: dict[Currency, Decimal] = {}
        if base is not None:
            self.base = base
        if rates is not None:
            for curr, rate_val in rates.items():
                self.set_rate(curr, rate_val)

    @property
    def base(self) -> Currency | None:
        return self._base

    @base.setter
    def base(self, currency: CurrencyInput | None) -> None:
        if currency is None:
            self._base = None
        else:
            self._base = currency if isinstance(currency, Currency) else Currency(currency)

    def set_rate(self, currency: CurrencyInput, rate: RateInput) -> None:
        """Sets the exchange rate for a currency relative to the base currency."""
        curr = currency if isinstance(currency, Currency) else Currency(currency)
        self._rates[curr] = _to_positive_decimal(rate)

    def rate(self, currency: CurrencyInput) -> Decimal | None:
        curr = currency if isinstance(currency, Currency) else Currency(currency)
        if self._base is not None and curr == self._base:
            return Decimal(1)
        return self._rates.get(curr)


class ExchangeRates:
    """Registry managing the global default and ContextVar-scoped active exchange backend."""

    def __init__(self) -> None:
        self._default_backend: BaseBackend | None = None
        self._context_backend: ContextVar[BaseBackend | _UnsetType | None] = ContextVar(
            "money_exchange_backend",
            default=_UNSET,
        )

    @property
    def backend(self) -> BaseBackend | None:
        """Returns the active backend (ContextVar override if active, otherwise global default)."""
        ctx = self._context_backend.get()
        if isinstance(ctx, _UnsetType):
            return self._default_backend
        return ctx

    @backend.setter
    def backend(self, backend: BackendInput) -> None:
        """Sets the global default exchange backend."""
        self._default_backend = self._resolve_backend(backend)

    @staticmethod
    def _resolve_backend(backend: BackendInput) -> BaseBackend | None:
        if backend is None:
            return None

        if isinstance(backend, str):
            if "." not in backend:
                raise InvalidExchangeBackend(f"Invalid dotted backend path: {backend!r}.")
            path, name = backend.rsplit(".", 1)
            try:
                module = import_module(path)
                attr = getattr(module, name)
            except (ImportError, AttributeError) as exc:
                raise InvalidExchangeBackend(f"Could not import exchange backend {backend!r}: {exc}") from exc
            if not isinstance(attr, type) or not issubclass(attr, BaseBackend):
                raise InvalidExchangeBackend()
            return attr()

        if isinstance(backend, type):
            if not issubclass(backend, BaseBackend):
                raise InvalidExchangeBackend()
            return backend()

        if not isinstance(backend, BaseBackend):
            raise InvalidExchangeBackend()

        return backend

    @contextmanager
    def use(self, backend: BackendInput) -> Iterator[BaseBackend | None]:
        """Temporarily activates an exchange backend for the current thread/async task context."""
        resolved = self._resolve_backend(backend)
        token = self._context_backend.set(resolved)
        try:
            yield resolved
        finally:
            self._context_backend.reset(token)

    def _active_backend(self) -> BaseBackend:
        active = self.backend
        if active is None:
            raise ExchangeBackendNotSet()
        return active

    @property
    def backend_name(self) -> str:
        """Returns the class name of the active backend."""
        return self._active_backend().__class__.__name__

    @property
    def base(self) -> Currency | None:
        """Returns the base currency of the active backend."""
        return self._active_backend().base

    def rate(self, currency: CurrencyInput) -> Decimal | None:
        """Returns the rate for a currency from the active backend."""
        return self._active_backend().rate(currency)

    def quotation(self, origin: CurrencyInput, target: CurrencyInput) -> Decimal | None:
        """Returns the quotation between origin and target currencies from the active backend."""
        return self._active_backend().quotation(origin, target)


xrates = ExchangeRates()
