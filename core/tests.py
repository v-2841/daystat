import datetime
from decimal import Decimal
from unittest import mock

from django.contrib import admin
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from capital.models import Asset, Holding, Snapshot
from core.context_processors.year import year
from core.templatetags.ui import money, quantity, short_date, usd, usd_change
from core.testing import SiteTestCase
from daystats.models import Daystat, Expense, ExpenseCategory


THIN_SPACE = '\u202f'


class FilterTests(SimpleTestCase):
    def test_dollars(self):
        for value, expected in (
            ('1234567.4', f'$1{THIN_SPACE}234{THIN_SPACE}567'),
            ('0.5', '$1'),
            ('-300', '−$300'),
            ('-0.4', '$0'),
        ):
            with self.subTest(value):
                self.assertEqual(usd(Decimal(value)), expected)

    def test_change_always_has_a_sign(self):
        self.assertEqual(usd_change(Decimal(250)), '+$250')
        self.assertEqual(usd_change(Decimal(-250)), '−$250')
        self.assertEqual(usd_change(Decimal(0)), '$0')

    def test_quantity_drops_padding_zeros(self):
        self.assertEqual(quantity(Decimal('0.05000000')), '0,05')
        self.assertEqual(
            quantity(Decimal('1500000.00')),
            f'1{THIN_SPACE}500{THIN_SPACE}000',
        )

    def test_money(self):
        self.assertEqual(money(102700), '102&#8239;700')

    def test_short_date(self):
        self.assertEqual(short_date(datetime.date(2026, 5, 17)), '17 мая')


class YearTests(SimpleTestCase):
    def test_new_year_comes_by_local_time(self):
        # 1 January, half past midnight in Yerevan, is still 2026 in UTC
        moment = datetime.datetime(2026, 12, 31, 20, 30, tzinfo=datetime.UTC)
        with mock.patch.object(timezone, 'now', return_value=moment):
            self.assertEqual(year(None), {'year': 2027})


class NavigationTests(SiteTestCase):
    def active(self, url):
        items = self.assertOpens(url).context['nav_items']
        return [item['label'] for item in items if item['active']]

    def test_sections_are_highlighted(self):
        for url, label in (
            ('/', 'Главная'),
            ('/day/', 'Дневник'),
            ('/calendar/', 'Календарь'),
            ('/analytics/', 'Аналитика'),
            ('/expenses/months/', 'Финансы'),
            ('/capital/', 'Финансы'),
        ):
            with self.subTest(url):
                self.assertEqual(self.active(url), [label])


class AdminTests(SiteTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.user.is_staff = cls.user.is_superuser = True
        cls.user.save()
        today = timezone.localdate()
        # a filter by a relation is hidden until there is something to choose
        for user in (cls.user, cls.other):
            Daystat.objects.create(user=user, date=today, weight=60)
            category = ExpenseCategory.objects.create(user=user, name='Еда')
            Expense.objects.create(user=user, value=1, category=category)
            asset = Asset.objects.create(user=user, symbol='USD', name='А')
            snapshot = Snapshot.objects.create(user=user, date=today)
            Holding.objects.create(snapshot=snapshot, place='А', asset=asset,
                                   amount=1)

    def test_every_filter_opens(self):
        for model, model_admin in admin.site._registry.items():
            url = reverse(f'admin:{model._meta.app_label}_'
                          f'{model._meta.model_name}_changelist')
            page = self.assertOpens(url).context['cl']
            for spec in page.filter_specs:
                for choice in spec.choices(page):
                    with self.subTest(model=model, filter=spec.title,
                                      choice=choice['display']):
                        self.assertOpens(url + choice['query_string'])

    def test_records_are_filtered(self):
        for query, count in (
            ('', 2),
            (f'?user__id__exact={self.user.pk}', 1),
            ('?holdings__kind__exact=bank', 2),
            ('?holdings__kind__exact=cash', 0),
        ):
            with self.subTest(query):
                page = self.assertOpens(f'/admin/capital/snapshot/{query}')
                self.assertEqual(page.context['cl'].result_count, count)

    def test_capital_is_only_shown(self):
        snapshot = Snapshot.objects.first()
        for page in ('snapshot', 'asset'):
            self.assertEqual(
                self.client.get(f'/admin/capital/{page}/add/').status_code,
                403,
            )
        url = f'/admin/capital/snapshot/{snapshot.pk}/change/'
        self.assertNotContains(self.assertOpens(url), 'name="_save"')

    def test_owners_do_not_mix(self):
        foreign = ExpenseCategory.objects.get(user=self.other)
        response = self.client.post('/admin/daystats/expense/add/', {
            'user': self.user.pk, 'value': 1234, 'category': foreign.pk,
            'created_at_0': '24.12.2026', 'created_at_1': '10:00',
        })
        self.assertContains(response, 'категория другого пользователя')
