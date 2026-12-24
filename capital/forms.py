import re
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from capital.models import Asset, Holding
from capital.quotes import QuoteError, QuoteForeign, QuoteMissing, get_quote
from daystats.models import alphabetical


SYMBOL = re.compile(r'[A-Z0-9.^=-]+')


def check_digits(value):
    # SQLite keeps a number as a float, and the sixteenth digit gets lost
    if len(value.normalize().as_tuple().digits) > 15:
        raise ValidationError('Не больше 15 цифр')


class AmountField(forms.DecimalField):
    """A number as people type it: «1 500 000,5» as well as «1500000.5»."""

    default_validators = [check_digits]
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
        return get_quote(symbol)
    except QuoteMissing:
        raise ValidationError('Yahoo Finance не знает такого кода')
    except QuoteForeign as error:
        raise ValidationError(
            f'Цена у этого кода в {error}, а нужна в долларах'
        )
    except QuoteError:
        raise ValidationError('Yahoo Finance не отвечает, попробуйте позже')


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
        else:
            # tells a switch set by the user from an untouched one
            self.fields['volatile'].show_hidden_initial = True
            self.fields['show_reversed'].show_hidden_initial = True
        if self.instance.is_dollar:
            del self.fields['symbol']
            del self.fields['show_reversed']

    def clean_symbol(self):
        symbol = self.cleaned_data['symbol'].upper()
        # a new name alone does not need Yahoo Finance
        if symbol != self.instance.symbol:
            self.quote = check_symbol(symbol, self.instance.user)
        return symbol

    def clean(self):
        # the page suggests the same, but may be sent before it knows
        if not self.instance.pk and 'symbol' in self.cleaned_data:
            for name, value in self.quote.switches.items():
                if name not in self.changed_data:
                    self.cleaned_data[name] = value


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
        # a plain list shared by all the rows, and not a query for each
        self.fields['asset'] = forms.TypedChoiceField(
            choices=[('', 'Валюта')] + [
                (asset.pk, asset.name) for asset in assets
            ],
            coerce={str(asset.pk): asset for asset in assets}.get,
            label='Валюта',
        )
        # the rows have no visible labels
        for field in self.fields.values():
            field.widget.attrs['aria-label'] = field.label
        self.fields['place'].widget.attrs['placeholder'] = 'Место'
        self.fields['amount'].widget.attrs['placeholder'] = 'Сумма'

    def has_changed(self):
        # every row has some kind, so a kind alone is still a blank row
        return any(name != 'kind' for name in self.changed_data)


class BaseHoldingFormSet(forms.BaseFormSet):
    """The places of a record. The rows are not tied to the saved ones: the
    form lists all the places, and a save replaces them."""

    def initial_form_count(self):
        # any row may be cleared, a copied one too
        return 0

    def rows(self):
        """The rows to show: without the ones removed or left blank."""
        return [form for form in self.forms
                if not self.is_bound or form.has_changed()]

    def filled(self):
        return [form.cleaned_data for form in self.forms
                if getattr(form, 'cleaned_data', None)]

    def used_assets(self):
        return {row['asset'] for row in self.filled() if row.get('asset')}

    def clean(self):
        if not any(self.errors) and not self.filled():
            raise ValidationError('Добавьте хотя бы одно место')


HoldingFormSet = forms.formset_factory(
    HoldingForm,
    formset=BaseHoldingFormSet,
    extra=0,
)


class RatesForm(forms.Form):
    # a rate may hide while its asset is not used, and a hidden required
    # field would silently block the submit
    use_required_attribute = False

    def __init__(self, *args, assets, used, saved, previous, **kwargs):
        super().__init__(*args, **kwargs)
        self.assets = [asset for asset in assets if not asset.is_dollar]
        self.saved = saved
        self.previous = previous
        for asset in self.assets:
            if asset.pk in saved:
                self.initial[asset.rate_key] = asset.shown_rate(
                    saved[asset.pk],
                )
            self.fields[asset.rate_key] = AmountField(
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
                'field': self[asset.rate_key],
                'previous': asset.pk in self.previous
                and asset.shown_rate(self.previous[asset.pk]),
            }

    def stored_rate(self, asset):
        # an untouched rate stays as it is: one shown reversed is rounded, and
        # the way back would shift the total of an old record
        if asset.pk in self.saved and asset.rate_key not in self.changed_data:
            return self.saved[asset.pk]
        return asset.stored_rate(self.cleaned_data[asset.rate_key])
