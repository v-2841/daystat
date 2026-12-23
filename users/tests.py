from django.test import Client

from core.testing import SiteTestCase, User


class LoginTests(SiteTestCase):
    def test_password_lets_in(self):
        # the only password of the tests: hashing it takes a moment
        User.objects.create_user('guest', password='right')
        client = Client()
        for password, status in (('wrong', 200), ('right', 302)):
            with self.subTest(password):
                response = client.post(
                    '/auth/login/',
                    {'username': 'guest', 'password': password},
                )
                self.assertEqual(response.status_code, status)
        self.assertEqual(client.get('/').status_code, 200)

    def test_logout(self):
        self.client.post('/auth/logout/')
        self.assertRedirects(self.client.get('/'), '/auth/login/?next=/')


class ProfileTests(SiteTestCase):
    def save(self, **changes):
        return self.client.post('/auth/profile_edit/', {
            'first_name': 'Имя',
            'last_name': '',
            'email': '',
            'gender': 'Ж',
            **changes,
        })

    def test_gender_switches_palette_and_cycle(self):
        self.assertContains(self.assertOpens('/'), 'data-palette="pink"')
        self.save(gender='М')
        self.user.refresh_from_db()
        self.assertFalse(self.user.tracks_cycle)
        self.assertContains(self.assertOpens('/'), 'data-palette="blue"')

    def test_rejected_form_does_not_repaint_the_page(self):
        response = self.save(gender='М', email='not an email')
        self.assertContains(response, 'data-palette="pink"')

    def test_password_page_opens(self):
        self.assertOpens('/auth/password_change/')
