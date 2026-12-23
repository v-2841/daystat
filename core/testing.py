import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings


User = get_user_model()

# the hashed names need a collectstatic, and the tests need no hashes
PLAIN_STORAGES = {
    **settings.STORAGES,
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}


@override_settings(STORAGES=PLAIN_STORAGES)
class SiteTestCase(TestCase):
    """The site opened by a signed-in user, with somebody else around."""

    @classmethod
    def setUpTestData(cls):
        # without passwords: hashing them is the slowest part of a test
        cls.user = User.objects.create(username='owner')
        cls.other = User.objects.create(username='other')

    def setUp(self):
        self.client.force_login(self.user)
        # the refused requests are expected here, not worth a line in the log
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def assertOpens(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response

    def assertMissing(self, url, method='get'):
        response = getattr(self.client, method)(url)
        self.assertEqual(response.status_code, 404, url)
