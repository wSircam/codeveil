"""Keeps network values raw in prose for the tests of the leak guard.

Prose turns URLs, emails, IPs and hosts into markers (URL_1...), so a
network value typed in a message no longer leaks. The tests of the leak
guard (blocked send, review, forced send with reviewed findings) still use
network values as their leak, the simplest one to write: they run with the
markers pass turned off through this decorator.
"""

from __future__ import annotations

from unittest import mock


def raw_network_values(test):
    return mock.patch("codeveil.core.textproc._apply_network",
                      lambda text, mapping: text)(test)
