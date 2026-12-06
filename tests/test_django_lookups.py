import asyncio
from decimal import Decimal

import pytest

pytest.importorskip("django")

from django.db.models import ExpressionWrapper, F, Q

from money import Currency, Money
from money.exceptions import CurrencyMismatch
from tests.django_app.models import CurrencyOnlyItem, Order, Product


def test_comparison_lookups_currency_aware() -> None:
    p_usd_10 = Product.objects.create(name="usd10", price=Money("10", "USD"))
    p_usd_20 = Product.objects.create(name="usd20", price=Money("20", "USD"))
    p_eur_10 = Product.objects.create(name="eur10", price=Money("10", "EUR"))
    p_eur_30 = Product.objects.create(name="eur30", price=Money("30", "EUR"))

    assert set(Product.objects.filter(price=Money("10", "USD"))) == {p_usd_10}
    assert set(Product.objects.exclude(price=Money("10", "USD"))) == {p_usd_20, p_eur_10, p_eur_30}
    assert set(Product.objects.filter(price__gt=Money("10", "USD"))) == {p_usd_20}
    assert set(Product.objects.filter(price__gte=Money("10", "USD"))) == {p_usd_10, p_usd_20}
    assert set(Product.objects.filter(price__lt=Money("20", "EUR"))) == {p_eur_10}
    assert set(Product.objects.filter(price__lte=Money("30", "EUR"))) == {p_eur_10, p_eur_30}

    combined = Product.objects.filter(Q(price=Money("10", "USD")) | Q(price=Money("30", "EUR")))
    assert set(combined) == {p_usd_10, p_eur_30}

    # Plain scalar fallback ignores currency
    assert set(Product.objects.filter(price=Decimal("10"))) == {p_usd_10, p_eur_10}
    assert set(Product.objects.filter(discount_price=None)) == {p_usd_10, p_usd_20, p_eur_10, p_eur_30}


def test_in_lookup_currency_aware() -> None:
    p_usd_10 = Product.objects.create(name="usd10", price=Money("10", "USD"))
    p_usd_20 = Product.objects.create(name="usd20", price=Money("20", "USD"))
    p_eur_10 = Product.objects.create(name="eur10", price=Money("10", "EUR"))
    p_gbp_10 = Product.objects.create(name="gbp10", price=Money("10", "GBP"))

    assert set(Product.objects.filter(price__in=[Money("10", "USD"), Money("20", "USD")])) == {p_usd_10, p_usd_20}
    assert set(Product.objects.filter(price__in=[Money("10", "USD"), Money("10", "EUR")])) == {p_usd_10, p_eur_10}
    assert set(Product.objects.filter(price__in=[Money("10", "USD"), None])) == {p_usd_10}
    assert list(Product.objects.filter(price__in=[])) == []
    assert list(Product.objects.filter(price__in=[None])) == []
    assert set(Product.objects.filter(price__in=[Decimal("10")])) == {p_usd_10, p_eur_10, p_gbp_10}

    subquery = Product.objects.filter(price_currency="USD").values("price")
    assert set(Product.objects.filter(price__in=subquery)) == {p_usd_10, p_usd_20, p_eur_10, p_gbp_10}

    with pytest.raises(TypeError, match="mix Money"):
        list(Product.objects.filter(price__in=[Money("10", "USD"), Decimal("20")]))


def test_range_lookup_currency_aware() -> None:
    p_usd_5 = Product.objects.create(name="usd5", price=Money("5", "USD"))
    p_usd_15 = Product.objects.create(name="usd15", price=Money("15", "USD"))
    Product.objects.create(name="eur10", price=Money("10", "EUR"))
    Product.objects.create(name="usd25", price=Money("25", "USD"))

    ranged = Product.objects.filter(price__range=(Money("5", "USD"), Money("15", "USD")))
    assert set(ranged) == {p_usd_5, p_usd_15}

    assert len(list(Product.objects.filter(price__range=(Decimal("5"), Decimal("15"))))) == 3

    with pytest.raises(CurrencyMismatch):
        list(Product.objects.filter(price__range=(Money("5", "USD"), Money("15", "EUR"))))

    with pytest.raises(TypeError, match="mix Money"):
        list(Product.objects.filter(price__range=(Money("5", "USD"), Decimal("15"))))

    with pytest.raises(ValueError, match="exactly two bounds"):
        list(Product.objects.filter(price__range=(Money("5", "USD"),)))


def test_related_joins_and_currency_partial_lookups() -> None:
    p_usd = Product.objects.create(name="usd", price=Money("25", "USD"))
    p_eur = Product.objects.create(name="eur", price=Money("30", "EUR"))
    o_usd = Order.objects.create(product=p_usd, quantity=2)
    Order.objects.create(product=p_eur, quantity=1)

    assert list(Order.objects.filter(product__price__gt=Money("20", "USD"))) == [o_usd]
    assert list(Order.objects.filter(product__price=Money("25", "USD"))) == [o_usd]
    assert list(Order.objects.filter(product__price__range=(Money("20", "USD"), Money("30", "USD")))) == [o_usd]

    CurrencyOnlyItem.objects.create(currency=Currency("USD"))
    CurrencyOnlyItem.objects.create(currency=Currency("EUR"))
    assert Product.objects.filter(price_currency__startswith="U").count() == 1
    assert CurrencyOnlyItem.objects.filter(currency="USD").count() == 1
    assert CurrencyOnlyItem.objects.filter(currency__startswith="E").count() == 1

    # Non-column annotated expression rejects Money lookups
    price_field = Product._meta.get_field("price")
    annotated = Product.objects.annotate(doubled=ExpressionWrapper(F("price") * 2, output_field=price_field))
    with pytest.raises(ValueError, match="non-column expression"):
        list(annotated.filter(doubled=Money("50", "USD")))
    with pytest.raises(ValueError, match="non-column expression"):
        list(annotated.filter(doubled__in=[Money("50", "USD")]))
    with pytest.raises(ValueError, match="non-column expression"):
        list(annotated.filter(doubled__range=(Money("10", "USD"), Money("50", "USD"))))


def test_money_manager_update_and_aupdate() -> None:
    p1 = Product.objects.create(name="u1", price=Money("10", "USD"), discount_price=Money("8", "USD"))
    p2 = Product.objects.create(name="u2", price=Money("20", "EUR"), discount_price=Money("15", "EUR"))

    updated = Product.objects.filter(pk=p1.pk).update(
        name="renamed",
        price=Money("99.5000", "GBP"),
        price_currency="GBP",
        discount_price=None,
    )
    assert updated == 1
    p1.refresh_from_db()
    assert p1.name == "renamed"
    assert p1.price == Money("99.5000", "GBP")
    assert p1.discount_price is None
    assert p1.discount_price_currency is None

    # Plain Decimal / F() update still works
    Product.objects.filter(pk=p2.pk).update(price=F("price") + Decimal("5"))
    p2.refresh_from_db()
    assert p2.price == Money("25.0000", "EUR")

    with pytest.raises(ValueError, match="Conflicting currency"):
        Product.objects.filter(pk=p1.pk).update(price=Money("10", "USD"), price_currency="EUR")

    with pytest.raises(ValueError, match="Conflicting currency"):
        Product.objects.filter(pk=p1.pk).update(discount_price=None, discount_price_currency="USD")

    async_count = asyncio.run(Product.objects.filter(pk=p2.pk).aupdate(price=Money("55.0000", "JPY")))
    assert async_count == 1
    p2.refresh_from_db()
    assert p2.price == Money("55.0000", "JPY")
