from typing import TYPE_CHECKING

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from money import Currency, Money
from money.django import CurrencyField, MoneyField, MoneyManager


class Product(models.Model):
    name = models.CharField(max_length=100, default="item")
    price = MoneyField(max_digits=19, decimal_places=4, default=Money("10.0000", "USD"))
    discount_price = MoneyField(max_digits=19, decimal_places=4, null=True, blank=True)

    objects = MoneyManager()

    if TYPE_CHECKING:
        price_currency: CurrencyField
        discount_price_currency: CurrencyField

    def __str__(self) -> str:
        return f"{self.name}: {self.price}"


class ChoiceProduct(models.Model):
    price = MoneyField(
        max_digits=10,
        decimal_places=2,
        default_currency="USD",
        currency_choices=[("USD", "US Dollar"), ("EUR", "Euro")],
    )

    def __str__(self) -> str:
        return str(self.price)


class DbDefaultProduct(models.Model):
    price = MoneyField(max_digits=10, decimal_places=2, db_default=Money("5.00", "EUR"))

    def __str__(self) -> str:
        return str(self.price)


class CustomColumnProduct(models.Model):
    amount = MoneyField(max_digits=10, decimal_places=2, currency_field_name="curr", default_currency="GBP")

    if TYPE_CHECKING:
        curr: Currency

    def __str__(self) -> str:
        return str(self.amount)


class ExplicitCurrencyProduct(models.Model):
    price_currency = CurrencyField(default="USD", db_index=True)
    price = MoneyField(max_digits=10, decimal_places=2)

    def __str__(self) -> str:
        return str(self.price)


class ValidatedProduct(models.Model):
    price = MoneyField(
        max_digits=6,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(Money("100.00", "USD"))],
    )

    def __str__(self) -> str:
        return str(self.price)


class CurrencyOnlyItem(models.Model):
    currency = CurrencyField(default="USD")
    choice_currency = CurrencyField(choices=[("USD", "US Dollar"), ("EUR", "Euro")], null=True, blank=True)

    def __str__(self) -> str:
        return str(self.currency)


class AbstractPriced(models.Model):
    price = MoneyField(max_digits=10, decimal_places=2, db_default=Money("1.00", "USD"))

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return str(self.price)


class ConcretePriced(AbstractPriced):
    title = models.CharField(max_length=50)

    def __str__(self) -> str:
        return f"{self.title}: {self.price}"


class ParentPriced(models.Model):
    price = MoneyField(max_digits=10, decimal_places=2, default=Money("2.00", "USD"))

    def __str__(self) -> str:
        return str(self.price)


class ChildPriced(ParentPriced):
    extra = models.CharField(max_length=50)

    def __str__(self) -> str:
        return f"{self.extra}: {self.price}"


class ProxyProduct(Product):
    class Meta:
        proxy = True


class Order(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self) -> str:
        return f"{self.quantity}x {self.product}"
