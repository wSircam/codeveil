"""Where provider API keys are stored, and the non-secret index of them.

Every read, write and delete of a key goes through this module; nothing
else touches key storage. There are two backends:

- "keyring": the system keychain through the `keyring` package, with the
  backend chosen explicitly per OS (Windows Credential Manager, macOS
  Keychain, Linux Secret Service) so a user keyring configuration or an
  installed plaintext backend can never be swapped in. A backend is only
  used after an acceptance check (priority >= 1, not a fail/null/
  keyrings.alt backend, and a probe write/read/delete under
  "codeveil-probe" that reads back equal), cached per home.
- "file": CODEVEIL_HOME/keys/key-<name>.txt, used when no keychain is
  usable or when config.json sets "key_storage": "file". Every write first
  makes the keys folder private (home_perms.restrict_to_owner: 0o700 on
  POSIX; on Windows a protected DACL with only the current user and
  SYSTEM, which the key files inherit), whatever the permissions of the
  home around it. If that fails, the key is not written.

The index CODEVEIL_HOME/keys.json (no secrets) records which providers
have a saved key, in which backend, and the target (type and normalized
baseURL) the key was saved for:

    {"version": 1, "home_id": "<uuid4>",
     "keys": {"<name lower>": {"storage": "keyring" | "file",
                               "type": "openai", "baseURL": "..."}}}

The keychain entry is service "codeveil", username "<home_id>/<name
lower>": home_id is random, so two homes never share keys and moving a
home on the same machine keeps them. The status shown in Settings comes
from the index only (it never reads the backend); read failures are
remembered per name until the next save or delete.

A key value is never logged, returned in an error or written anywhere
but the backend.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
import threading
import uuid

from ..configuration import home_perms, migrations
from ..chat.chats import atomic_write_text

SERVICE = "codeveil"
PROBE_SERVICE = "codeveil-probe"
INDEX_FILE = "keys.json"
INDEX_VERSION = migrations.KEYS_INDEX.current
KEYS_DIR = "keys"
KEYRING = "keyring"
FILE = "file"
STORAGES = (KEYRING, FILE)
# Backends that are never accepted: they fail, store nothing or store plaintext.
REJECTED_MODULES = ("keyring.backends.fail", "keyring.backends.null", "keyrings.alt")

_log = logging.getLogger(__name__)
_LOCK = threading.RLock()
# Per home (normalized path): the accepted keyring backend, or None when
# no keychain is usable. Filled by the first open_store/read of that home.
_ACCEPTED = {}
# (home, name lower) of keys the backend could not return.
_UNREADABLE = set()


class KeyStoreError(Exception):
    """The backend could not store or delete a key (never carries the key)."""


class KeyUnreadable(KeyStoreError):
    """The index says a key is saved but the backend cannot return it."""


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------

class KeyringStore:
    """Keys in the system keychain, under service "codeveil"."""

    kind = KEYRING

    def __init__(self, backend, home_id: str):
        self._backend = backend
        self._home_id = home_id

    def _user(self, name: str) -> str:
        return "%s/%s" % (self._home_id, name.lower())

    def read(self, name: str):
        try:
            value = self._backend.get_password(SERVICE, self._user(name))
        except Exception:
            raise KeyUnreadable("the system keychain refused to read the key") from None
        return value or None

    def write(self, name: str, key: str) -> None:
        try:
            self._backend.set_password(SERVICE, self._user(name), key)
        except Exception:
            raise KeyStoreError("the system keychain refused to store the key") from None

    def delete(self, name: str) -> bool:
        try:
            if self._backend.get_password(SERVICE, self._user(name)) is None:
                return False
            self._backend.delete_password(SERVICE, self._user(name))
        except Exception:
            raise KeyStoreError("the system keychain refused to delete the key") from None
        return True


class FileStore:
    """Keys in CODEVEIL_HOME/keys/key-<name lower>.txt (0o600, in a folder
    readable only by the user: 0o700 on POSIX, user and SYSTEM on Windows).

    The fixed "key-" prefix keeps reserved Windows device names (a provider
    may be called "con" or "nul") from becoming file names.
    """

    kind = FILE

    def __init__(self, home):
        self._home = str(home)

    def path(self, name: str) -> str:
        return os.path.join(self._home, KEYS_DIR, "key-%s.txt" % name.lower())

    def read(self, name: str):
        try:
            with open(self.path(name), "r", encoding="utf-8") as handle:
                value = handle.read().strip()
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError):
            raise KeyUnreadable("the key file cannot be read") from None
        return value or None

    def write(self, name: str, key: str) -> None:
        folder = os.path.join(self._home, KEYS_DIR)
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            # Also on Windows, where the mode above is ignored and the folder
            # would inherit the ACL of a home that other accounts can read.
            home_perms.restrict_to_owner(folder)
            atomic_write_text(self.path(name), key + "\n", restricted=True)
        except OSError:
            raise KeyStoreError("the key file cannot be written") from None

    def delete(self, name: str) -> bool:
        try:
            os.remove(self.path(name))
        except FileNotFoundError:
            return False
        except OSError:
            raise KeyStoreError("the key file cannot be deleted") from None
        return True


def _load_platform_backend():
    """The keychain backend of this OS (an instance), or None.

    Chosen explicitly, never through keyring.get_keyring(), so keyringrc.cfg,
    PYTHON_KEYRING_BACKEND or an installed keyrings.alt cannot swap in a
    plaintext backend. Tests replace this function with a stub.
    """
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as backend
    elif sys.platform == "darwin":
        from keyring.backends.macOS import Keyring as backend
    elif sys.platform.startswith("linux"):
        from keyring.backends.SecretService import Keyring as backend
    else:
        return None
    return backend()


def _acceptable(backend, probe_user: str) -> bool:
    """True if the backend is a real keychain that stores and returns a value."""
    if backend is None:
        return False
    module = type(backend).__module__ or ""
    if any(module == bad or module.startswith(bad + ".") for bad in REJECTED_MODULES):
        return False
    try:
        if not backend.priority >= 1:
            return False
    except Exception:
        return False
    value = secrets.token_hex(16)
    try:
        backend.set_password(PROBE_SERVICE, probe_user, value)
        try:
            ok = backend.get_password(PROBE_SERVICE, probe_user) == value
        finally:
            backend.delete_password(PROBE_SERVICE, probe_user)
    except Exception:
        return False
    return ok


def _home_key(home) -> str:
    return os.path.normcase(os.path.abspath(str(home)))


def _keyring_backend(home):
    """The accepted keychain backend for this home (cached), or None."""
    key = _home_key(home)
    with _LOCK:
        if key in _ACCEPTED:
            return _ACCEPTED[key]
        home_id = _read_index(home).get("home_id") or str(uuid.uuid4())
        try:
            backend = _load_platform_backend()
        except Exception:
            backend = None
        accepted = backend if _acceptable(backend, home_id) else None
        if accepted is None:
            _log.warning("no usable system keychain: API keys are stored in a file")
        _ACCEPTED[key] = accepted
        return accepted


def reset_cache() -> None:
    """Forgets the accepted backends and the unreadable marks (tests)."""
    with _LOCK:
        _ACCEPTED.clear()
        _UNREADABLE.clear()


def _forces_file(config) -> bool:
    return isinstance(config, dict) and config.get("key_storage") == FILE


def _store_for(home, storage: str, home_id: str):
    """The backend recorded for an entry, or None when it is not usable now."""
    if storage == FILE:
        return FileStore(home)
    if storage == KEYRING:
        backend = _keyring_backend(home)
        return KeyringStore(backend, home_id) if backend is not None else None
    return None


def open_store(home, config=None):
    """The backend new keys are written to: the keychain when usable,
    else the file; "key_storage": "file" in config.json forces the file."""
    if _forces_file(config):
        return FileStore(home)
    backend = _keyring_backend(home)
    if backend is None:
        return FileStore(home)
    home_id = _read_index(home).get("home_id") or ""
    return KeyringStore(backend, home_id)


def storage_kind(home, config=None) -> str:
    """"keyring" or "file": where a key saved now would go (self-test)."""
    return open_store(home, config).kind


# ---------------------------------------------------------------------------
# Index (keys.json)
# ---------------------------------------------------------------------------

def _index_path(home) -> str:
    return os.path.join(str(home), INDEX_FILE)


def _read_index(home) -> dict:
    """The index, normalized; {} entries when missing or unreadable."""
    try:
        with open(_index_path(home), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    keys = data.get("keys")
    entries = {}
    if isinstance(keys, dict):
        for name, entry in keys.items():
            if (isinstance(name, str) and isinstance(entry, dict)
                    and entry.get("storage") in STORAGES):
                entries[name.lower()] = {
                    "storage": entry["storage"],
                    "type": str(entry.get("type") or ""),
                    "baseURL": str(entry.get("baseURL") or ""),
                }
    home_id = data.get("home_id")
    return {
        "version": INDEX_VERSION,
        "home_id": home_id if isinstance(home_id, str) and home_id else "",
        "keys": entries,
    }


def _write_index(home, index: dict) -> None:
    text = json.dumps(index, ensure_ascii=True, indent=2, sort_keys=False) + "\n"
    atomic_write_text(_index_path(home), text, restricted=True)


def _ensure_home_id(home, index: dict) -> dict:
    """Gives the index a random home_id (written right away) if it has none."""
    if not index["home_id"]:
        index["home_id"] = str(uuid.uuid4())
        _write_index(home, index)
    return index


def entry(home, name: str):
    """The index entry of a provider ({storage, type, baseURL}) or None."""
    return _read_index(home)["keys"].get(name.lower())


def saved_names(home) -> list:
    """Lowercase names of every provider with an index entry, sorted."""
    return sorted(_read_index(home)["keys"])


def home_id(home) -> str:
    """The random id of this home ("" until the first key is saved)."""
    return _read_index(home)["home_id"]


# ---------------------------------------------------------------------------
# Operations
# ---------------------------------------------------------------------------

def status(home, name: str, target=None) -> dict:
    """{status, storage} from the index only (never reads the backend).

    status: "saved", "not_configured", "unreadable" (the last read failed)
    or "target_changed" (target, a (type, baseURL) pair, differs from the
    one recorded when the key was saved). storage: "keyring", "file" or "".
    """
    found = entry(home, name)
    if found is None:
        return {"status": "not_configured", "storage": ""}
    if (_home_key(home), name.lower()) in _UNREADABLE:
        value = "unreadable"
    elif target is not None and tuple(target) != (found["type"], found["baseURL"]):
        value = "target_changed"
    else:
        value = "saved"
    return {"status": value, "storage": found["storage"]}


def read(home, name: str):
    """The saved key, or None when there is none.

    Raises KeyUnreadable (and remembers it for status) when the index has
    an entry but its backend is not usable, refuses, or has no value.
    """
    index = _read_index(home)
    found = index["keys"].get(name.lower())
    if found is None:
        return None
    mark = (_home_key(home), name.lower())
    store = _store_for(home, found["storage"], index["home_id"])
    try:
        if store is None:
            raise KeyUnreadable("the storage of the saved key is not available")
        value = store.read(name)
        if not value:
            raise KeyUnreadable("the saved key is missing from its storage")
    except KeyUnreadable:
        with _LOCK:
            _UNREADABLE.add(mark)
        raise
    with _LOCK:
        _UNREADABLE.discard(mark)
    return value


def write(home, config, name: str, key: str, target) -> dict:
    """Saves the key in the selected backend and records it (with its
    target, a (type, baseURL) pair) in the index. Raises KeyStoreError
    (the backend failed) or OSError (the index could not be written)."""
    with _LOCK:
        index = _ensure_home_id(home, _read_index(home))
        store = open_store(home, config)
        previous = index["keys"].get(name.lower())
        store.write(name, key)
        index["keys"][name.lower()] = {
            "storage": store.kind,
            "type": str(target[0] or ""),
            "baseURL": str(target[1] or ""),
        }
        try:
            _write_index(home, index)
        except OSError:
            try:
                store.delete(name)
            except KeyStoreError:
                pass
            raise
        if previous is not None and previous["storage"] != store.kind:
            old = _store_for(home, previous["storage"], index["home_id"])
            try:
                if old is not None:
                    old.delete(name)
            except KeyStoreError:
                _log.warning("could not delete a key from its previous storage")
        _UNREADABLE.discard((_home_key(home), name.lower()))
    return status(home, name, target)


def delete(home, name: str) -> bool:
    """Deletes the saved key and its index entry. False if there was none.

    When the recorded backend is not usable at all (a home copied from
    another machine) only the index entry is dropped. Raises KeyStoreError
    when the backend refuses the delete.
    """
    with _LOCK:
        index = _read_index(home)
        found = index["keys"].get(name.lower())
        if found is None:
            return False
        store = _store_for(home, found["storage"], index["home_id"])
        if store is not None:
            store.delete(name)
        del index["keys"][name.lower()]
        _write_index(home, index)
        _UNREADABLE.discard((_home_key(home), name.lower()))
    return True


def set_target(home, name: str, target) -> dict:
    """Records a new target ((type, baseURL)) for a saved key, without
    touching the key ("keep" after a type or baseURL change). Raises
    KeyStoreError when there is no saved key."""
    with _LOCK:
        index = _read_index(home)
        found = index["keys"].get(name.lower())
        if found is None:
            raise KeyStoreError("there is no saved key for that provider")
        found["type"] = str(target[0] or "")
        found["baseURL"] = str(target[1] or "")
        _write_index(home, index)
    return status(home, name, target)


def move(home, config, old: str, new: str, target) -> dict:
    """Moves a saved key from one provider name to another (a rename), with
    `target` recorded for the new name. The old entry is deleted only after
    the new one is stored. Raises KeyUnreadable (the old key cannot be read;
    nothing changes) or KeyStoreError (the new one cannot be stored; the old
    one stays)."""
    with _LOCK:
        if old.lower() == new.lower():
            return set_target(home, new, target)
        value = read(home, old)
        if value is None:
            raise KeyStoreError("there is no saved key for that provider")
        try:
            write(home, config, new, value, target)
        except OSError:
            raise KeyStoreError("the key index cannot be written") from None
        try:
            delete(home, old)
        except (KeyStoreError, OSError):
            _log.warning("could not delete a moved key from its previous name")
    return status(home, new, target)
