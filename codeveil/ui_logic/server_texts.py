"""Fixed English texts the service puts in views and reports, mapped to
dictionary keys (port of the web ``serverText``).

``match_server_text`` is the shared lookup; each front end shapes the
result the way its view needs it.
"""

from __future__ import annotations

import re
from typing import Optional

# (regex, dictionary key, names of the regex groups in order)
SERVER_TEXTS = (
    (r"^leak: original name in the output \(alias: (.+)\)$", "server.leakNameAlias", ("alias",)),
    (r"^leak: original name in the output$", "server.leakName", ()),
    (r"^leak: sensitive term in the output$", "server.leakTerm", ()),
    (r"^leak: URL in the output$", "server.leakUrl", ()),
    (r"^leak: email in the output$", "server.leakEmail", ()),
    (r"^leak: IP address in the output$", "server.leakIp", ()),
    (r"^leak: host name in the output$", "server.leakHost", ()),
    (r"^round-trip error: first differing token at position (\d+) \(type (.+)\)$",
     "server.roundtrip", ("position", "type")),
    (r"^warning: sequence of 8 or more digits$", "server.warnDigits", ()),
    (r"^warning: new names in the prompt \(new_in_prompt\)$", "server.warnNewInPrompt", ()),
    (r"^warning: plain words that match identifiers \(plain_words_matching\)$",
     "server.warnPlainWords", ()),
    (r"^warning: declared names kept by the allowlist \(declared_but_kept\)$",
     "server.warnDeclaredKept", ()),
    (r"^warning: strings with interpolation replaced whole$", "server.warnInterpolation", ()),
    (r"^(\d+) new, (\d+) updated, (\d+) unchanged$", "server.sendSummary",
     ("new", "updated", "unchanged")),
    (r"^(\d+) unchanged lines$", "server.unchangedLines", ("count",)),
    (r"^mentioned in response (\d+)$", "server.mentionedIn", ("number",)),
    (r"^mentioned in responses (.+) and (\d+)$", "server.mentionedInMany", ("list", "last")),
)
_COMPILED = tuple((re.compile(pattern), key, names) for pattern, key, names in SERVER_TEXTS)


def match_server_text(text) -> Optional[tuple]:
    """(key, params) for a known fixed service text, else None. Numeric
    groups come back as int."""
    value = "" if text is None else str(text)
    for pattern, key, names in _COMPILED:
        match = pattern.match(value)
        if match:
            params = {}
            for position, name in enumerate(names):
                raw = match.group(position + 1)
                params[name] = int(raw) if raw.isdigit() else raw
            return key, params
    return None
