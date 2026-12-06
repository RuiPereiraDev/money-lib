import pickle
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal
from math import ceil, floor, trunc

import pytest

from money import Currency, Money
from money.exceptions import CurrencyMismatch, InvalidCurrencyFormat


def test_construction_and_immutability() -> None:
    m1 = Money("3.95", "USD")
    assert not isinstance(m1, Decimal)
    assert m1.amount == Decimal("3.95")
    assert m1.currency == Currency("USD")

    m2 = Money(4, Currency("AUD"))
    assert m2.amount == Decimal("4")
    assert m2.currency == "AUD"

    m3 = Money(Decimal("6.831"), "USD")
    assert m3.amount == Decimal("6.831")

    with pytest.raises(InvalidCurrencyFormat):
        Money(1, "dummy value")

    with pytest.raises(ValueError):
        Money("dummy value", "USD")

    with pytest.raises(AttributeError):
        m1.amount = Decimal("1")  # type: ignore[misc]

    with pytest.raises(AttributeError):
        del m1._amount


@pytest.mark.parametrize(
    ("bad_amount", "exc_type"),
    [
        (4.56, TypeError),
        (True, TypeError),
        (False, TypeError),
        (None, TypeError),
        (Decimal("NaN"), ValueError),
        (Decimal("sNaN"), ValueError),
        (Decimal("Infinity"), ValueError),
        (Decimal("-Infinity"), ValueError),
        ("NaN", ValueError),
        ("Infinity", ValueError),
    ],
)
def test_construction_rejects_unsafe_inputs(bad_amount: object, exc_type: type[Exception]) -> None:
    with pytest.raises(exc_type):
        Money(bad_amount, "USD")  # type: ignore[arg-type]


def test_rounding() -> None:
    m = Money("5.345", "USD")
    assert m.round() == Money("5.35", "USD")
    assert m.round(rounding=ROUND_DOWN) == Money("5.34", "USD")
    assert m.round(rounding=ROUND_HALF_EVEN) == Money("5.34", "USD")
    assert m.round(1) == Money("5.3", "USD")
    assert m.round(0) == Money("5", "USD")
    assert round(Money("4.435", "USD"), 2) == Money("4.44", "USD")
    assert round(Money("4.435", "USD")) == Money("4.44", "USD")

    # Verify high precision (regression where 1 / 10**p used binary float)
    precise = Money("1." + "1" * 24 + "6", "USD")
    assert precise.round(25) == Money("1." + "1" * 24 + "6", "USD")
    assert precise.round(24) == Money("1." + "1" * 23 + "2", "USD")


def test_allocate_and_split() -> None:
    parts = Money("10.00", "USD").split(3)
    assert parts == [Money("3.34", "USD"), Money("3.33", "USD"), Money("3.33", "USD")]
    assert sum(parts) == Money("10.00", "USD")

    weighted = Money("10.00", "USD").allocate([1, 2, 1])
    assert weighted == [Money("2.50", "USD"), Money("5.00", "USD"), Money("2.50", "USD")]
    assert sum(weighted) == Money("10.00", "USD")

    dec_weighted = Money("100.00", "USD").allocate([Decimal("0.3"), Decimal("0.7")])
    assert dec_weighted == [Money("30.00", "USD"), Money("70.00", "USD")]

    with_zero = Money("10", "JPY").allocate([0, 1, 2])
    assert with_zero == [Money("0", "JPY"), Money("3", "JPY"), Money("7", "JPY")]
    assert sum(with_zero) == Money("10", "JPY")

    negative = Money("-10.00", "USD").split(3)
    assert negative == [Money("-3.34", "USD"), Money("-3.33", "USD"), Money("-3.33", "USD")]
    assert sum(negative) == Money("-10.00", "USD")

    sub_cent = Money("0.005", "USD").split(2)
    assert sub_cent == [Money("0.003", "USD"), Money("0.002", "USD")]
    assert sum(sub_cent) == Money("0.005", "USD")

    zero_money = Money("0.00", "USD").split(3)
    assert zero_money == [Money("0.00", "USD")] * 3

    with pytest.raises(ValueError):
        Money("10", "USD").allocate([])
    with pytest.raises(ValueError):
        Money("10", "USD").allocate([0, 0])
    with pytest.raises(ValueError):
        Money("10", "USD").allocate([-1, 2])
    with pytest.raises(TypeError):
        Money("10", "USD").allocate([True, 1])
    with pytest.raises(TypeError):
        Money("10", "USD").allocate([0.5, 0.5])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        Money("10", "USD").allocate("123")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Money("10", "USD").allocate([Decimal("NaN"), 1])
    with pytest.raises(ValueError):
        Money("10", "USD").split(0)
    with pytest.raises(TypeError):
        Money("10", "USD").split(True)


def test_format_repr_str_pickle_and_composites() -> None:
    assert Money("5.364", "USD").format() == "$5.36"
    assert Money("7.452", "JPY").format() == "¥7"
    assert Money("9.345", "JPY").format("ja_JP") == "￥9"
    assert Money("7.814", "JPY").format("pt_PT") == "8 JP¥"
    assert Money("4.968", "EUR").format("de_DE") == "4,97 €"
    assert Money("1000", "USD").format(format_type="accounting") == "$1,000.00"
    assert Money("-10", "USD").format(format_type="accounting") == "($10.00)"
    assert Money("10.123", "USD").format(currency_digits=False) == "$10.12"
    assert Money("10.123", "USD").format(currency_digits=False, decimal_quantization=False) == "$10.123"

    m = Money("8.134", "JPY")
    assert repr(m) == "Money(Decimal('8.134'), Currency('JPY'))"
    assert str(Money("8", "USD")) == "$8.00"
    assert f"{Money('8', 'USD'):>8}" == "   $8.00"
    assert m.__composite_values__() == (Decimal("8.134"), "JPY")
    assert m.__reduce__() == (Money, ("8.134", Currency("JPY")))
    assert pickle.loads(pickle.dumps(m)) == m


def test_equality_and_hashing() -> None:
    assert Money("8", "USD") == Money("8.00", "USD")
    assert hash(Money("8", "USD")) == hash(Money("8.00", "USD"))
    assert Money("8", "USD") != Money("8", "EUR")
    assert Money("8", "USD") != 8
    assert Money("8", "USD") != Decimal("8")
    assert Money("8", "USD") != "USD"
    assert len({Money("8", "USD"), Money("8.00", "USD"), Money("8", "EUR")}) == 2


def test_comparisons() -> None:
    assert Money("8", "USD") < Money("10", "USD")
    assert Money("8", "USD") <= Money("8.00", "USD")
    assert Money("10", "USD") > Money("8", "USD")
    assert Money("8", "USD") >= Money("8", "USD")

    with pytest.raises(CurrencyMismatch):
        _ = Money("8", "USD") < Money("10", "EUR")
    with pytest.raises(CurrencyMismatch):
        _ = Money("8", "USD") <= Money("10", "EUR")
    with pytest.raises(CurrencyMismatch):
        _ = Money("8", "USD") > Money("10", "EUR")
    with pytest.raises(CurrencyMismatch):
        _ = Money("8", "USD") >= Money("10", "EUR")
    with pytest.raises(TypeError):
        _ = Money("8", "USD") < 10
    with pytest.raises(TypeError):
        _ = Money("8", "USD") <= 10
    with pytest.raises(TypeError):
        _ = Money("8", "USD") > 10
    with pytest.raises(TypeError):
        _ = Money("8", "USD") >= 10

    bare_mismatch = CurrencyMismatch(Currency("USD"), Currency("EUR"))
    assert "USD" in str(bare_mismatch) and "EUR" in str(bare_mismatch)


def test_strict_arithmetic() -> None:
    usd4 = Money("4", "USD")
    usd2 = Money("2", "USD")
    eur2 = Money("2", "EUR")

    assert usd4 + usd2 == Money("6", "USD")
    assert usd4 - usd2 == Money("2", "USD")
    assert sum([usd4, usd2]) == Money("6", "USD")

    assert usd4 * 3 == Money("12", "USD")
    assert 3 * usd4 == Money("12", "USD")
    assert usd4 * Decimal("1.5") == Money("6.0", "USD")

    assert usd4 / 2 == Money("2", "USD")
    assert usd4 / Decimal("0.5") == Money("8", "USD")
    assert usd4 / usd2 == Decimal("2")
    assert usd4 // 3 == Money("1", "USD")
    assert usd4 // usd2 == Decimal("2")
    assert Money("5", "USD") % usd2 == Money("1", "USD")
    assert Money("5", "USD") % 2 == Money("1", "USD")
    assert divmod(Money("5", "USD"), usd2) == (Decimal("2"), Money("1", "USD"))
    assert divmod(Money("5", "USD"), 2) == (Money("2", "USD"), Money("1", "USD"))

    with pytest.raises(CurrencyMismatch):
        _ = usd4 + eur2
    with pytest.raises(CurrencyMismatch):
        _ = usd4 - eur2
    with pytest.raises(CurrencyMismatch):
        _ = usd4 / eur2
    with pytest.raises(CurrencyMismatch):
        _ = usd4 // eur2
    with pytest.raises(CurrencyMismatch):
        _ = usd4 % eur2
    with pytest.raises(CurrencyMismatch):
        _ = divmod(usd4, eur2)

    for bad_op in (
        lambda: usd4 + 4,
        lambda: 4 + usd4,
        lambda: usd4 - 4,
        lambda: usd4 * usd2,
        lambda: usd4 * 1.5,
        lambda: "bad" * usd4,
        lambda: usd4 * True,
        lambda: usd4 / "bad",  # type: ignore[operator]
        lambda: usd4 // "bad",  # type: ignore[operator]
        lambda: usd4 % "bad",
        lambda: divmod(usd4, "bad"),  # type: ignore[operator]
        lambda: 4 / usd4,  # type: ignore[operator]
        lambda: usd4**2,  # type: ignore[operator]
    ):
        with pytest.raises(TypeError):
            bad_op()

    with pytest.raises(ValueError):
        _ = usd4 * Decimal("NaN")

    with pytest.raises(ZeroDivisionError):
        _ = usd4 / Money("0", "USD")
    with pytest.raises(ZeroDivisionError):
        _ = usd4 / 0
    with pytest.raises(ZeroDivisionError):
        _ = usd4 // 0


def test_unary_and_conversions() -> None:
    m = Money("4.435", "EUR")

    assert -m == Money("-4.435", "EUR")
    assert +m == Money("4.435", "EUR")
    assert abs(-m) == m
    assert floor(m) == Money("4", "EUR")
    assert ceil(m) == Money("5", "EUR")
    assert trunc(Money("-4.9", "EUR")) == Money("-4", "EUR")
    assert int(m) == 4
    assert float(m) == 4.435
    assert bool(m) is True
    assert bool(Money("0", "EUR")) is False
