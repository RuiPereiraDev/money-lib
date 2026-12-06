import pickle

import pytest

from money import Currency
from money.exceptions import CurrencyException, InvalidCurrencyFormat


def test_construction_and_idempotency() -> None:
    usd = Currency("USD")

    assert usd.code == "USD"
    assert usd.precision == 2
    assert usd.is_known is True
    assert usd.display_name() == "US Dollar"
    assert usd.symbol() == "$"
    assert Currency(usd) is usd

    custom = Currency("AAA")
    assert custom.code == "AAA"
    assert custom.is_known is False


@pytest.mark.parametrize(
    "bad_code",
    [
        "dummy value",
        "usd",
        "US",
        "USDA",
        "USD\n",
        "US1",
        "",
        123,
        None,
    ],
)
def test_invalid_currency_format(bad_code: object) -> None:
    with pytest.raises(InvalidCurrencyFormat) as exc_info:
        Currency(bad_code)  # type: ignore[arg-type]

    assert isinstance(exc_info.value, ValueError)
    assert isinstance(exc_info.value, CurrencyException)
    assert exc_info.value.currency == bad_code


def test_immutability() -> None:
    currency = Currency("USD")

    with pytest.raises(AttributeError):
        currency.code = "EUR"  # type: ignore[misc]

    with pytest.raises(AttributeError):
        currency._code = "EUR"

    with pytest.raises(AttributeError):
        del currency._code


def test_precision() -> None:
    assert Currency("USD").precision == 2
    assert Currency("JPY").precision == 0
    assert Currency("BHD").precision == 3


def test_locale_display_name_and_symbol() -> None:
    currency = Currency("USD")

    assert currency.display_name() == "US Dollar"
    assert currency.display_name(count=2) == "US dollars"
    assert currency.display_name("pt_PT") == "dólar dos Estados Unidos"
    assert currency.display_name("de_DE") == "US-Dollar"

    assert currency.symbol() == "$"
    assert currency.symbol("pt_PT") == "US$"
    assert currency.symbol("de_DE") == "$"


def test_repr_str_and_pickle() -> None:
    usd = Currency("USD")
    jpy = Currency("JPY")

    assert repr(usd) == "Currency('USD')"
    assert repr(jpy) == "Currency('JPY')"
    assert str(usd) == "USD"
    assert str(jpy) == "JPY"
    assert usd.__reduce__() == (Currency, ("USD",))
    assert pickle.loads(pickle.dumps(usd)) == usd


def test_equality_and_hashing() -> None:
    usd = Currency("USD")

    assert usd == Currency("USD")
    assert usd == "USD"
    assert usd != Currency("JPY")
    assert usd != "JPY"
    assert usd != 10
    assert hash(usd) == hash("USD")
    assert hash(usd) == hash(Currency("USD"))

    mapping = {usd: 1}
    assert mapping["USD"] == 1  # type: ignore[index]
    assert Currency("USD") in {"USD"}


def test_ordering() -> None:
    eur = Currency("EUR")
    jpy = Currency("JPY")
    usd = Currency("USD")

    assert eur < jpy < usd
    assert eur <= Currency("EUR") <= jpy
    assert usd > jpy > eur
    assert usd >= Currency("USD") >= jpy
    assert sorted([usd, eur, jpy]) == [eur, jpy, usd]

    with pytest.raises(TypeError):
        _ = usd < "USD"
    with pytest.raises(TypeError):
        _ = usd <= "USD"
    with pytest.raises(TypeError):
        _ = usd > "USD"
    with pytest.raises(TypeError):
        _ = usd >= "USD"


def test_all_and_choices() -> None:
    from babel import Locale

    all_currencies = Currency.all()
    assert isinstance(all_currencies, tuple)
    assert Currency("USD") in all_currencies
    assert Currency("EUR") in all_currencies
    assert list(all_currencies) == sorted(all_currencies)

    choices = Currency.choices("en_US")
    assert ("USD", "USD - US Dollar") in choices
    assert ("EUR", "EUR - Euro") in choices

    de_choices = Currency.choices(Locale("de", "DE"))
    assert ("USD", "USD - US-Dollar") in de_choices

    hyphen_choices = Currency.choices("pt-PT")
    assert ("USD", "USD - dólar dos Estados Unidos") in hyphen_choices

    fallback_choices = Currency.choices("not-a-valid-locale-xyz")
    assert ("USD", "USD - US Dollar") in fallback_choices
