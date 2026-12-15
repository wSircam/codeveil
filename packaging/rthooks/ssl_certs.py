"""PyInstaller runtime hook: CA certificates for HTTPS in the frozen app.

The bundled OpenSSL looks for CA certificates where the build machine's
Python keeps them (on macOS a path inside the python.org framework). That
path does not exist on the user's Mac, so every HTTPS call to a provider
failed with a network error. When the default paths hold no certificates,
point OpenSSL at the bundled certifi file. An SSL_CERT_FILE or SSL_CERT_DIR
set by the user always wins. Windows loads its own certificate store, so it
is left alone.
"""

import os
import sys


def _use_bundled_certificates() -> None:
    if sys.platform == "win32":
        return
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return
    import ssl

    paths = ssl.get_default_verify_paths()
    if paths.cafile and os.path.isfile(paths.cafile):
        return
    if paths.capath and os.path.isdir(paths.capath) and os.listdir(paths.capath):
        return
    try:
        import certifi

        bundle = certifi.where()
    except Exception:  # noqa: BLE001 - without certifi HTTPS fails as before
        return
    if os.path.isfile(bundle):
        os.environ["SSL_CERT_FILE"] = bundle


_use_bundled_certificates()
