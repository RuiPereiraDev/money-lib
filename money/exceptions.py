class MoneyException(Exception):
    """Base exception for all money-lib errors."""


class CurrencyException(MoneyException):
    """Base exception for currency errors."""


class InvalidCurrencyFormat(CurrencyException, ValueError):
    """Raised when a currency code is not a valid 3-letter ISO 4217 string."""

    currency: object

    def __init__(self, currency: object) -> None:
        self.currency = currency
        super().__init__(f"Currency not in ISO 4217 format: {currency!r}.")


class CurrencyMismatch(CurrencyException, TypeError):
    """Raised when an operation requires matching currencies but receives different ones."""

    left: object
    right: object
    operation: str | None

    def __init__(self, left: object, right: object, operation: str | None = None) -> None:
        self.left = left
        self.right = right
        self.operation = operation
        if operation:
            msg = f"Cannot perform {operation} with mismatched currencies: {left!r} and {right!r}."
        else:
            msg = f"Mismatched currencies: {left!r} and {right!r}."
        super().__init__(msg)


class ExchangeError(MoneyException):
    """Base exception for currency exchange errors."""


class InvalidExchangeBackend(ExchangeError, TypeError):
    """Raised when an invalid exchange backend class, path, or instance is provided."""

    def __init__(self, message: str | None = None) -> None:
        default = "Parameter 'backend' isn't a subclass or instance of money.exchange.BaseBackend."
        super().__init__(message or default)


class ExchangeBackendNotSet(ExchangeError):
    """Raised when currency conversion is attempted without an active exchange backend."""

    def __init__(self) -> None:
        msg = (
            "Exchange backend hasn't been set yet. Set it using "
            "money.xrates.backend = 'path.to.backend' or with money.xrates.use(...)."
        )
        super().__init__(msg)


class ExchangeRateNotFound(ExchangeError):
    """Raised when the active exchange backend has no rate for the requested conversion."""

    backend: str
    origin: object
    target: object

    def __init__(self, backend: str, origin: object, target: object) -> None:
        self.backend = backend
        self.origin = origin
        self.target = target
        super().__init__(f"Rate not found in backend '{backend}': {origin}/{target}.")
