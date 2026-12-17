"""Constants and nested types reached through a kept platform type.

ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE, View.OnLayoutChangeListener,
Settings.System.ACCELEROMETER_ROTATION, Build.VERSION.SDK_INT: the type
on the left is kept (a JDK, Kotlin, Android or library list, or an import
from a platform package), so the constant or nested type after the dot is
public platform API too. Aliasing it only hides a public name from the AI,
which then guesses what the code does.

platform_member_names() finds those names before the send is obfuscated;
obfuscate() adds them to the allowlist of the send, so the code, the
message and the leak scan all treat them the same way.

Left out on purpose (they can be the user's own names):
- members that start with a lowercase letter (Swift and Kotlin extensions
  add static members such as UIColor.brandPrimary or String.helper());
- names the user declares in the same send (fun Context.X(), val View.Y,
  object Settings { ... });
- generated classes of the app (BuildConfig fields come from the build
  file, R is handled by the Android resource rules);
- types kept only by the user's or team's own lists or by the short-name
  rule, and types reached through a full route (android.view.View.X);
- languages other than Kotlin, Java and Groovy.
"""

from __future__ import annotations

from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_PUNCT, TOKEN_WS
from .symbols import PRIORITY_PROP

LANGUAGES = frozenset(("kotlin", "java", "groovy"))

# Allowlist categories of public platform and library types.
PLATFORM_CATEGORIES = frozenset(("kotlin", "java", "android", "libs", "import"))

# Classes generated for the app itself: their members are the app's.
GENERATED = frozenset(("BuildConfig", "R"))

# A type right after one of these is the receiver of a declaration
# (fun Context.X(), val View.Y), not a static access.
_DECLARATION_WORDS = frozenset(("fun", "val", "var"))


def _previous(tokens: list, index: int) -> int:
    """Index of the previous token that is not white space or a comment, or -1."""
    index -= 1
    while index >= 0 and tokens[index].type in (TOKEN_WS, TOKEN_COMMENT):
        index -= 1
    return index


def _is_dot(tokens: list, index: int) -> bool:
    return index >= 0 and tokens[index].type == TOKEN_PUNCT and tokens[index].text == "."


def _declared(symbols: dict, name: str) -> bool:
    entry = symbols.get(name)
    return entry is not None and entry[0] >= PRIORITY_PROP


def _opens_access(tokens: list, index: int, name: str, allowlist) -> bool:
    """True if tokens[index] is a kept platform type that starts an access."""
    if name in GENERATED or not allowlist.keeps(name):
        return False
    if allowlist.category_of(name) not in PLATFORM_CATEGORIES:
        return False
    before = _previous(tokens, index)
    if _is_dot(tokens, before):
        return False  # inside a full route or after an instance
    token = tokens[before] if before >= 0 else None
    return not (token is not None and token.type == TOKEN_IDENT
                and token.text in _DECLARATION_WORDS)


def _block_names(tokens: list, allowlist, symbols: dict, found: list) -> None:
    receivers = set()  # token indexes of kept types that open an access
    for index, token in enumerate(tokens):
        if token.type != TOKEN_IDENT:
            continue
        name = token.text
        if not name[:1].isupper() or _declared(symbols, name):
            continue
        dot = _previous(tokens, index)
        if _is_dot(tokens, dot) and _previous(tokens, dot) in receivers:
            # A member of a kept type, and it can open the next access
            # (Build.VERSION.SDK_INT, Settings.System.X).
            receivers.add(index)
            if not allowlist.keeps(name) and name not in found:
                found.append(name)
        elif _opens_access(tokens, index, name, allowlist):
            receivers.add(index)


def platform_member_names(all_tokens, langs, allowlist, symbols: dict) -> list:
    """Names of constants and nested types used through a kept platform
    type in the blocks of a send, in order of first appearance."""
    found = []
    for tokens, language in zip(all_tokens, langs):
        if language.id in LANGUAGES:
            _block_names(tokens, allowlist, symbols, found)
    return found
