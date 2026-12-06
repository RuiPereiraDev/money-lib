from decimal import Decimal
from typing import TYPE_CHECKING, ClassVar

import pytest

pytest.importorskip("django")

from django import forms as django_forms
from django.contrib import admin
from django.test import RequestFactory
from django.utils import translation

from money import Currency, Money
from money.django import forms, widgets
from tests.django_app.models import ChoiceProduct, CurrencyOnlyItem, Product

if TYPE_CHECKING:
    _ProductModelForm = django_forms.ModelForm[Product]
    _ChoiceProductModelForm = django_forms.ModelForm[ChoiceProduct]
    _CurrencyOnlyModelForm = django_forms.ModelForm[CurrencyOnlyItem]
else:
    _ProductModelForm = django_forms.ModelForm
    _ChoiceProductModelForm = django_forms.ModelForm
    _CurrencyOnlyModelForm = django_forms.ModelForm


class ProductForm(_ProductModelForm):
    class Meta:
        model = Product
        fields: ClassVar[list[str]] = ["name", "price", "discount_price"]


class ChoiceProductForm(_ChoiceProductModelForm):
    class Meta:
        model = ChoiceProduct
        fields: ClassVar[list[str]] = ["price"]


class CurrencyOnlyForm(_CurrencyOnlyModelForm):
    class Meta:
        model = CurrencyOnlyItem
        fields: ClassVar[list[str]] = ["currency", "choice_currency"]


def test_money_widget_decompress_and_text_input() -> None:
    widget = widgets.MoneyWidget()
    assert widget.decompress(None) == [None, None]
    assert widget.decompress(Money("12.345", "USD")) == [Decimal("12.345"), "USD"]
    assert widget.decompress((Decimal("5"), Currency("EUR"))) == [Decimal("5"), "EUR"]
    assert widget.decompress(Decimal("9.99")) == [Decimal("9.99"), None]
    assert widget.decompress(object()) == [None, None]

    # Non-ChoiceWidget currency_widget must not fail with unexpected 'choices' kwarg
    text_widget = widgets.MoneyWidget(currency_widget=django_forms.TextInput, choices=[("USD", "USD")])
    html = text_widget.render("price", Money("10.00", "USD"))
    assert "10.00" in html
    assert "USD" in html

    # Already-instantiated ChoiceWidget gets choices updated
    select_instance = django_forms.Select()
    inst_widget = widgets.MoneyWidget(currency_widget=select_instance, choices=[("EUR", "Euro")])
    assert list(inst_widget.widgets[1].choices) == [("EUR", "Euro")]  # type: ignore[attr-defined]


def test_form_currency_field() -> None:
    field = forms.CurrencyField()
    assert isinstance(field.choices, list)
    assert ("USD", "USD - US Dollar") in field.choices
    assert field.prepare_value(Currency("USD")) == "USD"
    assert field.prepare_value("USD") == "USD"
    assert field.to_python(Currency("USD")) == Currency("USD")
    assert field.valid_value(Currency("USD")) is True
    assert field.clean("EUR") == Currency("EUR")

    with pytest.raises(django_forms.ValidationError):
        field.clean("BAD_CODE")
    with pytest.raises(django_forms.ValidationError):
        field.to_python("INVALID")

    optional_field = forms.CurrencyField(required=False)
    assert optional_field.clean("") is None

    with translation.override("pt-pt"):
        pt_field = forms.CurrencyField()
        assert isinstance(pt_field.choices, list)
        assert ("USD", "USD - dólar dos Estados Unidos") in pt_field.choices

    with translation.override(None):
        none_lang_field = forms.CurrencyField()
        assert isinstance(none_lang_field.choices, list)
        assert ("USD", "USD - US Dollar") in none_lang_field.choices

    with translation.override("not-a-valid-lang-xyz"):
        bad_lang_field = forms.CurrencyField()
        assert isinstance(bad_lang_field.choices, list)
        assert ("USD", "USD - US Dollar") in bad_lang_field.choices


def test_form_money_field_validation_and_defaults() -> None:
    required_field = forms.MoneyField(max_digits=10, decimal_places=2, default_currency="USD")
    assert required_field.initial == [None, "USD"]
    assert required_field.clean(["12.50", "EUR"]) == Money("12.50", "EUR")

    with pytest.raises(django_forms.ValidationError):
        required_field.compress([])
    with pytest.raises(django_forms.ValidationError):
        required_field.compress(["10.00", "invalid"])
    with pytest.raises(django_forms.ValidationError):
        required_field.clean(["", "USD"])
    with pytest.raises(django_forms.ValidationError):
        required_field.clean(["12.50", ""])

    optional_field = forms.MoneyField(
        max_digits=10,
        decimal_places=2,
        default_currency="USD",
        required=False,
        widget=widgets.MoneyWidget(choices=[("USD", "USD")]),
    )
    assert optional_field.compress([]) is None
    # Clearing amount on optional field returns None even if currency dropdown remains defaulted
    assert optional_field.clean(["", "USD"]) is None
    with pytest.raises(django_forms.ValidationError):
        optional_field.clean(["12.50", ""])


def test_model_forms_create_edit_and_admin() -> None:
    # Unbound ModelForm renders without currency_choices specified (Babel fallback)
    unbound = ProductForm()
    html = unbound.as_p()
    assert "USD - US Dollar" in html

    # Create valid Product via ModelForm
    form = ProductForm(
        data={
            "name": "Widget",
            "price_0": "19.95",
            "price_1": "EUR",
            "discount_price_0": "",
            "discount_price_1": "",
        }
    )
    assert form.is_valid(), form.errors
    product = form.save()
    assert product.price == Money("19.9500", "EUR")
    assert product.discount_price is None

    # Edit existing Product preserves initial Money amount and currency
    edit_form = ProductForm(instance=product)
    edit_html = edit_form.as_p()
    assert "19.95" in edit_html

    product.refresh_from_db()
    refreshed_edit_html = ProductForm(instance=product).as_p()
    assert "19.9500" in refreshed_edit_html

    # Invalid choice rejected in ChoiceProductForm
    bad_choice = ChoiceProductForm(data={"price_0": "10.00", "price_1": "JPY"})
    assert not bad_choice.is_valid()
    assert "price" in bad_choice.errors

    # Standalone CurrencyField ModelForm works with and without choices
    curr_form = CurrencyOnlyForm(data={"currency": "GBP", "choice_currency": ""})
    assert curr_form.is_valid(), curr_form.errors
    saved_curr = curr_form.save()
    assert saved_curr.currency == Currency("GBP")
    assert saved_curr.choice_currency is None

    # Django Admin ModelAdmin form instantiation smoke test
    site = admin.AdminSite()
    model_admin = admin.ModelAdmin(Product, site)
    request = RequestFactory().get("/admin/")
    admin_form_cls = model_admin.get_form(request)
    admin_form = admin_form_cls()
    assert "price" in admin_form.fields
