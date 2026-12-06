import asyncio
from decimal import Decimal

import pytest

from money import Currency, Money, xrates
from money.exceptions import ExchangeBackendNotSet, ExchangeRateNotFound, InvalidExchangeBackend
from money.exchange import BaseBackend, SimpleBackend


class _ZeroRateBackend(BaseBackend):
    @property
    def base(self) -> Currency:
        return Currency("USD")

    def rate(self, currency: Currency | str) -> Decimal | None:
        if Currency(currency) == "BAD":
            return Decimal("0")
        return Decimal("2")


class TestExchange:
    @staticmethod
    def teardown_method() -> None:
        xrates.backend = None

    def test_set_backend_str_class_instance_and_unset(self) -> None:
        xrates.backend = "money.exchange.SimpleBackend"
        assert xrates.backend is not None
        assert xrates.backend_name == "SimpleBackend"

        xrates.backend = SimpleBackend
        assert isinstance(xrates.backend, SimpleBackend)

        instance = SimpleBackend(base="EUR", rates={"USD": Decimal("1.2")})
        xrates.backend = instance
        assert xrates.backend is instance
        assert xrates.base == Currency("EUR")
        assert xrates.rate("USD") == Decimal("1.2")
        assert xrates.quotation("EUR", "USD") == Decimal("1.2")

        xrates.backend = None
        assert xrates.backend is None

    @pytest.mark.parametrize(
        "bad_backend",
        [
            True,
            123,
            "nodot",
            "nonexistent.module.Backend",
            "money.exchange.NotARealBackend",
            "money.exchange.ExchangeRates",
            object,
            object(),
        ],
    )
    def test_set_invalid_backend(self, bad_backend: object) -> None:
        with pytest.raises(InvalidExchangeBackend):
            xrates.backend = bad_backend  # type: ignore[assignment]

    def test_backend_not_set_errors(self) -> None:
        with pytest.raises(ExchangeBackendNotSet):
            _ = xrates.backend_name
        with pytest.raises(ExchangeBackendNotSet):
            _ = xrates.base
        with pytest.raises(ExchangeBackendNotSet):
            xrates.rate("USD")
        with pytest.raises(ExchangeBackendNotSet):
            xrates.quotation("USD", "EUR")
        with pytest.raises(ExchangeBackendNotSet):
            Money("4", "USD").to("JPY")


class TestSimpleBackend:
    def test_base_and_rate_validation(self) -> None:
        backend = SimpleBackend()
        assert backend.base is None
        # Regression: base=None must not make rate('USD') == 1
        assert backend.rate("USD") is None
        assert backend.quotation("GBP", "GBP") == Decimal(1)

        backend.base = "USD"
        assert backend.base == Currency("USD")
        backend.set_rate("EUR", 2)
        backend.set_rate(Currency("JPY"), "8")

        assert backend.rate("USD") == Decimal(1)
        assert backend.rate("EUR") == Decimal(2)
        assert backend.rate("JPY") == Decimal(8)
        assert backend.rate("AUD") is None

        backend.base = None
        assert backend.base is None
        assert backend.rate("USD") is None

    @pytest.mark.parametrize(
        ("bad_rate", "exc_type"),
        [
            (0, ValueError),
            (-1, ValueError),
            (Decimal("NaN"), ValueError),
            (Decimal("Infinity"), ValueError),
            ("invalid", ValueError),
            (1.5, TypeError),
            (True, TypeError),
            (None, TypeError),
        ],
    )
    def test_set_rate_rejects_invalid_values(self, bad_rate: object, exc_type: type[Exception]) -> None:
        backend = SimpleBackend(base="USD")
        with pytest.raises(exc_type):
            backend.set_rate("EUR", bad_rate)  # type: ignore[arg-type]

    def test_quotation_and_conversion(self) -> None:
        backend = SimpleBackend(base="USD", rates={"EUR": Decimal(2), "JPY": Decimal(8)})

        assert backend.quotation("USD", "USD") == Decimal(1)
        assert backend.quotation("USD", "EUR") == Decimal(2)
        assert backend.quotation("USD", "JPY") == Decimal(8)
        assert backend.quotation("EUR", "USD") == Decimal("0.5")
        assert backend.quotation("EUR", "EUR") == Decimal(1)
        assert backend.quotation("EUR", "JPY") == Decimal(4)
        assert backend.quotation("JPY", "USD") == Decimal("0.125")
        assert backend.quotation("JPY", "EUR") == Decimal("0.25")
        assert backend.quotation("JPY", "JPY") == Decimal(1)
        assert backend.quotation("GBP", "GBP") == Decimal(1)
        assert backend.quotation("EUR", "GBP") is None

        with xrates.use(backend):
            eur = Money("4", "USD").to("EUR")
            assert eur == Money("8", "EUR")

            jpy = Money("4", "USD").to("JPY")
            assert jpy == Money("32", "JPY")

            with pytest.raises(ExchangeRateNotFound):
                Money("4", "EUR").to("GBP")

    def test_zero_origin_rate_rejected_in_quotation(self) -> None:
        backend = _ZeroRateBackend()
        with pytest.raises(ValueError):
            backend.quotation("BAD", "EUR")


class TestContextAndExplicitBackend:
    @staticmethod
    def teardown_method() -> None:
        xrates.backend = None

    def test_use_context_manager_nesting_and_exception_safety(self) -> None:
        global_backend = SimpleBackend(base="USD", rates={"EUR": Decimal("2")})
        override_backend = SimpleBackend(base="USD", rates={"EUR": Decimal("3")})
        xrates.backend = global_backend

        assert Money("10", "USD").to("EUR") == Money("20", "EUR")

        with xrates.use(override_backend):
            assert Money("10", "USD").to("EUR") == Money("30", "EUR")
            with xrates.use(None):
                assert xrates.backend is None
                with pytest.raises(ExchangeBackendNotSet):
                    Money("10", "USD").to("EUR")
            assert Money("10", "USD").to("EUR") == Money("30", "EUR")

        assert Money("10", "USD").to("EUR") == Money("20", "EUR")

        with pytest.raises(RuntimeError), xrates.use(override_backend):
            assert Money("10", "USD").to("EUR") == Money("30", "EUR")
            raise RuntimeError("boom")

        assert xrates.backend is global_backend

    def test_explicit_backend_on_to(self) -> None:
        explicit = SimpleBackend(base="USD", rates={"EUR": Decimal("1.5")})
        assert Money("10", "USD").to("EUR", backend=explicit) == Money("15.0", "EUR")
        assert Money("10", "USD").to("USD") == Money("10", "USD")

        with pytest.raises(InvalidExchangeBackend):
            Money("10", "USD").to("EUR", backend="not-a-backend")  # type: ignore[arg-type]

    def test_async_context_isolation(self) -> None:
        async def convert_with_rate(rate: str) -> Money:
            backend = SimpleBackend(base="USD", rates={"EUR": Decimal(rate)})
            with xrates.use(backend):
                await asyncio.sleep(0.01)
                return Money("10", "USD").to("EUR")

        async def main() -> tuple[Money, Money]:
            return await asyncio.gather(convert_with_rate("2"), convert_with_rate("5"))

        res_a, res_b = asyncio.run(main())
        assert res_a == Money("20", "EUR")
        assert res_b == Money("50", "EUR")
        assert xrates.backend is None
