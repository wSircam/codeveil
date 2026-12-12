"""Token figures for display."""

from __future__ import annotations

import math

from .messages import Msg, msg


def _whole(value) -> int:
    """Math.max(0, Math.floor(Number(n) || 0))."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if math.isnan(number) or math.isinf(number):
        return 0
    return max(0, math.floor(number))


def _js_round(value: float) -> int:
    """Math.round: halves go up (Python's round() goes to even)."""
    return math.floor(value + 0.5)


def _number_text(value: float) -> str:
    """JS String(number): 5.0 -> "5", 5.4 -> "5.4"."""
    return str(int(value)) if value == int(value) else repr(value)


def format_thousands(n) -> str:
    """Dot as thousands separator ("12.480"), locale independent
    (formatThousands)."""
    return "{:,}".format(_whole(n)).replace(",", ".")


def compact_tokens(n) -> str:
    """Compact figure for the icon: 950, 5.4k, 40k, 1.2M (compactTokens)."""
    n = _whole(n)
    if n < 1000:
        return str(n)
    if n < 1000000:
        thousands = _js_round(n / 100) / 10 if n < 10000 else _js_round(n / 1000)
        return "1M" if thousands >= 1000 else _number_text(thousands) + "k"
    return _number_text(_js_round(n / 100000) / 10) + "M"


def tokens_summary(total) -> str:
    """Icon text: compact "input / output", or "" without data (tokensSummary)."""
    if total is None:
        return ""
    return compact_tokens(total.get("input")) + " / " + compact_tokens(total.get("output"))


def tokens_inline(total) -> Msg | None:
    """"input 12.480 - output 1.203" as a message (tokensText); None without data."""
    if total is None:
        return None
    return msg("tokens.inline", input=format_thousands(total.get("input")),
               output=format_thousands(total.get("output")))


def tokens_breakdown(chat) -> list:
    """One row per chat response, numbered as in the timeline; `tokens` is
    None if that response did not report usage (tokensBreakdown)."""
    rows = []
    for turn in (chat or {}).get("turns") or []:
        if turn.get("role") != "response":
            continue
        rows.append({"number": len(rows) + 1, "tokens": turn.get("tokens")})
    return rows


def tokens_button(chat) -> dict:
    """State of the tokens icon (updateTokens).

    enabled: there is data; summary: compact text; title: a Msg
    (`tokens.chatTitle` with the nested `tokens.inline` Msg as its
    `tokens` param, translate the inner one first) or `tokens.noData`;
    partial_suffix: a `tokens.partialSuffix` Msg to append to the title, or
    None; input / output: the compact figures ("" without data), for a
    labeled summary.
    """
    total = (chat or {}).get("tokens")
    if total is None:
        return {"enabled": False, "summary": "", "title": msg("tokens.noData"),
                "partial_suffix": None, "input": "", "output": ""}
    return {
        "enabled": True,
        "summary": tokens_summary(total),
        "input": compact_tokens(total.get("input")),
        "output": compact_tokens(total.get("output")),
        "title": msg("tokens.chatTitle", tokens=tokens_inline(total)),
        "partial_suffix": msg("tokens.partialSuffix") if total.get("partial") else None,
    }


def tokens_popover(chat):
    """Numbers of the tokens popover (renderTokens); None without data.

    Returns input/output/total (already formatted with dots), the input and
    output shares of the total (0..1, for the bars), `partial`
    and, when partial, `partial_note` (a `tokens.partialNote` Msg with the
    number of responses without usage).
    """
    total = (chat or {}).get("tokens")
    if total is None:
        return None
    tokens_in, tokens_out = _whole(total.get("input")), _whole(total.get("output"))
    whole = tokens_in + tokens_out
    result = {
        "input_share": tokens_in / whole if whole else 0.0,
        "output_share": tokens_out / whole if whole else 0.0,
        "input": format_thousands(total.get("input")),
        "output": format_thousands(total.get("output")),
        "total": format_thousands(_whole(total.get("input")) + _whole(total.get("output"))),
        "partial": bool(total.get("partial")),
        "partial_note": None,
    }
    if result["partial"]:
        missing = sum(1 for row in tokens_breakdown(chat) if row["tokens"] is None)
        result["partial_note"] = msg("tokens.partialNote", count=missing)
    # Calls an edit dropped: what the chat spent in all, beyond the current
    # conversation ("" when nothing was dropped).
    discarded = (chat or {}).get("discarded_tokens") or {}
    spent_in = tokens_in + _whole(discarded.get("input"))
    spent_out = tokens_out + _whole(discarded.get("output"))
    result["spent"] = (msg("tokens.spentAll", total=format_thousands(spent_in + spent_out),
                           input=format_thousands(spent_in), output=format_thousands(spent_out))
                       if discarded else None)
    return result
