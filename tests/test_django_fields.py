import json
from decimal import Decimal

import pytest

django = pytest.importorskip("django")

from django.apps import apps  # noqa: E402
from django.core import serializers  # noqa: E402
from django.core.exceptions import ValidationError  # noqa: E402
from django.db import models  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.graph import MigrationGraph  # noqa: E402
from django.db.migrations.state import ModelState, ProjectState  # noqa: E402
from django.db.models import F  # noqa: E402

from money import Currency, Money  # noqa: E402
from money.django import CurrencyField, MoneyField  # noqa: E402
from tests.django_app.models import (  # noqa: E402
    ChildPriced,
    ChoiceProduct,
    ConcretePriced,
    CurrencyOnlyItem,
    CustomColumnProduct,
    DbDefaultProduct,
    ExplicitCurrencyProduct,
    ParentPriced,
    Product,
    ProxyProduct,
    ValidatedProduct,
)


def test_crud_and_currency_field_values() -> None:
    p1 = Product.objects.create(name="a", price=Money("12.3450", "EUR"))
    p1_db = Product.objects.get(pk=p1.pk)
    assert p1_db.price == Money("12.3450", "EUR")
    assert isinstance(p1_db.price_currency, Currency)
    assert p1_db.price_currency == "EUR"
    assert p1_db.discount_price is None

    p2 = Product.objects.create(name="b", price="7.50", price_currency="GBP", discount_price=Money("5.00", "GBP"))
    p2_db = Product.objects.get(pk=p2.pk)
    assert p2_db.price == Money("7.5000", "GBP")
    assert p2_db.discount_price == Money("5.0000", "GBP")

    p2_db.discount_price = None
    p2_db.save()
    p2_reloaded = Product.objects.get(pk=p2.pk)
    assert p2_reloaded.discount_price is None
    assert p2_reloaded.discount_price_currency is None

    p3 = Product.objects.create(name="default")
    assert p3.price == Money("10.0000", "USD")
    assert p3.price_currency == Currency("USD")


def test_db_default_and_custom_column_and_explicit_currency() -> None:
    db_def = DbDefaultProduct.objects.create()
    db_def_reloaded = DbDefaultProduct.objects.get(pk=db_def.pk)
    assert db_def_reloaded.price == Money("5.00", "EUR")

    custom = CustomColumnProduct.objects.create(amount=Money("19.99", "JPY"))
    custom_db = CustomColumnProduct.objects.get(pk=custom.pk)
    assert custom_db.amount == Money("19.99", "JPY")
    assert custom_db.curr == Currency("JPY")

    explicit = ExplicitCurrencyProduct.objects.create(price=Money("42.00", "CAD"))
    explicit_db = ExplicitCurrencyProduct.objects.get(pk=explicit.pk)
    assert explicit_db.price == Money("42.00", "CAD")
    assert explicit_db.price_currency == Currency("CAD")


def test_field_configuration_errors() -> None:
    with pytest.raises(ValueError, match="Conflicting default"):
        MoneyField(max_digits=10, decimal_places=2, default=Money("1", "USD"), default_currency="EUR")

    with pytest.raises(ValueError, match="Conflicting db_default"):
        MoneyField(max_digits=10, decimal_places=2, db_default=Money("1", "USD"), currency_db_default="EUR")

    with pytest.raises(TypeError, match="must be a CurrencyField"):

        class BadModel(models.Model):
            price_currency = models.IntegerField()
            price = MoneyField(max_digits=10, decimal_places=2)

            class Meta:
                app_label = "django_app"
                managed = False

            def __str__(self) -> str:
                return str(self.price)


def test_full_clean_and_validators() -> None:
    valid = ValidatedProduct(price=Money("50.00", "USD"))
    valid.full_clean()

    with pytest.raises(ValidationError) as exc_low:
        ValidatedProduct(price=Money("-1.00", "USD")).full_clean()
    assert "price" in exc_low.value.message_dict

    with pytest.raises(ValidationError) as exc_high:
        ValidatedProduct(price=Money("150.00", "USD")).full_clean()
    assert "price" in exc_high.value.message_dict

    with pytest.raises(ValidationError) as exc_digits:
        ValidatedProduct(price=Money("12345.00", "USD")).full_clean()
    assert "price" in exc_digits.value.message_dict

    with pytest.raises(ValidationError) as exc_mismatch:
        ValidatedProduct(price=Money("50.00", "EUR")).full_clean()
    assert "price" in exc_mismatch.value.message_dict

    item = CurrencyOnlyItem(currency=Currency("EUR"), choice_currency=Currency("USD"))
    item.full_clean()

    with pytest.raises(ValidationError):
        CurrencyOnlyItem(currency="INVALID").full_clean()


def test_defer_only_f_expressions_and_fetch_modes() -> None:
    p = Product.objects.create(name="deferred", price=Money("25.0000", "USD"))

    deferred = Product.objects.defer("price").get(pk=p.pk)
    assert deferred.price == Money("25.0000", "USD")

    only_id = Product.objects.only("id").get(pk=p.pk)
    assert only_id.price == Money("25.0000", "USD")

    only_id.price = F("price") + Decimal("5.0000")
    only_id.save()
    # Django 6.0 refreshes expression-assigned fields via RETURNING (or deferred refresh)
    assert only_id.price == Money("30.0000", "USD")

    if django.VERSION >= (6, 1):
        from django.core.exceptions import FieldFetchBlocked

        Product.objects.create(name="peer2", price=Money("40.0000", "EUR"))
        qs_peers = list(Product.objects.all().fetch_mode(models.FETCH_PEERS).defer("price", "price_currency"))
        assert qs_peers[0].price == Money("30.0000", "USD")
        assert qs_peers[1].price == Money("40.0000", "EUR")

        qs_raise = Product.objects.all().fetch_mode(models.FETCH_RAISE).get(pk=p.pk)
        assert qs_raise.price == Money("30.0000", "USD")

        qs_raise_deferred = Product.objects.all().fetch_mode(models.FETCH_RAISE).defer("price").get(pk=p.pk)
        with pytest.raises(FieldFetchBlocked):
            _ = qs_raise_deferred.price


def test_inheritance_models() -> None:
    concrete = ConcretePriced.objects.create(title="c1")
    concrete_db = ConcretePriced.objects.get(pk=concrete.pk)
    assert concrete_db.price == Money("1.00", "USD")

    child = ChildPriced.objects.create(price=Money("9.50", "EUR"), extra="info")
    assert ParentPriced.objects.get(pk=child.pk).price == Money("9.50", "EUR")
    assert ChildPriced.objects.defer("price").get(pk=child.pk).price == Money("9.50", "EUR")

    ProxyProduct.objects.create(name="proxied", price=Money("77.0000", "GBP"))
    assert ProxyProduct.objects.get(name="proxied").price == Money("77.0000", "GBP")


def test_deconstruct_and_migrations_idempotency() -> None:
    models_to_check: tuple[type[models.Model], ...] = (
        Product,
        ChoiceProduct,
        DbDefaultProduct,
        CustomColumnProduct,
        ExplicitCurrencyProduct,
        ConcretePriced,
    )
    for model in models_to_check:
        for field in model._meta.local_fields:
            if isinstance(field, (MoneyField, CurrencyField)):
                name, path, args, kwargs = field.deconstruct()
                reconstructed = field.__class__(*args, **kwargs)
                reconstructed.set_attributes_from_name(name)
                assert reconstructed.deconstruct() == (name, path, args, kwargs)

    app_config = apps.get_app_config("django_app")
    state_from_models = ProjectState.from_apps(apps)
    reconstructed_state = ProjectState()
    for model in app_config.get_models():
        reconstructed_state.add_model(ModelState.from_model(model))

    autodetector = MigrationAutodetector(reconstructed_state, state_from_models)
    changes = autodetector.changes(graph=MigrationGraph())
    assert changes == {}

    # Historical ProjectState model rendering works without companion field clashes
    hist_product = reconstructed_state.apps.get_model("django_app", "Product")
    hist_instance = hist_product(price=Money("15.0000", "EUR"))
    assert hist_instance.price == Money("15.0000", "EUR")


def test_serializers_json_roundtrip() -> None:
    p = Product.objects.create(name="serial", price=Money("1234.5600", "EUR"), discount_price=None)
    item = CurrencyOnlyItem.objects.create(currency=Currency("JPY"), choice_currency=Currency("USD"))

    payload = serializers.serialize("json", [p, item])
    raw_items = json.loads(payload)
    assert raw_items[0]["fields"]["price"] == "1234.5600"
    assert raw_items[0]["fields"]["price_currency"] == "EUR"
    assert raw_items[0]["fields"]["discount_price"] is None
    assert raw_items[1]["fields"]["currency"] == "JPY"

    deserialized = list(serializers.deserialize("json", payload))
    restored_p = deserialized[0].object
    restored_item = deserialized[1].object
    assert isinstance(restored_p, Product)
    assert isinstance(restored_item, CurrencyOnlyItem)
    assert restored_p.price == Money("1234.5600", "EUR")
    assert restored_p.discount_price is None
    assert restored_item.currency == Currency("JPY")
    assert restored_item.choice_currency == Currency("USD")


def test_django61_optional_decimal_precision() -> None:
    if django.VERSION < (6, 1):
        pytest.skip("Optional DecimalField max_digits/decimal_places requires Django 6.1+")

    field = MoneyField()
    assert field.check() == []


def test_field_edge_cases_and_custom_validator() -> None:
    from django.db import connection

    cf = CurrencyField(default=Currency("USD"), db_default=Currency("EUR"))
    _, _, _, cf_kwargs = cf.deconstruct()
    assert cf_kwargs["default"] == "USD"
    assert cf_kwargs["db_default"] == "EUR"
    assert cf.to_python("") == ""
    assert cf.to_python(None) is None
    assert cf.from_db_value("", None, connection) == ""
    assert cf.from_db_value(None, None, connection) is None

    blank_item = CurrencyOnlyItem(currency="", choice_currency=None)
    currency_model_field = CurrencyOnlyItem._meta.get_field("choice_currency")
    assert currency_model_field.value_to_string(blank_item) == ""

    # MoneyFieldProxy raises when currency is missing for non-None amount
    incomplete = Product(name="incomplete", price=Decimal("10"), price_currency="")
    with pytest.raises(ValueError, match="without a currency"):
        _ = incomplete.price

    # MoneyField.value_to_string handles None and raw Decimal
    price_field = Product._meta.get_field("price")
    discount_field = Product._meta.get_field("discount_price")
    assert discount_field.value_to_string(incomplete) == ""
    assert price_field.value_to_string(Product(price=Money("3.25", "USD"))) == "3.25"

    # MoneyField with Currency currency_db_default and custom callable validator
    def require_even_dollars(value: object) -> None:
        if isinstance(value, Money) and value.amount % 2 != 0:
            raise ValidationError("Must be even", code="even")

    mf = MoneyField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("5.00"),
        currency_db_default=Currency("USD"),
        validators=[require_even_dollars],
        error_messages={"even": "Custom even error"},
    )
    assert mf.currency_db_default == "USD"
    assert mf.formfield() is not None
    with pytest.raises(ValidationError, match="Custom even error"):
        mf.run_validators(Money("3.00", "USD"))

    mf_str_db = MoneyField(max_digits=10, decimal_places=2, currency_db_default="GBP")
    assert mf_str_db.currency_db_default == "GBP"
