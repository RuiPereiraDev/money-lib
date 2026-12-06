from collections.abc import Sequence
from typing import Any

from babel import Locale, UnknownLocaleError
from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import get_language

from money import Currency, Money
from money.django.widgets import MoneyWidget
from money.exceptions import InvalidCurrencyFormat


def _get_active_locale() -> str:
    language = get_language()
    if not language:
        return "en_US"
    try:
        sep = "-" if "-" in language and "_" not in language else "_"
        return str(Locale.parse(language, sep=sep))
    except (UnknownLocaleError, ValueError, TypeError):
        return "en_US"


class CurrencyField(forms.ChoiceField):
    """Form ChoiceField validating ISO 4217 currency codes and returning Currency objects."""

    def __init__(
        self,
        *,
        choices: Sequence[Any] | None = None,
        required: bool = True,
        empty_value: Any = None,
        coerce: Any = None,
        **kwargs: Any,
    ) -> None:
        del coerce  # Absorbed when Django's Field.formfield() sees model field choices.
        resolved_choices = list(choices) if choices is not None else Currency.choices(locale=_get_active_locale())
        if not required and not any(key == "" for key, _ in resolved_choices):
            resolved_choices = [("", "---------"), *resolved_choices]

        self.empty_value = empty_value
        super().__init__(choices=resolved_choices, required=required, **kwargs)

    def prepare_value(self, value: Any) -> Any:
        if isinstance(value, Currency):
            return value.code
        return super().prepare_value(value)

    def to_python(self, value: Any) -> Any:
        if value in self.empty_values:
            return self.empty_value
        if isinstance(value, Currency):
            return value
        try:
            return Currency(value)
        except InvalidCurrencyFormat as exc:
            raise ValidationError(
                self.error_messages["invalid_choice"],
                code="invalid_choice",
                params={"value": value},
            ) from exc

    def valid_value(self, value: Any) -> bool:
        text_value = value.code if isinstance(value, Currency) else str(value)
        return super().valid_value(text_value)


class MoneyField(forms.MultiValueField):
    """Form MultiValueField combining a Decimal amount field and a CurrencyField."""

    def __init__(
        self,
        *,
        amount_widget: forms.Widget | type[forms.Widget] | None = None,
        max_value: Any = None,
        min_value: Any = None,
        max_digits: int | None = None,
        decimal_places: int | None = None,
        currency_widget: forms.Widget | type[forms.Widget] | None = None,
        default_currency: Currency | str | None = None,
        currency_choices: Sequence[Any] | None = None,
        choices: Sequence[Any] | None = None,
        required: bool = True,
        localize: bool = False,
        widget: forms.Widget | type[forms.Widget] | None = None,
        **kwargs: Any,
    ) -> None:
        raw_choices = currency_choices if currency_choices is not None else choices
        resolved_choices = (
            list(raw_choices) if raw_choices is not None else Currency.choices(locale=_get_active_locale())
        )
        if not required and default_currency is None and not any(key == "" for key, _ in resolved_choices):
            resolved_choices = [("", "---------"), *resolved_choices]

        amount_field = forms.DecimalField(
            widget=amount_widget or forms.DecimalField.widget,
            max_value=max_value,
            min_value=min_value,
            max_digits=max_digits,
            decimal_places=decimal_places,
            required=False,
            localize=localize,
        )
        currency_field = CurrencyField(
            widget=currency_widget or forms.ChoiceField.widget,
            choices=resolved_choices,
            required=False,
        )

        resolved_widget: forms.Widget | type[forms.Widget]
        if widget is not None:
            resolved_widget = widget
        else:
            resolved_widget = MoneyWidget(
                amount_widget=amount_field.widget,
                currency_widget=currency_field.widget,
                choices=resolved_choices,
            )

        super().__init__(
            fields=(amount_field, currency_field),
            require_all_fields=False,
            required=required,
            localize=localize,
            widget=resolved_widget,
            **kwargs,
        )

        if self.initial is None and default_currency is not None:
            self.initial = [None, Currency(default_currency).code]

    def compress(self, data_list: Sequence[Any] | None) -> Money | None:
        if not data_list:
            if self.required:
                raise ValidationError(self.error_messages["required"], code="required")
            return None

        amount = data_list[0] if len(data_list) >= 1 else None
        currency = data_list[1] if len(data_list) >= 2 else None

        if amount is None or amount in self.empty_values:
            if self.required:
                raise ValidationError(self.error_messages["required"], code="required")
            return None

        if currency is None or currency in self.empty_values:
            raise ValidationError(self.error_messages["incomplete"], code="incomplete")

        try:
            return Money(amount, currency)
        except (InvalidCurrencyFormat, ValueError, TypeError) as exc:
            raise ValidationError(self.error_messages["invalid"], code="invalid") from exc
