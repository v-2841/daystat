import datetime
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from core.context_processors.year import year
from core.templatetags.ui import money, quantity, short_date, usd, usd_change
from core.testing import SiteTestCase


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
