from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django import forms as django_forms
from django.core import validators
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.fields import NOT_PROVIDED
from django.db.models.query_utils import DeferredAttribute
from django.utils.translation import gettext_lazy as _

from money import Currency, Money
from money.django import forms
from money.django.lookups import MONEY_LOOKUPS
from money.exceptions import CurrencyMismatch, InvalidCurrencyFormat

if TYPE_CHECKING:
    from django.db.backends.base.base import BaseDatabaseWrapper

    _CharFieldBase = models.CharField[Currency | str | None, Currency | None]
    _DecimalFieldBase = models.DecimalField[Money | Decimal | int | str | None, Money | None]
else:
    _CharFieldBase = models.CharField
    _DecimalFieldBase = models.DecimalField


def _currency_field_name(name: str) -> str:
    return f"{name}_currency"


class CurrencyField(_CharFieldBase):
    """Django CharField storing a 3-letter ISO 4217 code and returning Currency instances."""

    description = _("Currency Object")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        default = kwargs.get("default", NOT_PROVIDED)
        if isinstance(default, Currency):
            kwargs["default"] = default.code

        db_default = kwargs.get("db_default", NOT_PROVIDED)
        if isinstance(db_default, Currency):
            kwargs["db_default"] = db_default.code

        kwargs["max_length"] = 3
        super().__init__(*args, **kwargs)

        # MaxLengthValidator calls len(value), which fails for Currency objects.
        self.validators = [v for v in self.validators if not isinstance(v, validators.MaxLengthValidator)]

    def to_python(self, value: Any) -> Currency | None:
        if value is None:
            return None
        if value == "":
            return ""  # type: ignore[return-value]
        if isinstance(value, Currency):
            return value
        try:
            return Currency(value)
        except InvalidCurrencyFormat as exc:
            raise ValidationError(
                _("%(value)r is not a valid ISO 4217 currency code."),
                code="invalid",
                params={"value": value},
            ) from exc

    def from_db_value(
        self,
        value: Any,
        expression: Any,
        connection: BaseDatabaseWrapper,
    ) -> Currency | None:
        if value is None:
            return None
        if value == "":
            return ""  # type: ignore[return-value]
        return Currency(value)

    def get_prep_value(self, value: Any) -> Any:
        value = models.Field.get_prep_value(self, value)
        if isinstance(value, Currency):
            return value.code
        return value

    def get_default(self) -> Any:
        default = super().get_default()
        if isinstance(default, str) and default != "":
            return Currency(default)
        return default

    def value_to_string(self, obj: models.Model) -> str:
        value = self.value_from_object(obj)
        if value is None:
            return ""
        return value.code if isinstance(value, Currency) else str(value)

    def deconstruct(self) -> tuple[str, str, Sequence[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        if kwargs.get("max_length") == 3:
            del kwargs["max_length"]
        if isinstance(kwargs.get("default"), Currency):
            kwargs["default"] = kwargs["default"].code
        if isinstance(kwargs.get("db_default"), Currency):
            kwargs["db_default"] = kwargs["db_default"].code
        return name, path, args, kwargs

    def formfield(self, **kwargs: Any) -> django_forms.Field | None:
        defaults: dict[str, Any] = {
            "form_class": forms.CurrencyField,
            "choices_form_class": forms.CurrencyField,
        }
        if self.choices is not None:
            defaults["empty_value"] = None if self.null else ""
        defaults.update(kwargs)
        return models.Field.formfield(self, **defaults)


class MoneyFieldProxy(DeferredAttribute):
    """Descriptor combining a MoneyField Decimal column and its companion CurrencyField."""

    field: MoneyField

    def __init__(self, field: MoneyField, currency_field_name: str) -> None:
        super().__init__(field)
        self.currency_field_name = currency_field_name

    def __get__(self, instance: models.Model | None, cls: type[models.Model] | None = None) -> Any:
        if instance is None:
            return self

        amount = super().__get__(instance, cls)
        if amount is None or isinstance(amount, Money) or hasattr(amount, "resolve_expression"):
            return amount

        currency = getattr(instance, self.currency_field_name)
        if currency is None or currency == "":
            raise ValueError(
                f"Cannot construct Money for '{self.field.name}' without a currency on '{self.currency_field_name}'."
            )
        return Money(amount, currency)

    def __set__(self, instance: models.Model, value: Any) -> None:
        if value is None:
            instance.__dict__[self.field.name] = None
            if self.field.null:
                setattr(instance, self.currency_field_name, None)
            return

        if isinstance(value, Money):
            instance.__dict__[self.field.name] = value.amount
            setattr(instance, self.currency_field_name, value.currency)
            return

        if value is models.DEFERRED or hasattr(value, "resolve_expression"):
            instance.__dict__[self.field.name] = value
            return

        instance.__dict__[self.field.name] = (
            value if isinstance(value, Decimal) else models.DecimalField.to_python(self.field, value)
        )


class MoneyField(_DecimalFieldBase):
    """Django DecimalField backed by an amount column and a companion CurrencyField column."""

    if TYPE_CHECKING:
        _pyi_lookup_exact_type: Money | Decimal | int | str  # type: ignore[assignment]

    description = _("Money Object")

    def __init__(
        self,
        verbose_name: str | None = None,
        name: str | None = None,
        max_digits: int | None = None,
        decimal_places: int | None = None,
        default_currency: Currency | str | None = None,
        currency_choices: Sequence[Any] | None = None,
        currency_field_name: str | None = None,
        currency_db_default: Any = NOT_PROVIDED,
        **kwargs: Any,
    ) -> None:
        default = kwargs.get("default", NOT_PROVIDED)
        if isinstance(default, Money):
            if default_currency is not None and Currency(default_currency) != default.currency:
                raise ValueError(
                    f"Conflicting default ({default.currency}) and default_currency ({default_currency!r})."
                )
            default_currency = default.currency
            kwargs["default"] = default.amount

        db_default = kwargs.get("db_default", NOT_PROVIDED)
        if isinstance(db_default, Money):
            if currency_db_default is not NOT_PROVIDED and Currency(currency_db_default) != db_default.currency:
                raise ValueError(
                    f"Conflicting db_default ({db_default.currency}) and currency_db_default ({currency_db_default!r})."
                )
            currency_db_default = db_default.currency.code
            kwargs["db_default"] = db_default.amount
        elif isinstance(currency_db_default, Currency):
            currency_db_default = currency_db_default.code
        elif isinstance(currency_db_default, str):
            currency_db_default = Currency(currency_db_default).code

        self.default_currency: Currency | None = Currency(default_currency) if default_currency is not None else None
        self.currency_choices = currency_choices
        self.currency_field_name = currency_field_name
        self.currency_db_default = currency_db_default
        self.currency_field: CurrencyField | None = None
        self._currency_creation_counter = models.Field.creation_counter
        models.Field.creation_counter += 1

        super().__init__(verbose_name, name, max_digits, decimal_places, **kwargs)

    def contribute_to_class(self, cls: type[models.Model], name: str, private_only: bool = False) -> None:
        currency_name = self.currency_field_name or _currency_field_name(name)

        if not private_only and not cls._meta.abstract and not cls._meta.proxy:
            existing_names = {f.name for f in cls._meta.local_fields}
            if currency_name in existing_names:
                existing_field = cls._meta.get_field(currency_name)
                if not isinstance(existing_field, CurrencyField):
                    raise TypeError(
                        f"Existing companion field '{currency_name}' on {cls.__name__} must be a CurrencyField."
                    )
                self.currency_field = existing_field
            else:
                curr_kwargs: dict[str, Any] = {
                    "choices": self.currency_choices,
                    "null": self.null,
                    "blank": self.blank,
                    "editable": False,
                }
                if self.default_currency is not None:
                    curr_kwargs["default"] = self.default_currency.code
                if self.currency_db_default is not NOT_PROVIDED:
                    curr_kwargs["db_default"] = self.currency_db_default

                currency_field = CurrencyField(**curr_kwargs)
                currency_field.creation_counter = self._currency_creation_counter
                cls.add_to_class(currency_name, currency_field)
                self.currency_field = currency_field

        super().contribute_to_class(cls, name, private_only=private_only)
        setattr(cls, self.attname, MoneyFieldProxy(self, currency_name))

    def to_python(self, value: Any) -> Any:
        if isinstance(value, Money):
            return value
        return super().to_python(value)

    def get_prep_value(self, value: Any) -> Any:
        if isinstance(value, Money):
            value = value.amount
        return super().get_prep_value(value)

    def get_db_prep_value(self, value: Any, connection: BaseDatabaseWrapper, prepared: bool = False) -> Any:
        if isinstance(value, Money):
            value = value.amount
        return super().get_db_prep_value(value, connection, prepared)

    def pre_save(self, model_instance: models.Model, add: bool) -> Any:
        value = super().pre_save(model_instance, add)
        if isinstance(value, Money):
            return value.amount
        return value

    def value_to_string(self, obj: models.Model) -> str:
        value = self.value_from_object(obj)
        if value is None:
            return ""
        if isinstance(value, Money):
            return str(value.amount)
        return str(value)

    def run_validators(self, value: Any) -> None:
        if value in self.empty_values:
            return

        errors: list[ValidationError] = []
        for validator in self.validators:
            target = value
            if isinstance(value, Money) and (
                isinstance(validator, validators.DecimalValidator)
                or (
                    isinstance(validator, validators.BaseValidator)
                    and isinstance(validator.limit_value, (int, float, Decimal))
                )
            ):
                target = value.amount

            try:
                validator(target)
            except CurrencyMismatch as exc:
                errors.append(ValidationError(str(exc), code="currency_mismatch"))
            except ValidationError as exc:
                if hasattr(exc, "code") and exc.code in self.error_messages:
                    exc.message = self.error_messages[exc.code]
                errors.extend(exc.error_list)

        if errors:
            raise ValidationError(errors)

    def deconstruct(self) -> tuple[str, str, Sequence[Any], dict[str, Any]]:
        name, path, args, kwargs = super().deconstruct()
        if isinstance(self.default, Money):  # pragma: no cover - defensive if subclass overrides default
            kwargs["default"] = self.default.amount
        if self.default_currency is not None:
            kwargs["default_currency"] = self.default_currency.code
        if self.currency_choices is not None:
            kwargs["currency_choices"] = self.currency_choices
        if self.currency_field_name is not None:
            kwargs["currency_field_name"] = self.currency_field_name
        if self.currency_db_default is not NOT_PROVIDED:
            kwargs["currency_db_default"] = self.currency_db_default
        return name, path, args, kwargs

    def formfield(self, **kwargs: Any) -> django_forms.Field | None:
        defaults: dict[str, Any] = {
            "form_class": forms.MoneyField,
            "default_currency": self.default_currency,
            "currency_choices": self.currency_choices,
        }
        if isinstance(self.default, Decimal):
            defaults["initial"] = (
                Money(self.default, self.default_currency) if self.default_currency is not None else self.default
            )
        defaults.update(kwargs)
        return super().formfield(**defaults)


for _lookup_cls in MONEY_LOOKUPS:
    MoneyField.register_lookup(_lookup_cls)
