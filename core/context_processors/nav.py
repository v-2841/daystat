from django.urls import reverse


NAV_ITEMS = (
    ('daystats:home', 'Главная', 'Главная', 'house'),
    ('daystats:day', 'Дневник', 'День', 'notebook'),
    ('daystats:calendar', 'Календарь', 'Календарь', 'calendar-dots'),
    ('daystats:analytics', 'Аналитика', 'Аналитика', 'chart-line-up'),
    ('daystats:expenses', 'Финансы', 'Финансы', 'wallet'),
)
# url names that should highlight a nav item they do not own
NAV_ALIASES = {
    'daystats:daystats': 'daystats:day',
    'daystats:expenses_weeks': 'daystats:expenses',
    'daystats:expenses_week': 'daystats:expenses',
    'daystats:expenses_months': 'daystats:expenses',
    'daystats:expenses_month': 'daystats:expenses',
    'daystats:expense_edit': 'daystats:expenses',
    'daystats:expense_categories': 'daystats:expenses',
    'daystats:expense_category_edit': 'daystats:expenses',
}


def nav(request):
    if not request.user.is_authenticated:
        return {'nav_items': []}

    match = request.resolver_match
    current = match.view_name if match else ''
    current = NAV_ALIASES.get(current, current)
    # the capital section is a tab of the finances
    if current.startswith('capital:'):
        current = 'daystats:expenses'

    items = [
        {
            'url': reverse(name),
            'label': label,
            'short': short,
            'icon': icon,
            'active': name == current,
        }
        for name, label, short, icon in NAV_ITEMS
    ]
    return {'nav_items': items}
