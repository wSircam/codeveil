"""TEMP diagnostic: which settings tab crashes the macOS teardown."""
import unittest

from test_desktop_settings import QmlCase
from service_base import FakeProviderService


def _make(tab, lang, close_first):
    def test(self):
        self.open_window(lang)
        self.open_settings(tab)
        if close_first:
            self.shell.app_state.closeSettings()
            from test_desktop_settings import spin
            spin(400)
    return test


class TestDiag(QmlCase, FakeProviderService):
    pass


for _tab in range(6):
    for _lang in ("en", "es"):
        for _close in (False, True):
            setattr(TestDiag, "test_tab%d_%s_%s" % (_tab, _lang, "closed" if _close else "open"),
                    _make(_tab, _lang, _close))
