from decimal import ROUND_HALF_UP, Decimal

from django import template
from django.templatetags.static import static
from django.utils.html import format_html
from django.utils.safestring import mark_safe


register = template.Library()

# genitive, as the chart axes abbreviate them: Django's own short names
# are nominative («17 май», «17 Март»)
SHORT_MONTHS = ('янв.', 'февр.', 'мар.', 'апр.', 'мая', 'июн.',
                'июл.', 'авг.', 'сент.', 'окт.', 'нояб.', 'дек.')


@register.simple_tag
def icon(name, classes='icon'):
    """Render a Phosphor duotone icon from the static SVG sprite."""
    return format_html(
        '<svg class="{}" aria-hidden="true" focusable="false">'
        '<use href="{}#ph-{}"></use></svg>',
        classes,
        static('img/sprite.svg'),
        name,
    )


@register.filter
def field_class(field, css):
    """Add CSS classes to a form field widget, keeping existing attrs."""
    attrs = dict(field.field.widget.attrs)
    existing = attrs.pop('class', '')
    attrs['class'] = f'{existing} {css}'.strip()
    widget = field.as_widget(attrs=attrs)
    if field.field.show_hidden_initial:
        widget += field.as_hidden(only_initial=True)
    return widget


@register.filter
def short_date(value):
    """A date as «17 окт.», short enough for a button on a phone."""
    return f'{value.day} {SHORT_MONTHS[value.month - 1]}'


@register.filter
def money(value):
    """Format an integer amount with thin non-breaking space separators."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return value
    return mark_safe(f'{value:,}'.replace(',', '&#8239;'))


def group_digits(number):
    return number.replace(',', '\u202f').replace('.', ',')


def whole(value):
    """Rounds a half up, as the scripts do: round() makes 0.5 a zero."""
    return int(value.quantize(Decimal(1), ROUND_HALF_UP))


@register.filter
def usd(value):
    """Whole dollars: «$12 345», «−$300»."""
    value = whole(value)
    sign = '−' if value < 0 else ''
    return f'{sign}${group_digits(f"{abs(value):,}")}'


@register.filter
def usd_change(value):
    """Whole dollars with the sign always shown: «+$1 250»."""
    return f'+{usd(value)}' if whole(value) > 0 else usd(value)


@register.filter
def quantity(value):
    """A decimal without padding zeros: «1 500 000», «0,05»."""
    return group_digits(f'{value.normalize():,f}')
