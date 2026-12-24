import datetime
from unittest import mock

from django.test import Client, SimpleTestCase
from django.utils import timezone

from core.testing import SiteTestCase
from daystats.models import Daystat, Expense, ExpenseCategory
from daystats.views import (build_key_points, moving_average,
                            predict_next_period_date)


DAY = datetime.timedelta(days=1)
PAGES = (
    '/',
    '/day/',
    '/calendar/',
    '/calendar/?month=2026-02',
    '/analytics/',
    '/analytics/?tab=cycle',
    '/analytics/?tab=weeks',
    '/expenses/',
    '/expenses/weeks/',
    '/expenses/weeks/2026/53/',
    '/expenses/months/',
    '/expenses/months/2026/12/',
    '/expenses/categories/',
)


def on(date):
    """The site as it is on a given day."""
    return mock.patch.object(timezone, 'localdate', return_value=date)


class PageTests(SiteTestCase):
    def test_pages_open_empty_and_filled(self):
        for page in PAGES:
            with self.subTest(page, filled=False):
                self.assertOpens(page)

        today = timezone.localdate()
        category = ExpenseCategory.objects.create(user=self.user, name='Еда')
        Expense.objects.create(user=self.user, value=100, category=category)
        Expense.objects.create(user=self.user, value=50, note='Такси')
        for days in (0, 28, 56):
            Daystat.objects.create(user=self.user, date=today - days * DAY,
                                   weight=70.5, calories=2000,
                                   period_start=True)
        for gender in ('Ж', 'М'):
            self.user.gender = gender
            self.user.save()
            for page in PAGES:
                with self.subTest(page, gender=gender):
                    self.assertOpens(page)

    def test_strangers_are_sent_to_login(self):
        for page in (*PAGES, '/chart/weight/week/', '/cycle_weight_chart/api/',
                     '/auth/profile_edit/'):
            with self.subTest(page):
                response = Client().get(page)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith('/auth/login/'))

    def test_wrong_addresses(self):
        for page in ('/daystats/2026-02-31/', '/daystats/yesterday/',
                     '/expenses/weeks/2026/60/', '/expenses/months/2026/13/',
                     # midnight of that day is before the first one in UTC
                     '/expenses/weeks/1/1/', '/expenses/months/1/1/',
                     '/chart/height/week/', '/chart/weight/century/'):
            with self.subTest(page):
                self.assertMissing(page)


class DiaryTests(SiteTestCase):
    def save(self, date, seen=(), **values):
        """Sends the form; seen is what the page showed when it was opened."""
        for name, value in dict(seen).items():
            values[f'initial-{name}'] = value
        return self.client.post(f'/daystats/{date}/', values)

    def test_day_is_saved_once(self):
        today = timezone.localdate()
        response = self.save(today, weight='70.5', calories='2100')
        self.assertRedirects(response, '/day/?saved=1')
        self.save(today, {'weight': '70.5', 'calories': '2100'},
                  weight='71', calories='')
        day = Daystat.objects.get(user=self.user)
        self.assertEqual((day.date, day.weight, day.calories),
                         (today, 71, None))

    def test_two_tabs_do_not_undo_each_other(self):
        date = datetime.date(2026, 1, 10)
        Daystat.objects.create(user=self.user, date=date, weight=100.5,
                               period_start=True)
        seen = {'weight': '100.5', 'calories': '', 'period_start': 'True'}
        self.save(date, seen, weight='89.5', calories='', period_start='on')
        self.save(date, seen, weight='100.5', calories='2222')
        day = Daystat.objects.get()
        self.assertEqual((day.weight, day.calories, day.period_start),
                         (89.5, 2222, False))

    def test_page_tells_what_it_has_shown(self):
        Daystat.objects.create(user=self.user, weight=80.5,
                               date=datetime.date(2026, 1, 10))
        self.assertContains(
            self.assertOpens('/daystats/2026-01-10/'),
            '<input type="hidden" name="initial-weight" value="80.5"'
            ' id="initial-id_weight">',
            html=True,
        )

    def test_browsing_leaves_no_records(self):
        self.assertOpens('/daystats/2026-01-10/')
        self.assertFalse(Daystat.objects.exists())

    def test_future_is_closed(self):
        tomorrow = timezone.localdate() + DAY
        self.assertContains(self.save(tomorrow, weight='70'), 'Будущее')
        self.assertFalse(Daystat.objects.exists())

    def test_typos_are_refused(self):
        for values in ({'weight': '7'}, {'calories': '0'},
                       {'calories': '20000'}):
            with self.subTest(values):
                response = self.save('2026-01-10', **values)
                self.assertEqual(response.status_code, 200)
        self.assertFalse(Daystat.objects.exists())

    def test_form_without_cycle_keeps_the_stored_start(self):
        date = datetime.date(2026, 1, 10)
        Daystat.objects.create(user=self.user, date=date, period_start=True)
        self.user.gender = 'М'
        self.user.save()
        self.save(date, weight='80')
        day = Daystat.objects.get(user=self.user)
        self.assertEqual((day.weight, day.period_start), (80, True))


class CycleTests(SiteTestCase):
    today = datetime.date(2026, 12, 24)

    def starts(self, *dates):
        for date in dates:
            Daystat.objects.create(user=self.user, period_start=True,
                                   date=datetime.date.fromisoformat(date))

    def predict(self):
        with on(self.today):
            return predict_next_period_date(self.user)

    def test_next_date(self):
        self.starts('2026-10-20', '2026-11-17', '2026-12-15')
        self.assertEqual(self.predict(), datetime.date(2027, 1, 12))

    def test_missed_date_stays_overdue(self):
        self.starts('2026-10-13', '2026-11-10')
        self.assertEqual(self.predict(), datetime.date(2026, 12, 8))

    def test_start_marked_twice_does_not_shorten_the_cycle(self):
        self.starts('2026-10-20', '2026-11-17', '2026-12-14', '2026-12-15')
        # the gaps are 28 and 27 days, the later one weighs more
        self.assertEqual(self.predict(), datetime.date(2027, 1, 11))

    def test_one_start_is_not_enough(self):
        self.starts('2026-12-15')
        self.assertIsNone(self.predict())

    def test_men_see_nothing_of_it(self):
        self.starts('2026-11-17', '2026-12-15')
        self.user.gender = 'М'
        self.user.save()
        self.assertIsNone(self.predict())
        self.assertMissing('/cycle_weight_chart/api/')
        self.assertNotContains(self.assertOpens('/calendar/'), 'цикл')


class AnalyticsTests(SiteTestCase):
    def test_weekly_averages(self):
        for date, weight, calories in (
            ('2026-12-14', 76, 2000),
            ('2026-12-16', 77, None),
            ('2026-12-08', 78, None),
            # one ISO week on both sides of the new year
            ('2025-12-30', 80, 1000),
            ('2026-01-02', 82, 3000),
        ):
            Daystat.objects.create(user=self.user, weight=weight,
                                   calories=calories,
                                   date=datetime.date.fromisoformat(date))
        # a day without numbers makes no row
        Daystat.objects.create(user=self.user, period_start=True,
                               date=datetime.date(2026, 11, 3))
        data = self.assertOpens('/analytics/?tab=weeks').context['data']
        self.assertEqual(data, {2026: {
            51: {'avg_weight': 76.5, 'avg_calories': 2000},
            50: {'avg_weight': 78, 'avg_calories': None},
            1: {'avg_weight': 81, 'avg_calories': 2000},
        }})

    def test_chart_has_only_own_days_of_the_range(self):
        today = timezone.localdate()
        for user, days, weight in ((self.user, 0, 70), (self.user, 3, 72),
                                   (self.user, 7, 90), (self.other, 1, 50)):
            Daystat.objects.create(user=user, weight=weight,
                                   date=today - days * DAY)
        chart = self.assertOpens('/chart/weight/week/').json()
        self.assertEqual([value for _, value in chart['data']], [72, 70])


class SmoothingTests(SimpleTestCase):
    points = [
        (datetime.date(2026, 1, 1) + index * DAY, value)
        for index, value in enumerate((70, 74, 72, 71, 78, 73, 71, 60, 72))
    ]

    def test_line_ends_at_the_real_values(self):
        smooth = moving_average(self.points, 5)
        self.assertEqual(len(smooth), len(self.points))
        self.assertEqual((smooth[0], smooth[-1]),
                         (self.points[0], self.points[-1]))
        self.assertEqual(smooth[2][1], 73)

    def test_highest_and_lowest_days_are_marked(self):
        highs, lows = build_key_points(self.points, 'week')
        self.assertEqual((highs, lows),
                         ([['2026-01-05', 78]], [['2026-01-08', 60]]))


class ExpenseTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.food = ExpenseCategory.objects.create(user=self.user, name='Еда')

    def spend(self, value, date=None, **fields):
        if date:
            fields['created_at'] = timezone.make_aware(
                datetime.datetime.fromisoformat(f'{date}T12:00'),
            )
        return Expense.objects.create(user=self.user, value=value, **fields)

    def test_add(self):
        response = self.client.post('/expenses/', {
            'value': '250',
            'category': self.food.pk,
            'note': 'Обед',
        })
        self.assertRedirects(response, '/expenses/?saved=1')
        expense = Expense.objects.get(user=self.user)
        self.assertEqual((expense.value, expense.category, expense.note),
                         (250, self.food, 'Обед'))

    def test_excluded_expense_counts_for_the_month_only(self):
        self.spend(100, '2026-12-15')
        self.spend(9000, '2026-12-16', excluded_from_week=True)
        week = self.assertOpens('/expenses/weeks/2026/51/').context
        month = self.assertOpens('/expenses/months/2026/12/').context
        self.assertEqual((week['total'], len(week['expenses'])), (100, 2))
        self.assertEqual(month['total'], 9100)
        weeks = self.assertOpens('/expenses/weeks/').context['data']
        self.assertEqual(weeks[2026][51]['sum_value'], 100)

    def test_home_shows_the_current_week(self):
        self.spend(300)
        self.spend(500, excluded_from_week=True)
        self.spend(700, '2020-01-01')
        self.assertEqual(self.assertOpens('/').context['week_expenses'], 300)

    def test_breakdown_joins_notes_with_categories(self):
        self.spend(100, '2026-12-15', category=self.food)
        self.spend(50, '2026-12-15', note='еда ')
        self.spend(30, '2026-12-16', note='Такси')
        self.spend(5, '2026-12-17')
        data = self.assertOpens('/expenses/months/').context['data']
        self.assertEqual(data[2026][12]['categories'],
                         [('Еда', 150), ('Такси', 30), ('Без категории', 5)])

    def test_edit_returns_to_the_list_it_came_from(self):
        expense = self.spend(100)
        url = f'/expense_edit/{expense.pk}/'
        for target, expected in (
            ('/expenses/weeks/2026/51/', '/expenses/weeks/2026/51/'),
            ('https://example.com/', '/expenses/'),
        ):
            with self.subTest(target):
                response = self.client.post(f'{url}?next={target}',
                                            {'value': '120'})
                self.assertRedirects(response, expected)
        expense.refresh_from_db()
        self.assertEqual(expense.value, 120)

    def test_delete_needs_a_post(self):
        expense = self.spend(100)
        self.client.get(f'/expense_delete/{expense.pk}/')
        self.assertTrue(Expense.objects.exists())
        self.client.post(f'/expense_delete/{expense.pk}/')
        self.assertFalse(Expense.objects.exists())

    def test_category_names_are_unique_whatever_the_case(self):
        ExpenseCategory.objects.create(user=self.user, name='Всё')
        for name in ('ЕДА', 'все', 'без категории'):
            with self.subTest(name):
                self.assertContains(
                    self.client.post('/expenses/categories/', {'name': name}),
                    'Такая категория уже есть',
                )
        self.client.post('/expenses/categories/', {'name': 'Дом'})
        self.assertEqual(ExpenseCategory.objects.count(), 3)

    def test_deleted_category_leaves_its_expenses(self):
        expense = self.spend(100, category=self.food)
        self.client.post(f'/expense_category_delete/{self.food.pk}/')
        expense.refresh_from_db()
        self.assertIsNone(expense.category)

    def test_other_people_are_out_of_reach(self):
        category = ExpenseCategory.objects.create(user=self.other, name='Дом')
        expense = Expense.objects.create(user=self.other, value=1)
        self.assertMissing(f'/expense_edit/{expense.pk}/')
        self.assertMissing(f'/expense_delete/{expense.pk}/', 'post')
        self.assertMissing(f'/expense_category_edit/{category.pk}/')
        self.client.post('/expenses/',
                         {'value': '5', 'category': category.pk})
        self.assertFalse(Expense.objects.filter(user=self.user).exists())
