import re
from decimal import Context, Decimal

from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone


User = get_user_model()

# the one asset without a Yahoo Finance quote: everything is counted in it
DOLLAR = 'USD'


class Asset(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='assets',
        verbose_name='Пользователь',
    )
    symbol = models.CharField(
        max_length=32,
        verbose_name='Код Yahoo Finance',
    )
    name = models.CharField(
        max_length=64,
        verbose_name='Название',
    )
    volatile = models.BooleanField(
        default=False,
        verbose_name='Волатильный',
    )
    # only a matter of display: a stored rate is always dollars for a unit,
    # but «357 AMD за $1» says more than «0,0028 $ за 1 AMD»
    show_reversed = models.BooleanField(
        default=False,
        verbose_name='Показывать курс наоборот',
    )

    class Meta:
        ordering = ['id']
        verbose_name = 'Валюта или актив'
        verbose_name_plural = 'Валюты и активы'
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'symbol'],
                name='One user can only have one asset with a symbol',
            )
        ]

    def __str__(self):
        return self.name

    @property
    def is_dollar(self):
        return self.symbol == DOLLAR

    @property
    def code(self):
        """The short code next to an amount: «RUBUSD=X» is «RUB»."""
        if self.symbol.endswith('=X'):
            pair = self.symbol.removesuffix('=X')
            return pair.removeprefix('USD').removesuffix('USD')
        # «POL28321-USD»: the number only tells coins with one ticker apart
        return re.sub(r'(\d{4,})?-USD$', '', self.symbol)

    @property
    def rate_unit(self):
        if self.show_reversed:
            return f'{self.code} за $1'
        return f'$ за 1 {self.code}'

    @property
    def rate_key(self):
        """What a number on a page means. A page left open while the symbol
        or the unit was changed has no field with the new key, so its number
        is never read in the wrong unit."""
        return f'usd/{self.symbol}' if self.show_reversed else self.symbol

    def shown_rate(self, value):
        """A stored rate as the pages show it."""
        if not self.show_reversed:
            return value
        # a digit less than a quote has: the last one is noise after a division
        return Context(prec=6).divide(Decimal(1), value)

    def stored_rate(self, shown):
        """The way back: a rate typed on a page as it is stored."""
        return 1 / shown if self.show_reversed else shown


class Snapshot(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='snapshots',
        verbose_name='Пользователь',
    )
    date = models.DateField(
        default=timezone.localdate,
        verbose_name='Дата',
    )
    saved_at = models.DateTimeField(
        auto_now=True,
        verbose_name='Сохранено',
    )

    class Meta:
        ordering = ['-date', 'user']
        verbose_name = 'Запись капитала'
        verbose_name_plural = 'Записи капитала'
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'date'],
                name='One user can only have one snapshot per day',
            )
        ]

    def __str__(self):
        return f'{self.user} | {self.date.strftime("%d %B %Y г.")}'

    @property
    def version(self):
        """Changes with every save; empty while there is no record yet."""
        return self.saved_at.isoformat() if self.pk else ''


class Rate(models.Model):
    snapshot = models.ForeignKey(
        Snapshot,
        on_delete=models.CASCADE,
        related_name='rates',
        verbose_name='Запись',
    )
    asset = models.ForeignKey(
        Asset,
        on_delete=models.RESTRICT,
        related_name='rates',
        verbose_name='Валюта или актив',
    )
    # dollars for one unit of the asset
    value = models.DecimalField(
        max_digits=24,
        decimal_places=12,
        verbose_name='Курс',
    )

    class Meta:
        ordering = ['asset']
        verbose_name = 'Курс'
        verbose_name_plural = 'Курсы'
        constraints = [
            models.UniqueConstraint(
                fields=['snapshot', 'asset'],
                name='One snapshot can only have one rate per asset',
            ),
            models.CheckConstraint(
                condition=models.Q(value__gt=0),
                name='A rate is above zero',
                violation_error_message='Курс должен быть больше нуля',
            ),
        ]

    def __str__(self):
        return f'{self.asset}: {self.value.normalize():f}'

    @property
    def shown(self):
        return self.asset.shown_rate(self.value)


class Holding(models.Model):
    class Kind(models.TextChoices):
        CASH = 'cash', 'Наличные'
        BANK = 'bank', 'Банк'
        CRYPTO = 'crypto', 'Крипта'
        OTHER = 'other', 'Другое'
        LENT = 'lent', 'Мне должны'
        OWED = 'owed', 'Я должен'

    snapshot = models.ForeignKey(
        Snapshot,
        on_delete=models.CASCADE,
        related_name='holdings',
        verbose_name='Запись',
    )
    kind = models.CharField(
        max_length=8,
        choices=Kind.choices,
        default=Kind.BANK,
        verbose_name='Тип',
    )
    place = models.CharField(
        max_length=64,
        verbose_name='Место',
    )
    asset = models.ForeignKey(
        Asset,
        on_delete=models.RESTRICT,
        related_name='holdings',
        verbose_name='Валюта',
    )
    # never negative: a debt is told by its kind
    amount = models.DecimalField(
        max_digits=20,
        decimal_places=8,
        verbose_name='Сумма',
    )

    class Meta:
        ordering = ['id']
        verbose_name = 'Место хранения'
        verbose_name_plural = 'Места хранения'
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=0),
                name='An amount is never below zero',
                violation_error_message='Сумма не может быть меньше нуля',
            )
        ]

    def __str__(self):
        return f'{self.place}: {self.amount.normalize():f} {self.asset.code}'

    @property
    def signed_amount(self):
        return -self.amount if self.kind == self.Kind.OWED else self.amount
