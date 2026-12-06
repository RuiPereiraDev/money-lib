from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from django import forms
from django.forms.widgets import ChoiceWidget

from money import Money


class MoneyWidget(forms.MultiWidget):
    """MultiWidget rendering separate amount and currency subwidgets."""

    def __init__(
        self,
        amount_widget: forms.Widget | type[forms.Widget] = forms.NumberInput,
        currency_widget: forms.Widget | type[forms.Widget] = forms.Select,
        choices: Sequence[Any] | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> None:
        if isinstance(currency_widget, type):
            if issubclass(currency_widget, ChoiceWidget) and choices is not None:
                currency_widget = currency_widget(choices=choices)
            else:
                currency_widget = currency_widget()
        elif isinstance(currency_widget, ChoiceWidget) and choices is not None:
            currency_widget.choices = choices

        super().__init__((amount_widget, currency_widget), attrs)

    def decompress(self, value: Any) -> list[Any]:
        if value is None:
            return [None, None]
        if isinstance(value, Money):
            return [value.amount, value.currency.code]
        if isinstance(value, (list, tuple)):
            amount = value[0] if len(value) >= 1 else None
            currency = value[1] if len(value) >= 2 else None
            return [amount, str(currency) if currency is not None else None]
        if isinstance(value, (Decimal, int, str)):
            return [value, None]
        return [None, None]
