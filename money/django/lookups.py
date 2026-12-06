from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django.core.exceptions import EmptyResultSet
from django.db.models.expressions import Col
from django.db.models.lookups import (
    Exact,
    GreaterThan,
    GreaterThanOrEqual,
    In,
    LessThan,
    LessThanOrEqual,
    Range,
)

from money import Money
from money.exceptions import CurrencyMismatch

if TYPE_CHECKING:
    from django.db.backends.base.base import BaseDatabaseWrapper
    from django.db.models.sql.compiler import SQLCompiler, _AsSqlType


def _get_currency_col(lhs: Any) -> Col | None:
    if isinstance(lhs, Col):
        currency_field = getattr(lhs.field, "currency_field", None)
        if currency_field is not None:
            return Col(lhs.alias, currency_field)
    return None


class _MoneyComparisonLookupMixin:
    _money_currency: str | None = None

    def get_prep_lookup(self) -> Any:
        self._money_currency = None
        rhs = getattr(self, "rhs", None)
        if isinstance(rhs, Money):
            self._money_currency = rhs.currency.code
        return super().get_prep_lookup()  # type: ignore[misc]

    def as_sql(self, compiler: SQLCompiler, connection: BaseDatabaseWrapper) -> _AsSqlType:
        sql, params = super().as_sql(compiler, connection)  # type: ignore[misc]
        if self._money_currency is None:
            return sql, tuple(params)

        lhs = getattr(self, "lhs", None)
        curr_col = _get_currency_col(lhs)
        if curr_col is None:
            raise ValueError(f"Cannot perform currency-aware lookup on non-column expression {lhs!r}.")

        curr_sql, curr_params = curr_col.as_sql(compiler, connection)
        return f"({sql} AND {curr_sql} = %s)", (*params, *curr_params, self._money_currency)


class MoneyExact(_MoneyComparisonLookupMixin, Exact):
    """Exact lookup matching both amount and currency when given a Money instance."""

    lookup_name = "exact"


class MoneyGreaterThan(_MoneyComparisonLookupMixin, GreaterThan):
    """Greater-than lookup matching currency when given a Money instance."""

    lookup_name = "gt"


class MoneyGreaterThanOrEqual(_MoneyComparisonLookupMixin, GreaterThanOrEqual):
    """Greater-than-or-equal lookup matching currency when given a Money instance."""

    lookup_name = "gte"


class MoneyLessThan(_MoneyComparisonLookupMixin, LessThan):
    """Less-than lookup matching currency when given a Money instance."""

    lookup_name = "lt"


class MoneyLessThanOrEqual(_MoneyComparisonLookupMixin, LessThanOrEqual):
    """Less-than-or-equal lookup matching currency when given a Money instance."""

    lookup_name = "lte"


class MoneyIn(In):
    """IN lookup grouping Money values by currency."""

    lookup_name = "in"
    _money_groups: dict[str, list[Decimal]] | None = None

    def get_prep_lookup(self) -> Any:
        self._money_groups = None
        if hasattr(self.rhs, "resolve_expression"):
            return super().get_prep_lookup()

        rhs_list = list(self.rhs)
        if any(isinstance(value, Money) for value in rhs_list):
            non_null = [value for value in rhs_list if value is not None]
            if not non_null:
                raise EmptyResultSet
            if not all(isinstance(value, Money) for value in non_null):
                raise TypeError("Cannot mix Money and non-Money values in __in lookup.")

            groups: dict[str, list[Decimal]] = {}
            for money_val in non_null:
                code = money_val.currency.code
                amounts = groups.setdefault(code, [])
                if money_val.amount not in amounts:
                    amounts.append(money_val.amount)
            self._money_groups = groups
            self.rhs = [value.amount for value in non_null]

        return super().get_prep_lookup()

    def as_sql(self, compiler: SQLCompiler, connection: BaseDatabaseWrapper) -> _AsSqlType:
        if self._money_groups is None:
            sql, params = super().as_sql(compiler, connection)
            return sql, tuple(params)

        curr_col = _get_currency_col(self.lhs)
        if curr_col is None:
            raise ValueError(f"Cannot perform currency-aware __in lookup on non-column expression {self.lhs!r}.")

        lhs_sql, lhs_params = self.process_lhs(compiler, connection)
        curr_sql, curr_params = curr_col.as_sql(compiler, connection)
        output_field = self.lhs.output_field

        clauses: list[str] = []
        all_params: list[Any] = []
        for curr_code, amounts in self._money_groups.items():
            placeholders = ", ".join(["%s"] * len(amounts))
            prepped_amounts = [output_field.get_db_prep_value(amt, connection, prepared=True) for amt in amounts]
            clauses.append(f"({curr_sql} = %s AND {lhs_sql} IN ({placeholders}))")
            all_params.extend(curr_params)
            all_params.append(curr_code)
            all_params.extend(lhs_params)
            all_params.extend(prepped_amounts)

        combined_sql = clauses[0] if len(clauses) == 1 else f"({' OR '.join(clauses)})"
        return combined_sql, tuple(all_params)


class MoneyRange(Range):
    """RANGE (BETWEEN) lookup enforcing matching Money currencies."""

    lookup_name = "range"
    _money_currency: str | None = None

    def get_prep_lookup(self) -> Any:
        self._money_currency = None
        if not hasattr(self.rhs, "resolve_expression") and isinstance(self.rhs, Iterable):
            rhs_list = list(self.rhs)
            if any(isinstance(value, Money) for value in rhs_list):
                if len(rhs_list) != 2:
                    raise ValueError("__range lookup requires exactly two bounds.")
                low, high = rhs_list
                if not isinstance(low, Money) or not isinstance(high, Money):
                    raise TypeError("Cannot mix Money and non-Money bounds in __range lookup.")
                if low.currency != high.currency:
                    raise CurrencyMismatch(low.currency, high.currency, "range")
                self._money_currency = low.currency.code
                self.rhs = (low.amount, high.amount)
            else:
                self.rhs = rhs_list
        return super().get_prep_lookup()

    def as_sql(self, compiler: SQLCompiler, connection: BaseDatabaseWrapper) -> _AsSqlType:
        sql, params = super().as_sql(compiler, connection)
        if self._money_currency is None:
            return sql, tuple(params)

        curr_col = _get_currency_col(self.lhs)
        if curr_col is None:
            raise ValueError(f"Cannot perform currency-aware __range lookup on non-column expression {self.lhs!r}.")

        curr_sql, curr_params = curr_col.as_sql(compiler, connection)
        return f"({sql} AND {curr_sql} = %s)", (*params, *curr_params, self._money_currency)


MONEY_LOOKUPS = (
    MoneyExact,
    MoneyGreaterThan,
    MoneyGreaterThanOrEqual,
    MoneyLessThan,
    MoneyLessThanOrEqual,
    MoneyIn,
    MoneyRange,
)
