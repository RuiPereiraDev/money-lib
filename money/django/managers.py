from typing import TYPE_CHECKING, Any

from asgiref.sync import sync_to_async
from django.core.exceptions import FieldDoesNotExist
from django.db import models

from money import Currency, Money
from money.django.fields import MoneyField

if TYPE_CHECKING:
    _QuerySetBase = models.QuerySet
    _ManagerBase = models.Manager
else:

    class _GenericAliasBase:
        def __init__(self, base: type[Any]) -> None:
            self._base = base

        def __getitem__(self, item: Any) -> "_GenericAliasBase":
            return self

        def __mro_entries__(self, bases: tuple[type[Any], ...]) -> tuple[type[Any], ...]:
            return (self._base,)

    _QuerySetBase = _GenericAliasBase(models.QuerySet)
    _ManagerBase = _GenericAliasBase(models.Manager)


class MoneyQuerySet[ModelT: models.Model](_QuerySetBase[ModelT]):
    """QuerySet expanding MoneyField assignments in update() and aupdate()."""

    def _expand_money_kwargs(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        expanded: dict[str, Any] = {}
        currency_updates: dict[str, Any] = {}

        for field_name, value in kwargs.items():
            try:
                field = self.model._meta.get_field(field_name)
            except FieldDoesNotExist:
                expanded[field_name] = value
                continue

            if isinstance(field, MoneyField):
                currency_name = (
                    field.currency_field.name if field.currency_field is not None else f"{field.name}_currency"
                )
                if isinstance(value, Money):
                    if currency_name in kwargs:
                        explicit = kwargs[currency_name]
                        if explicit is None or Currency(explicit) != value.currency:
                            raise ValueError(
                                f"Conflicting currency values for '{field_name}' and '{currency_name}' in update()."
                            )
                    expanded[field_name] = value.amount
                    currency_updates[currency_name] = value.currency.code
                elif value is None and field.null:
                    if currency_name in kwargs and kwargs[currency_name] is not None:
                        raise ValueError(
                            f"Conflicting currency value '{kwargs[currency_name]!r}' for nullable '{field_name}'=None."
                        )
                    expanded[field_name] = None
                    currency_updates[currency_name] = None
                else:
                    expanded[field_name] = value
            else:
                expanded[field_name] = value

        expanded.update(currency_updates)
        return expanded

    def update(self, **kwargs: Any) -> int:
        return super().update(**self._expand_money_kwargs(kwargs))

    async def aupdate(self, **kwargs: Any) -> int:
        return await sync_to_async(self.update)(**kwargs)


class MoneyManager[ModelT: models.Model](_ManagerBase[ModelT]):
    """Model Manager providing MoneyQuerySet for currency-aware update() and aupdate()."""

    def get_queryset(self) -> MoneyQuerySet[ModelT]:
        return MoneyQuerySet(self.model, using=self._db)
