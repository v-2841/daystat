import re
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet, inlineformset_factory

from capital.models import Asset, Holding, Snapshot
from capital.quotes import QuoteError, QuoteMissing, get_quote
from capital.totals import Totals
from daystats.forms import AlphabeticalIterator
from daystats.models import alphabetical


SYMBOL = re.compile(r'[A-Z0-9.^=-]+')


class AmountField(forms.DecimalField):
    """A number as people type it: «1 500 000,5» as well as «1500000.5»."""

    widget = forms.TextInput(attrs={
        'inputmode': 'decimal',
        'autocomplete': 'off',
    })

    def to_python(self, value):
        if isinstance(value, str):
            value = ''.join(value.split()).replace(',', '.')
        return super().to_python(value)

    def prepare_value(self, value):
        # the database pads the fraction with zeros
        if isinstance(value, Decimal):
            return f'{value.normalize():f}'.replace('.', ',')
        return value


def check_symbol(symbol, user):
    """The quote of a new asset, or a ValidationError telling what is wrong."""
    if not SYMBOL.fullmatch(symbol):
        raise ValidationError('Выберите вариант из подсказок '
                              'или введите код Yahoo Finance')
    if Asset.objects.filter(user=user, symbol=symbol).exists():
        raise ValidationError('Такой код уже добавлен')
    try:
        quote = get_quote(symbol)
    except QuoteMissing:
        raise ValidationError('Yahoo Finance не знает такого кода')
    except QuoteError:
        raise ValidationError('Yahoo Finance не отвечает, попробуйте позже')
    if not quote.is_dollar_pair:
        raise ValidationError(
            f'Цена у этого кода в {quote.currency}, а нужна в долларах'
        )
    return quote


class AssetForm(forms.ModelForm):
    class Meta:
        model = Asset
        fields = ['symbol', 'name', 'volatile', 'show_reversed']
        labels = {'symbol': 'Валюта или актив'}
        widgets = {
            # the hints are in capital-assets.js
            'symbol': forms.TextInput(attrs={
                'placeholder': 'Начните вводить название',
                'autocapitalize': 'off',
                'autocomplete': 'off',
                'spellcheck': 'false',
                'role': 'combobox',
                'aria-autocomplete': 'list',
                'aria-controls': 'asset-options',
                'aria-expanded': 'false',
            }),
            'name': forms.TextInput(attrs={
                'placeholder': 'Например, фунт',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['symbol'].label = 'Код Yahoo Finance'
        if self.instance.is_dollar:
            del self.fields['symbol']
            del self.fields['show_reversed']

    def clean_symbol(self):
        symbol = self.cleaned_data['symbol'].upper()
        asset = self.instance
        # a new name alone does not need Yahoo Finance
        if asset.pk and symbol == asset.symbol:
            return symbol
        quote = check_symbol(symbol, asset.user)
        if (asset.pk and quote.inverted != asset.inverted
                and asset.rates.exists()):
            # the saved rates would mean the opposite
            raise ValidationError(
                'У этого кода курс считается в другую сторону, чем в записях'
            )
        asset.inverted = quote.inverted
        return symbol


class HoldingForm(forms.ModelForm):
    amount = AmountField(
        max_digits=20,
        decimal_places=8,
        min_value=0,
        label='Сумма',
    )

    class Meta:
        model = Holding
        fields = ['place', 'kind', 'amount', 'asset']

    def __init__(self, *args, assets, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['kind'].choices = sorted(
            Holding.Kind.choices,
            key=lambda choice: alphabetical(choice[1]),
        )
        # set before the queryset, which hands the choices to the widget
        self.fields['asset'].iterator = AlphabeticalIterator
        self.fields['asset'].queryset = assets
        self.fields['asset'].empty_label = 'Валюта'
        # the rows have no visible labels
        for field in self.fields.values():
            field.widget.attrs['aria-label'] = field.label
        self.fields['place'].widget.attrs['placeholder'] = 'Место'
        self.fields['amount'].widget.attrs['placeholder'] = 'Сумма'


class BaseHoldingFormSet(BaseInlineFormSet):
    def get_queryset(self):
        # the rows go as on the page of the record; a form sent back with
        # errors keeps them as they were on the screen
        if not hasattr(self, '_queryset'):
            self._queryset = (
                Totals(self.instance).holdings if self.instance.pk else []
            )
        return self._queryset

    def used_assets(self):
        return {
            form.cleaned_data['asset'] for form in self.forms
            if form.cleaned_data.get('asset')
            and not form.cleaned_data.get('DELETE')
        }

    def clean(self):
        super().clean()
        if not any(self.errors) and not self.used_assets():
            raise ValidationError('Добавьте хотя бы одно место')


HoldingFormSet = inlineformset_factory(
    Snapshot,
    Holding,
    form=HoldingForm,
    formset=BaseHoldingFormSet,
    extra=0,
)


class RatesForm(forms.Form):
    # a rate may hide while its asset is not used, and a hidden required
    # field would silently block the submit
    use_required_attribute = False

    def __init__(self, *args, assets, used, saved, previous, **kwargs):
        super().__init__(*args, **kwargs)
        self.assets = sorted(
            (asset for asset in assets if not asset.is_dollar),
            key=lambda asset: alphabetical(asset.name),
        )
        self.saved = saved
        self.previous = previous
        for asset in self.assets:
            if asset.pk in saved:
                self.initial[str(asset.pk)] = asset.shown_rate(saved[asset.pk])
            self.fields[str(asset.pk)] = AmountField(
                max_digits=24,
                decimal_places=12,
                # reversed, it still has to fit into the database
                min_value=Decimal('1e-11'),
                required=asset in used,
                label=asset.name,
            )

    def rows(self):
        for asset in self.assets:
            yield {
                'asset': asset,
                'field': self[str(asset.pk)],
                'previous': asset.pk in self.previous
                and asset.shown_rate(self.previous[asset.pk]),
            }

    def stored_rate(self, asset):
        # an untouched rate stays as it is: one shown reversed is rounded, and
        # the way back would shift the total of an old record
        name = str(asset.pk)
        if asset.pk in self.saved and name not in self.changed_data:
            return self.saved[asset.pk]
        return asset.stored_rate(self.cleaned_data[name])

    def values(self, used):
        """The rates of the used assets to store: [(asset, value), …]."""
        return [
            (asset, self.stored_rate(asset))
            for asset in self.assets if asset in used
        ]
