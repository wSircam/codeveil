"""In-memory keychain for the tests: the real OS keychain is never touched.

conftest.py installs a fresh MemoryKeyring as the platform backend of
codeveil.providers.keystore before every test.
"""

from __future__ import annotations

from codeveil.providers import keystore


class MemoryKeyring:
    """A keyring-like backend that keeps passwords in a dict."""

    priority = 5

    def __init__(self):
        self.entries = {}
        self.fail_set = False
        self.fail_get = False
        self.fail_delete = False

    def set_password(self, service, username, password):
        if self.fail_set:
            raise RuntimeError("set refused")
        self.entries[(service, username)] = password

    def get_password(self, service, username):
        if self.fail_get:
            raise RuntimeError("get refused")
        return self.entries.get((service, username))

    def delete_password(self, service, username):
        if self.fail_delete:
            raise RuntimeError("delete refused")
        if (service, username) not in self.entries:
            raise KeyError(username)
        del self.entries[(service, username)]

    def saved(self, service=keystore.SERVICE):
        """{username: password} of one service (for assertions)."""
        return {user: value for (svc, user), value in self.entries.items() if svc == service}


_NEW = object()


def install(backend=_NEW):
    """Makes `backend` (a new MemoryKeyring by default; None = no keychain
    on this OS) the platform keychain and forgets the cached acceptance.
    Returns the backend."""
    backend = MemoryKeyring() if backend is _NEW else backend
    keystore._load_platform_backend = lambda: backend
    keystore.reset_cache()
    return backend


def put_key(home, name, key, provider=None):
    """Saves a key the way Settings does (key store + index). `provider` is
    the provider's config entry, whose type and baseURL become the key's
    recorded target."""
    from codeveil.configuration.settings import _provider_target

    target = _provider_target(provider) if provider is not None else ("", "")
    keystore.write(home, None, name, key, target)


def rebind_key(home, name, provider):
    """Records a provider's current type and baseURL as the target of its
    saved key (a test that points the provider at another fake server);
    nothing happens when no key is saved."""
    from codeveil.configuration.settings import _provider_target

    if keystore.entry(home, name) is not None:
        keystore.set_target(home, name, _provider_target(provider))


def drop_key(home, name):
    """Deletes a saved key (key store + index)."""
    keystore.delete(home, name)
