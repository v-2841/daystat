import datetime
import sys
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import Client, SimpleTestCase
from django.utils import timezone

from capital.catalog import CATALOG
from capital.forms import SYMBOL
from capital.models import Asset, Holding, Rate, Snapshot
from capital.quotes import (Quote, QuoteError, QuoteMissing, find_assets,
                            get_quote)
from capital.totals import Totals
from core.testing import SiteTestCase


NEW = '/capital/records/new/'
DAY = datetime.timedelta(days=1)


def quote(price, name, currency='USD', kind='CURRENCY'):
    return Quote(Decimal(price), datetime.date(2026, 12, 24), currency, kind,
                 name)


# what Yahoo Finance answers in the tests: they never go online
QUOTES = {
    'EURUSD=X': quote('1.1', 'EUR/USD'),
    'USDRUB=X': quote('80', 'USD/RUB', 'RUB'),
    'AMDUSD=X': quote('0.0025', 'AMD/USD'),
    'EURRUB=X': quote('90', 'EUR/RUB', 'RUB'),
    'BTC-USD': quote('50000', 'Bitcoin USD', kind='CRYPTOCURRENCY'),
}


def fake_quote(symbol):
    if symbol == 'DOWN':
        raise QuoteError(symbol)
    if symbol not in QUOTES:
        raise QuoteMissing(symbol)
    return QUOTES[symbol]


class CapitalTestCase(SiteTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.usd, cls.rub, cls.amd, cls.btc = [
            Asset.objects.create(user=cls.user, symbol=symbol, name=name,
                                 **flags)
            for symbol, name, flags in (
                ('USD', 'Доллар', {}),
                ('USDRUB=X', 'Рубль', {'inverted': True}),
                ('AMDUSD=X', 'Драм', {'show_reversed': True}),
                ('BTC-USD', 'Биткоин', {'volatile': True}),
            )
        ]

    def setUp(self):
        super().setUp()
        for target in ('capital.quotes.get_quote', 'capital.forms.get_quote'):
            patcher = mock.patch(target, side_effect=fake_quote)
            patcher.start()
            self.addCleanup(patcher.stop)

    def record(self, date, holdings, rates=()):
        """A saved record: holdings are (kind, place, asset, amount)."""
        snapshot = Snapshot.objects.create(user=self.user, date=date)
        for asset, value in rates:
            Rate.objects.create(snapshot=snapshot, asset=asset,
                                value=Decimal(value))
        for kind, place, asset, amount in holdings:
            Holding.objects.create(snapshot=snapshot, kind=kind, place=place,
                                   asset=asset, amount=Decimal(amount))
        return snapshot

    def send(self, url, rows, rates=(), stored=(), **extra):
        """Posts the form; the first rows are the stored holdings."""
        data = {
            'holdings-TOTAL_FORMS': len(rows),
            'holdings-INITIAL_FORMS': len(stored),
            **{str(asset.pk): value for asset, value in rates},
            **extra,
        }
        for index, (kind, place, asset, amount) in enumerate(rows):
            data.update({
                f'holdings-{index}-kind': kind,
                f'holdings-{index}-place': place,
                f'holdings-{index}-asset': asset.pk if asset else '',
                f'holdings-{index}-amount': amount,
            })
        for index, holding in enumerate(stored):
            data[f'holdings-{index}-id'] = holding.pk
        return self.client.post(url, data)


class TotalsTests(CapitalTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def test_total(self):
        totals = Totals(self.record(self.today, [
            ('cash', 'Сейф', self.usd, 1000),
            ('bank', 'Сбер', self.rub, 800000),
            ('crypto', 'Кошелёк', self.btc, '0.1'),
            ('lent', 'Друг', self.usd, 500),
            ('owed', 'Кредитка', self.rub, 40000),
        ], [(self.rub, 80), (self.btc, 50000)]))
        self.assertEqual((totals.total, totals.volatile, totals.stable),
                         (16000, 5000, 11000))
        self.assertEqual(
            [(group['name'], group['total']) for group in totals.groups],
            [('Банк', 10000), ('Крипта', 5000), ('Мне должны', 500),
             ('Наличные', 1000), ('Я должен', -500)],
        )

    def test_order_is_by_place_and_then_by_sum(self):
        totals = Totals(self.record(self.today, [
            ('bank', 'Тинькофф', self.usd, 1),
            ('bank', 'сбер', self.usd, 10),
            ('bank', 'Сбер', self.rub, 8000),
            ('bank', 'Ёж', self.usd, 5),
        ], [(self.rub, 80)]))
        self.assertEqual([holding.dollars for holding in totals.holdings],
                         [5, 100, 10, 1])

    def test_change_is_split_into_rates_and_money(self):
        before = Totals(self.record(self.today - DAY, [
            ('bank', 'Сбер', self.rub, 8000),
            ('crypto', 'Кошелёк', self.btc, 1),
        ], [(self.rub, 80), (self.btc, 50000)]))
        # the rouble falls, the bitcoin is sold, a thousand comes in
        after = Totals(self.record(self.today, [
            ('bank', 'Сбер', self.rub, 8000),
            ('cash', 'Сейф', self.usd, 51000),
        ], [(self.rub, 100)]))
        change = after.change_since(before)
        self.assertEqual(
            (change['total'], change['by_rates'], change['by_money']),
            (980, -20, 1000),
        )

    def test_records_without_a_common_currency(self):
        self.record(self.today - DAY, [('bank', 'А', self.rub, 80)],
                    [(self.rub, 80)])
        self.record(self.today, [('cash', 'Б', self.usd, 5)])
        change = self.assertOpens('/capital/').context['change']
        self.assertEqual((change['by_rates'], change['by_money']), (0, 4))


class RecordTests(CapitalTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.rows = [
            ('bank', 'Сбер', self.rub, '800 000,00'),
            ('cash', 'Сейф', self.usd, '1000'),
        ]

    def total(self):
        return Totals(Snapshot.objects.get(user=self.user)).total

    def test_new_record(self):
        # an empty row is simply left out
        rows = [*self.rows, ('bank', '', None, '')]
        response = self.send(NEW, rows, [(self.rub, '80')])
        self.assertRedirects(response, '/capital/?saved=1')
        snapshot = Snapshot.objects.get(user=self.user)
        self.assertEqual((snapshot.date, snapshot.holdings.count()),
                         (self.today, 2))
        self.assertEqual(self.total(), 11000)

    def test_new_record_copies_places_but_not_rates(self):
        self.record(self.today - DAY, [('bank', 'Сбер', self.rub, 500)],
                    [(self.rub, 75)])
        response = self.assertOpens(NEW)
        form = response.context['holdings'].forms[0]
        self.assertEqual((form['place'].value(), form['amount'].value()),
                         ('Сбер', '500'))
        self.assertIsNone(response.context['rates'][str(self.rub.pk)].value())
        self.assertContains(response, 'В прошлый раз 75')
        # saved as it is, the copy is not taken for an untouched form
        self.send(NEW, [('bank', 'Сбер', self.rub, '500')], [(self.rub, '80')])
        self.assertEqual(Holding.objects.count(), 2)

    def test_mistakes_save_nothing(self):
        for name, rows, rates in (
            ('no rate', self.rows, []),
            ('zero rate', self.rows, [(self.rub, '0')]),
            ('no place', [('bank', '', self.usd, '5')], []),
            ('negative', [('bank', 'А', self.usd, '-5')], []),
            ('letters', [('bank', 'А', self.usd, 'пять')], []),
            ('nothing', [('bank', '', None, '')], []),
        ):
            with self.subTest(name):
                response = self.send(NEW, rows, rates)
                self.assertEqual(response.status_code, 200)
        self.assertFalse(Snapshot.objects.exists())

    def test_form_sent_again_replaces_the_record_of_the_day(self):
        self.send(NEW, self.rows, [(self.rub, '80')])
        first = Snapshot.objects.get(user=self.user)
        self.assertRedirects(self.client.get(NEW),
                             f'/capital/records/{first.pk}/edit/')
        # with a mistake the saved record stays
        self.send(NEW, [('bank', '', self.usd, '5')])
        self.assertEqual(self.total(), 11000)
        self.send(NEW, [('cash', 'Сейф', self.usd, '2000')])
        self.assertEqual(self.total(), 2000)

    def test_form_left_open_past_midnight_keeps_its_day(self):
        yesterday = self.today - DAY
        self.send(NEW, self.rows, [(self.rub, '80')], date=yesterday)
        self.assertEqual(Snapshot.objects.get().date, yesterday)
        # a date that has not come yet is not taken
        self.send(NEW, self.rows, [(self.rub, '80')], date=self.today + DAY)
        self.assertEqual(Snapshot.objects.first().date, self.today)

    def test_edit(self):
        date = datetime.date(2026, 1, 10)
        snapshot = self.record(date, [
            ('bank', 'Сбер', self.rub, 8000),
            ('crypto', 'Кошелёк', self.btc, 1),
        ], [(self.rub, 80), (self.btc, 50000)])
        url = f'/capital/records/{snapshot.pk}/edit/'
        self.assertNotContains(self.assertOpens(url), 'data-rate-load')
        self.send(
            url,
            [('bank', 'Сбер', self.rub, '16000'),
             ('crypto', 'Кошелёк', self.btc, '1')],
            [(self.rub, '80')],
            stored=snapshot.holdings.all(),
            **{'holdings-1-DELETE': 'on'},
        )
        snapshot.refresh_from_db()
        self.assertEqual((snapshot.date, self.total()), (date, 200))
        # the rate goes together with the last place in its currency
        self.assertEqual([rate.asset for rate in snapshot.rates.all()],
                         [self.rub])

    def test_place_added_in_another_tab_keeps_its_rate(self):
        snapshot = self.record(self.today, [('cash', 'А', self.usd, 10)])
        cash = snapshot.holdings.all()
        url = f'/capital/records/{snapshot.pk}/edit/'
        self.send(url, [('cash', 'А', self.usd, '10'),
                        ('crypto', 'Б', self.btc, '1')],
                  [(self.btc, '50000')], stored=cash[:1])
        self.send(url, [('cash', 'А', self.usd, '20')], stored=cash[:1])
        self.assertEqual(self.total(), 50020)

    def test_reversed_rate(self):
        snapshot = self.record(self.today, [('cash', 'А', self.amd, 4000)],
                               [(self.amd, '0.00279963')])
        self.assertContains(
            self.assertOpens(f'/capital/records/{snapshot.pk}/'),
            '357,19 AMD за $1',
        )
        url = f'/capital/records/{snapshot.pk}/edit/'
        for typed, stored in (
            # untouched, it is not rewritten with the rounded one
            ('357,19', Decimal('0.00279963')),
            ('400', Decimal('0.0025')),
        ):
            with self.subTest(typed):
                self.send(url, [('cash', 'А', self.amd, '4000')],
                          [(self.amd, typed)], stored=snapshot.holdings.all())
                self.assertEqual(snapshot.rates.get().value, stored)

    def test_delete(self):
        snapshot = self.record(self.today, [('cash', 'А', self.usd, 1)])
        self.client.post(f'/capital/records/{snapshot.pk}/delete/')
        self.assertFalse(Snapshot.objects.exists())

    def test_database_refuses_wrong_numbers(self):
        snapshot = self.record(self.today, [])
        for model, values in (
            (Holding, {'place': 'А', 'asset': self.usd, 'amount': -1}),
            (Rate, {'asset': self.rub, 'value': 0}),
        ):
            with self.subTest(model.__name__), transaction.atomic(), \
                    self.assertRaises(IntegrityError):
                model.objects.create(snapshot=snapshot, **values)


class PageTests(CapitalTestCase):
    def test_pages_open(self):
        for page in ('/capital/', '/capital/records/', '/capital/assets/',
                     NEW):
            with self.subTest(page, records=0):
                self.assertOpens(page)
        today = timezone.localdate()
        self.record(today - 2 * DAY, [('cash', 'А', self.usd, 1)])
        latest = self.record(today - DAY, [('cash', 'А', self.usd, 3)])
        overview = self.assertOpens('/capital/').context
        self.assertEqual(overview['snapshot'], latest)
        self.assertEqual([total for _, total in overview['chart']['total']],
                         [1, 3])
        rows = self.assertOpens('/capital/records/').context['rows']
        self.assertEqual([row['change'] for row in rows], [2, None])

    def test_strangers_are_sent_to_login(self):
        for page in ('/capital/', '/capital/records/', NEW, '/capital/rates/',
                     '/capital/assets/', '/capital/assets/check/'):
            with self.subTest(page):
                self.assertEqual(Client().get(page).status_code, 302)

    def test_other_people_are_out_of_reach(self):
        snapshot = self.record(timezone.localdate(),
                               [('cash', 'А', self.usd, 1)])
        self.client.force_login(self.other)
        for page in (f'/capital/records/{snapshot.pk}/',
                     f'/capital/records/{snapshot.pk}/edit/',
                     f'/capital/assets/{self.rub.pk}/'):
            with self.subTest(page):
                self.assertMissing(page)
        self.assertMissing(f'/capital/records/{snapshot.pk}/delete/', 'post')
        response = self.client.get('/capital/rates/', {'asset': self.rub.pk})
        self.assertEqual(response.json(), {'rates': {}})
        self.send(NEW, [('cash', 'Б', self.usd, '1')])
        self.assertFalse(Snapshot.objects.filter(user=self.other).exists())


class AssetTests(CapitalTestCase):
    def check(self, symbol):
        return self.client.get('/capital/assets/check/',
                               {'symbol': symbol}).json()

    def add(self, symbol, **fields):
        return self.client.post('/capital/assets/',
                                {'symbol': symbol, 'name': 'А', **fields})

    def test_dollar_is_always_there(self):
        self.client.force_login(self.other)
        self.assertOpens('/capital/assets/')
        dollar = Asset.objects.get(user=self.other)
        self.assertTrue(dollar.is_dollar)
        self.assertMissing(f'/capital/assets/{dollar.pk}/delete/', 'post')

    def test_check_suggests_the_switches(self):
        self.client.force_login(self.other)
        for symbol, text, volatile, reversed_ in (
            ('eurusd=x', '1,1 $ за 1 EUR', False, False),
            ('USDRUB=X', '80 RUB за $1', False, False),
            ('AMDUSD=X', '400 AMD за $1', False, True),
            ('BTC-USD', '50\u202f000 $ за 1 BTC', True, False),
        ):
            with self.subTest(symbol):
                answer = self.check(symbol)
                self.assertIn(text, answer['found'])
                self.assertEqual((answer['volatile'], answer['reversed']),
                                 (volatile, reversed_))

    def test_wrong_symbols(self):
        for symbol, error in (
            ('NOPE', 'не знает такого кода'),
            ('DOWN', 'не отвечает'),
            ('EURRUB=X', 'а нужна в долларах'),
            ('USDRUB=X', 'уже добавлен'),
            ('рубль', 'Выберите вариант из подсказок'),
        ):
            with self.subTest(symbol):
                self.assertIn(error, self.check(symbol)['error'])
                self.assertContains(self.add(symbol), error)

    def test_catalog_is_ready_to_be_added(self):
        symbols = [item['symbol'] for item in CATALOG]
        self.assertEqual(len(symbols), len(set(symbols)))
        for item in CATALOG:
            with self.subTest(item['symbol']):
                self.assertTrue(SYMBOL.fullmatch(item['symbol']))
                Asset(user=self.other, symbol=item['symbol'],
                      name=item['name']).full_clean()
        page = self.assertOpens('/capital/assets/')
        self.assertContains(page, 'id="asset-catalog"')
        self.assertIn(
            {'symbol': 'POL28321-USD', 'code': 'POL', 'name': 'Polygon',
             'also': 'MATIC Полигон Матик', 'kind': 'криптовалюта'},
            page.context['catalog'],
        )

    def test_search(self):
        found = [{'symbol': 'VOO', 'name': 'Vanguard', 'kind': 'фонд'}]
        with mock.patch('capital.views.find_assets') as search:
            search.return_value = found
            answer = self.client.get('/capital/assets/search/?q= voo ')
            self.assertEqual(answer.json(), {'found': found})
            search.assert_called_once_with('voo')
            search.side_effect = QuoteError
            answer = self.client.get('/capital/assets/search/?q=voo')
            self.assertIn('не отвечает', answer.json()['error'])

    def test_add(self):
        self.add(' eurusd=x ')
        euro = Asset.objects.get(user=self.user, symbol='EURUSD=X')
        self.assertEqual((euro.code, euro.inverted), ('EUR', False))

    def test_code_next_to_an_amount(self):
        for symbol, code in (
            ('AMDUSD=X', 'AMD'),
            ('BTC-USD', 'BTC'),
            ('POL28321-USD', 'POL'),
            ('1INCH-USD', '1INCH'),
            ('BRK-B', 'BRK-B'),
        ):
            with self.subTest(symbol):
                self.assertEqual(Asset(symbol=symbol).code, code)

    def edit(self, asset, symbol, name='А'):
        return self.client.post(f'/capital/assets/{asset.pk}/',
                                {'name': name, 'symbol': symbol})

    def test_rename_does_not_need_yahoo(self):
        with mock.patch('capital.forms.get_quote', side_effect=QuoteError):
            self.edit(self.rub, 'USDRUB=X', 'Рубли')
        self.rub.refresh_from_db()
        self.assertEqual((self.rub.name, self.rub.inverted), ('Рубли', True))

    def test_new_symbol_keeps_the_records(self):
        snapshot = self.record(timezone.localdate(),
                               [('bank', 'А', self.amd, 1000)],
                               [(self.amd, '0.0025')])
        self.edit(self.amd, 'eurusd=x')
        self.amd.refresh_from_db()
        self.assertEqual(self.amd.symbol, 'EURUSD=X')
        self.assertEqual(Totals(snapshot).total, Decimal('2.5'))
        self.assertEqual(snapshot.holdings.get().asset, self.amd)

    def test_wrong_new_symbols(self):
        for symbol, error in (
            ('BTC-USD', 'уже добавлен'),
            ('NOPE', 'не знает такого кода'),
        ):
            with self.subTest(symbol):
                self.assertContains(self.edit(self.amd, symbol), error)
        self.amd.refresh_from_db()
        self.assertEqual(self.amd.symbol, 'AMDUSD=X')

    def test_new_symbol_never_turns_the_saved_rates_over(self):
        # nothing is saved yet: the direction just follows the symbol
        self.edit(self.rub, 'EURUSD=X')
        self.rub.refresh_from_db()
        self.assertFalse(self.rub.inverted)
        self.record(timezone.localdate(), [('bank', 'А', self.rub, 1)],
                    [(self.rub, '1.1')])
        self.assertContains(self.edit(self.rub, 'USDRUB=X'),
                            'в другую сторону')
        self.rub.refresh_from_db()
        self.assertEqual((self.rub.symbol, self.rub.inverted),
                         ('EURUSD=X', False))

    def test_used_asset_stays(self):
        self.record(timezone.localdate(), [('bank', 'А', self.rub, 1)],
                    [(self.rub, 80)])
        self.assertMissing(f'/capital/assets/{self.rub.pk}/delete/', 'post')
        self.client.post(f'/capital/assets/{self.btc.pk}/delete/')
        self.assertEqual(
            set(Asset.objects.filter(user=self.user)),
            {self.usd, self.rub, self.amd},
        )

    def test_user_is_deleted_with_everything(self):
        self.record(timezone.localdate(), [('bank', 'А', self.rub, 1)],
                    [(self.rub, 80)])
        self.user.delete()
        self.assertFalse(Asset.objects.exists() or Snapshot.objects.exists())


class RatesTests(CapitalTestCase):
    def test_one_failure_does_not_spoil_the_rest(self):
        down = Asset.objects.create(user=self.user, symbol='DOWN', name='А')
        gone = Asset.objects.create(user=self.user, symbol='GONE', name='Б')
        assets = (self.usd, self.rub, self.amd, down, gone)
        rates = self.client.get(
            '/capital/rates/',
            {'asset': [asset.pk for asset in assets]},
        ).json()['rates']
        self.assertEqual(rates, {
            str(self.rub.pk): {
                'value': '80',
                'text': '80 RUB за $1',
                'note': 'Yahoo, 24 дек.',
            },
            str(self.amd.pk): {
                'value': '400',
                'text': '400 AMD за $1',
                'note': 'Yahoo, 24 дек.',
            },
            str(down.pk): {'error': 'Yahoo не отвечает'},
            str(gone.pk): {'error': 'У Yahoo нет курса'},
        })

    def test_wrong_request(self):
        self.assertMissing('/capital/rates/?asset=rub')


class YahooTests(SimpleTestCase):
    def ask(self, failure):
        """get_quote with a yfinance that fails: the real one is slow to
        import and needs the network."""
        class Missing(Exception):
            pass

        module = SimpleNamespace(
            Ticker=mock.Mock(side_effect=failure or Missing),
            config=SimpleNamespace(debug=SimpleNamespace()),
        )
        exceptions = SimpleNamespace(YFTickerMissingError=Missing)
        with mock.patch.dict(sys.modules, {
            'yfinance': module,
            'yfinance.exceptions': exceptions,
        }):
            get_quote('X')

    def search(self, query, **answer):
        module = SimpleNamespace(Search=mock.Mock(**answer))
        with mock.patch.dict(sys.modules, {'yfinance': module}):
            return find_assets(query), module.Search

    def test_search_keeps_what_is_priced_in_dollars(self):
        rows = [
            {'symbol': symbol, 'quoteType': kind, 'shortname': name}
            for symbol, kind, name in (
                ('BTC-USD', 'CRYPTOCURRENCY', 'Bitcoin USD'),
                ('BTC-EUR', 'CRYPTOCURRENCY', 'Bitcoin EUR'),
                ('BTC=F', 'FUTURE', 'Bitcoin Futures'),
                ('IBIT', 'ETF', 'iShares Bitcoin'),
                ('BTCC-B.TO', 'EQUITY', 'Purpose Bitcoin'),
                ('CSPX.L', 'ETF', None),
            )
        ]
        found, _ = self.search(
            'bitcoin', return_value=SimpleNamespace(quotes=rows))
        self.assertEqual(
            [(item['symbol'], item['name'], item['kind']) for item in found],
            [
                ('BTC-USD', 'Bitcoin', 'криптовалюта'),
                ('IBIT', 'iShares Bitcoin', 'фонд'),
                ('CSPX.L', 'CSPX.L', 'фонд'),
            ],
        )

    def test_search_does_not_ask_in_vain(self):
        for query in ('', 'драм'):
            with self.subTest(query):
                found, search = self.search(query)
                self.assertEqual(found, [])
                search.assert_not_called()

    def test_failed_search(self):
        with self.assertLogs('capital.quotes', 'ERROR'), \
                self.assertRaises(QuoteError):
            self.search('voo', side_effect=OSError('no network'))

    def test_unknown_symbol(self):
        for failure in (None, ValueError('Invalid ISIN')):
            with self.subTest(failure), self.assertRaises(QuoteMissing):
                self.ask(failure)

    def test_lost_connection(self):
        with self.assertLogs('capital.quotes', 'ERROR'), \
                self.assertRaises(QuoteError) as caught:
            self.ask(OSError('no network'))
        self.assertNotIsInstance(caught.exception, QuoteMissing)
