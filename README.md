# money-lib

[![GitHub Workflow Status](https://img.shields.io/github/actions/workflow/status/RuiPereiraDev/money-lib/test.yml?branch=main)](https://github.com/RuiPereiraDev/money-lib/actions)
[![PyPI - Version](https://img.shields.io/pypi/v/money-lib.svg)](https://pypi.org/project/money-lib/)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/money-lib.svg)](https://pypi.org/project/money-lib/)
[![PyPI - Downloads](https://img.shields.io/pypi/dm/money-lib)](https://pypi.org/project/money-lib/)
[![PyPI - License](https://img.shields.io/pypi/l/money-lib.svg)](https://pypi.org/project/money-lib/)

Python 3.12+ money library with exact decimal precision, currency exchange support, and Django 6.0+ integration.

## Requirements

- **Python**: 3.12+
- **Babel**: 2.16.0+
- **Django** *(optional)*: 6.0+

## Installation

Install the core library:

```bash
pip install money-lib
```

Or install with Django 6.0+ support:

```bash
pip install "money-lib[django]"
```

## Usage

### Currencies

A `Currency` object is immutable, hashable, ordered, and validated against the ISO 4217 3-letter format (`[A-Z]{3}`). It compares equal to both `Currency` objects and matching `str` codes.

```python
>>> from money import Currency
>>> usd = Currency('USD')
>>> usd
Currency('USD')
>>> usd.precision
2
>>> usd.display_name('pt_PT')
'dólar dos Estados Unidos'
>>> usd.symbol('pt_PT')
'US$'
>>> usd.is_known
True
```

Babel-backed helpers make it easy to list known ISO 4217 currencies or populate Django form choices:

```python
>>> len(Currency.all()) > 200
True
>>> ('USD', 'USD - US Dollar') in Currency.choices('en_US')
True
```

### Money

`Money` is an immutable value object pairing an exact `decimal.Decimal` amount with a `Currency`.
`float`, `bool`, `NaN`, and `Infinity` inputs are rejected to protect financial precision.

```python
>>> from decimal import Decimal
>>> from money import Money

>>> price = Money('6.835', 'USD')
>>> price.amount
Decimal('6.835')
>>> price.currency
Currency('USD')
>>> price.round()
Money(Decimal('6.84'), Currency('USD'))
```

Lossless splitting and proportional allocation guarantee zero rounding loss:

```python
>>> Money('10.00', 'USD').split(3)
[Money(Decimal('3.34'), Currency('USD')), Money(Decimal('3.33'), Currency('USD')), Money(Decimal('3.33'), Currency('USD'))]
>>> Money('10.00', 'USD').allocate([1, 2, 1])
[Money(Decimal('2.50'), Currency('USD')), Money(Decimal('5.00'), Currency('USD')), Money(Decimal('2.50'), Currency('USD'))]
```

Arithmetic and comparisons enforce dimensional safety and matching currencies (raising `CurrencyMismatch` on mismatched currencies):

```python
>>> Money('5.00', 'USD') + Money('2.50', 'USD')
Money(Decimal('7.50'), Currency('USD'))
>>> Money('5.00', 'USD') * 2
Money(Decimal('10.00'), Currency('USD'))
>>> Money('5.00', 'USD') / 2
Money(Decimal('2.50'), Currency('USD'))
>>> Money('10.00', 'USD') / Money('2.50', 'USD')
Decimal('4')
>>> sum([Money('1.00', 'USD'), Money('2.00', 'USD')])
Money(Decimal('3.00'), Currency('USD'))
```

`Money` supports locale-aware formatting via Babel:

```python
>>> m = Money('13.65', 'USD')
>>> m.format()
'$13.65'
>>> m.format('pt_PT')
'13,65 US$'
```

### Currency exchange

Currency conversion is explicit via `money.to(target)` using either a `ContextVar`-scoped `xrates.use(...)` block, a global default `xrates.backend`, or an explicit `backend=` argument.

```python
>>> from decimal import Decimal
>>> from money import Money, xrates
>>> from money.exchange import SimpleBackend

>>> backend = SimpleBackend(base='USD', rates={'EUR': Decimal('2'), 'GBP': Decimal('0.5')})
>>> with xrates.use(backend):
...     Money('10.00', 'USD').to('EUR')
...     Money('10.00', 'EUR').to('GBP')
Money(Decimal('20.00'), Currency('EUR'))
Money(Decimal('2.500'), Currency('GBP'))

>>> Money('10.00', 'USD').to('EUR', backend=backend)
Money(Decimal('20.00'), Currency('EUR'))
```

You can also configure a process-wide default backend with `xrates.backend = 'money.exchange.SimpleBackend'` or a custom subclass of `money.exchange.BaseBackend`.

## Django 6.0+ integration

`MoneyField` stores an amount column alongside a companion `CurrencyField` (`<name>_currency`, or custom `currency_field_name`).

```python
from django.db import models
from money import Money
from money.django import CurrencyField, MoneyField, MoneyManager


class Product(models.Model):
    price = MoneyField(max_digits=19, decimal_places=4, default=Money("10.00", "USD"))
    objects = MoneyManager()
```

### Currency-aware ORM lookups & updates

`MoneyField` registers currency-aware ORM lookups (`exact`, `gt`, `gte`, `lt`, `lte`, `in`, `range`) that work across `filter()`, `exclude()`, `Q()`, and related joins:

```python
# Create using Money or separate fields
Product.objects.create(price=Money("10.00", "USD"))
Product.objects.create(price="10.00", price_currency="EUR")

# Currency-aware filtering (matches only USD products > $4)
usd_products = Product.objects.filter(price__gt=Money("4.00", "USD"))

# Multi-currency __in and same-currency __range
selected = Product.objects.filter(price__in=[Money("10.00", "USD"), Money("10.00", "EUR")])
ranged = Product.objects.filter(price__range=(Money("5.00", "USD"), Money("15.00", "USD")))

# Bulk updates using MoneyManager (sync and async)
Product.objects.filter(price_currency="USD").update(price=Money("12.00", "EUR"))
await Product.objects.filter(price_currency="EUR").aupdate(price=Money("15.00", "GBP"))
```

`ModelForm` and Django Admin are supported out of the box — when `currency_choices` is omitted, `forms.MoneyField` and `forms.CurrencyField` default to Babel's ISO 4217 currency choices.

## Migrating from v3 to v4

- **Minimum runtime**: Python 3.12+ and Django 6.0+ (Babel 2.16.0+).
- **`Money` composition**: `Money` no longer subclasses `decimal.Decimal`. Access the underlying decimal via `.amount`.
- **Exact `.amount` & rounding**: `money.amount` returns the exact stored `Decimal` instead of silently rounding. `Money.set_rounding_mode()` was removed; use `money.round(ndigits=..., rounding=...)`, `money.allocate(...)`, or `money.split(...)`.
- **Strict inputs & math**: `float` and `bool` are rejected in `Money(...)` and arithmetic. Cross-currency arithmetic/comparisons raise `CurrencyMismatch` instead of implicitly converting; call `.to(currency)` explicitly. `Money / Money` returns `Decimal`, `Money + 4` / `Money * Money` raise `TypeError`, and `Money(8, 'USD') == 8` is `False`.
- **Exchange API**: `SimpleBackend.setrate()` was renamed to `set_rate()`. `xrates` drops `__getattr__`/`__setattr__` proxying in favor of typed `xrates.base`, `xrates.rate()`, `xrates.quotation()`, and `with xrates.use(backend):`.
- **Django integration**: `CurrencyField` now returns `Currency` objects (still equal to `str` codes). Re-generate or check migrations if upgrading custom fields.

## Credits

- Currency exchange support originally inspired by [carlospalol/money](https://github.com/carlospalol/money/blob/master/money/exchange.py).
- Multi-column Django model field pattern inspired by [miracle2k](https://blog.elsdoerfer.name/2008/01/08/fuzzydates-or-one-django-model-field-multiple-database-columns/).
- Currency data and formatting powered by [Babel](https://github.com/python-babel/babel).