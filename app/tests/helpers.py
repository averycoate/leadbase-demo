import json
import tempfile
import zoneinfo
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from app.models import Property, UserSettings

APP_DIR = Path(__file__).resolve().parent.parent


def make_user(username, password="pw", **extra):
    return User.objects.create_user(username, password=password, **extra)


class LoggedInTestCase(TestCase):
    """Each test starts with self.user signed in. Set `username` (and `user_fields`) to change who."""

    username = "owner"
    user_fields = {}

    def setUp(self):
        self.user = make_user(self.username, **self.user_fields)
        self.client.force_login(self.user)


def make_property(address="1 Test St", **kwargs):
    return Property.objects.create(address=address, city="Columbus", state="OH", zip_code="43004", **kwargs)


def user_today():
    """Today as the app sees it for a new user (their time zone defaults to US Eastern),
    so date tests pass at any hour, including evenings when UTC is already tomorrow."""

    return timezone.localdate(timezone=zoneinfo.ZoneInfo(UserSettings.DEFAULT_TIME_ZONE))


def addresses(response):
    return [prop.address for prop in response.context["properties"]]


MEDIA_TMP = tempfile.mkdtemp(prefix="leadbase-media-")


def metric(result, key):
    return next(m for m in result["metrics"] if m["key"] == key)


def cache_clear():
    cache.clear()


def ai_post(client, url, data=None):
    return client.post(url, json.dumps(data or {}), content_type="application/json", HTTP_ACCEPT="application/json")


class FakeBlock:
    def __init__(self, text):
        self.type, self.text = "text", text


class FakeResponse:
    def __init__(self, text, stop_reason="end_turn"):
        self.content, self.stop_reason = [FakeBlock(text)], stop_reason


def fake_client(text, stop_reason="end_turn"):
    client = mock.MagicMock()
    client.messages.create.return_value = FakeResponse(text, stop_reason)
    client.beta.messages.create.return_value = FakeResponse(text, stop_reason)
    return client
