"""Live model response (SSE streaming), standard library only.

Used for every send with progress shown, unless the provider entry sets
"stream": false (chat/api.py _call). Same request as provider.py with
stream=True, same caps (MAX_RESPONSE_BYTES), timeouts (per read), no
redirects and the same generic error messages: never the key, the URL or
the body.

- openai: `data: {...}` lines with choices[0].delta.content and
  reasoning_content / reasoning; `data: [DONE]` at the end; usage arrives
  in the last chunk thanks to stream_options.include_usage.
- anthropic: message_start (input usage), content_block_start and
  content_block_delta (text_delta / thinking_delta), message_delta
  (output usage), message_stop and error events.

The final result (text, usage, reasoning) is the same that
provider.call_full would give with the complete response: an initial
<think> is split off with the same rule. While it arrives,
on_delta(kind, text) receives each new piece, kind "text" or "reasoning"
(OBFUSCATED text: restoration is done by live.py).
"""

from __future__ import annotations

import json
import socket

from ..errors import ErrorCode
from .client import (
    MAX_RESPONSE_BYTES,
    ProviderError,
    _network_error,
    _split_think,
    _timeout_error,
    build_request,
    extract_usage,
    open_post,
    process_json,
)

MAX_LINE = 1024 * 1024
MSG_CUT = "the provider response was cut off before finishing"


def _invalid():
    return ProviderError(
        ErrorCode.PROVIDER_INVALID_RESPONSE, "invalid provider response")


def _mid_error(data: str):
    """The provider cut the stream with an error event: its text, verbatim."""
    return ProviderError(ErrorCode.PROVIDER_ERROR, data, provider_status=None)


class SSEReader:
    """Incremental SSE parser: it is given bytes split at any point and
    returns the complete events as (event, data)."""

    def __init__(self):
        self._rest = b""
        self._event = ""
        self._data = []

    def feed(self, chunk: bytes) -> list:
        self._rest += chunk
        events = []
        while True:
            cut = self._rest.find(b"\n")
            if cut < 0:
                break
            line = self._rest[:cut]
            self._rest = self._rest[cut + 1:]
            self._line(line, events)
        if len(self._rest) > MAX_LINE:
            raise _invalid()
        return events

    def finish(self) -> list:
        """End of the stream. As the SSE specification says, an event
        without its final blank line is incomplete and is discarded (the
        caller notices that [DONE] / message_stop was missing)."""
        self._rest = b""
        self._event = ""
        self._data = []
        return []

    def _line(self, line: bytes, events: list) -> None:
        if line.endswith(b"\r"):
            line = line[:-1]
        text = line.decode("utf-8", "replace")
        if not text:
            self._dispatch(events)
            return
        if text.startswith(":"):
            return
        field, _, value = text.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "data":
            self._data.append(value)
        elif field == "event":
            self._event = value

    def _dispatch(self, events: list) -> None:
        if self._data:
            events.append((self._event, "\n".join(self._data)))
        self._event = ""
        self._data = []


class _Content:
    """Text that arrives in pieces, with a possible <think> at the start
    that is sent as reasoning. `raw` keeps everything as it arrived."""

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self, on_delta):
        self.on_delta = on_delta
        self.raw = []
        self._state = "start"
        self._pending = ""

    def add(self, piece: str) -> None:
        if not piece:
            return
        self.raw.append(piece)
        self._follow(piece)

    def _follow(self, piece: str) -> None:
        if self._state == "text":
            self.on_delta("text", piece)
            return
        self._pending += piece
        visible = self._pending.lstrip()
        if self._state == "start":
            if not visible or (self.OPEN.startswith(visible) and visible != self.OPEN):
                return
            if visible.startswith(self.OPEN):
                self._state, self._pending = "think", ""
                self._follow(visible[len(self.OPEN):])
            else:
                self._state, everything, self._pending = "text", self._pending, ""
                self.on_delta("text", everything)
        elif self._state == "think":
            end = self._pending.find(self.CLOSE)
            if end >= 0:
                before, rest = self._pending[:end], self._pending[end + len(self.CLOSE):]
                self._state, self._pending = "after", ""
                if before:
                    self.on_delta("reasoning", before)
                self._follow(rest)
                return
            # The tail is kept in case "</think>" arrives split.
            safe = len(self._pending) - (len(self.CLOSE) - 1)
            if safe > 0:
                self.on_delta("reasoning", self._pending[:safe])
                self._pending = self._pending[safe:]
        elif visible:  # "after": whitespace after </think> is skipped
            self._state, self._pending = "text", ""
            self.on_delta("text", visible)


def _json(data: str):
    try:
        value = json.loads(data)
    except ValueError:
        raise _invalid() from None
    if not isinstance(value, dict):
        raise _invalid()
    return value


class _OpenAIState:
    def __init__(self, on_delta):
        self.on_delta = on_delta
        self.content = _Content(on_delta)
        self.reasoning = []
        self.usage = None
        self.finished = False

    def event(self, _name: str, data: str) -> None:
        if data.strip() == "[DONE]":
            self.finished = True
            return
        obj = _json(data)
        if obj.get("error"):
            raise _mid_error(data)
        if isinstance(obj.get("usage"), dict):
            self.usage = extract_usage("openai", obj) or self.usage
        choices = obj.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return
        delta = choices[0].get("delta") or {}
        if not isinstance(delta, dict):
            return
        for key in ("reasoning_content", "reasoning"):
            value = delta.get(key)
            if isinstance(value, str) and value:
                self.reasoning.append(value)
                self.on_delta("reasoning", value)
                break
        value = delta.get("content")
        if isinstance(value, str):
            self.content.add(value)

    def result(self):
        reasoning = "".join(self.reasoning)
        return "".join(self.content.raw), self.usage, reasoning if reasoning.strip() else None


class _AnthropicState:
    def __init__(self, on_delta):
        self.on_delta = on_delta
        self.content = _Content(on_delta)
        self.blocks = {}
        self.usage = {}
        self.finished = False

    def event(self, _name: str, data: str) -> None:
        obj = _json(data)
        kind = obj.get("type")
        if kind == "error":
            raise _mid_error(data)
        if kind == "message_start":
            message = obj.get("message") or {}
            if isinstance(message, dict) and isinstance(message.get("usage"), dict):
                self.usage.update(message["usage"])
        elif kind == "message_delta":
            if isinstance(obj.get("usage"), dict):
                self.usage.update(obj["usage"])
        elif kind == "message_stop":
            self.finished = True
        elif kind == "content_block_start":
            block = obj.get("content_block") or {}
            if isinstance(block, dict) and block.get("type") == "thinking":
                if any(b.strip() for b in self.blocks.values()):
                    self.on_delta("reasoning", "\n\n")
                self.blocks[obj.get("index")] = ""
        elif kind == "content_block_delta":
            self._delta(obj)

    def _delta(self, obj: dict) -> None:
        delta = obj.get("delta") or {}
        if not isinstance(delta, dict):
            return
        if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
            self.content.add(delta["text"])
        elif delta.get("type") == "thinking_delta" and isinstance(delta.get("thinking"), str):
            index = obj.get("index")
            self.blocks[index] = self.blocks.get(index, "") + delta["thinking"]
            self.on_delta("reasoning", delta["thinking"])

    def result(self):
        reasoning = "\n\n".join(b for b in self.blocks.values() if b.strip())
        usage = extract_usage("anthropic", {"usage": self.usage}) if self.usage else None
        return "".join(self.content.raw), usage, reasoning or None


def state_for(kind: str, on_delta):
    """SSE event accumulator for provider type `kind`."""
    if kind == "anthropic":
        return _AnthropicState(on_delta)
    return _OpenAIState(on_delta)


def close_result(state):
    """Final (text, usage, reasoning), with the initial <think> rule."""
    text, usage, reasoning = state.result()
    text, think = _split_think(text)
    if think:
        reasoning = think if not reasoning else reasoning + "\n\n" + think
    if not text.strip():
        raise ProviderError(
            ErrorCode.PROVIDER_EMPTY_RESPONSE, "empty provider response")
    return text, usage, reasoning


def _read(target, response, state) -> None:
    """Reads the stream line by line until [DONE] / message_stop or the end."""
    reader = SSEReader()
    total = 0
    while not state.finished:
        line = response.readline(MAX_LINE + 1)
        if not line:
            break
        total += len(line)
        if total > MAX_RESPONSE_BYTES:
            raise ProviderError(
                ErrorCode.PROVIDER_RESPONSE_TOO_LARGE, "provider response too large")
        for name, data in reader.feed(line):
            state.event(name, data)
            if state.finished:
                return
    for name, data in reader.finish():
        if not state.finished:
            state.event(name, data)
    if not state.finished:
        # Without [DONE] / message_stop the response may have been left
        # half done: an incomplete turn is not saved.
        raise ProviderError(ErrorCode.PROVIDER_STREAM_CUT, MSG_CUT)


def call_live(target, key: str, system: str, messages: list, on_delta):
    """Like provider.call_full, but with stream=True and on_delta.

    If the provider ignores stream and answers a plain JSON, it is
    processed anyway (and on_delta receives the full text and reasoning).
    ProviderError on any failure, also in the middle of the stream.
    """
    url, headers, body = build_request(target, key, system, messages, stream=True)
    response = open_post(target, url, headers, body)
    try:
        with response:
            content_type = str(response.headers.get("Content-Type") or "").lower()
            if "text/event-stream" not in content_type:
                text, usage, reasoning = process_json(
                    target, response.read(MAX_RESPONSE_BYTES + 1))
                if reasoning:
                    on_delta("reasoning", reasoning)
                on_delta("text", text)
                return text, usage, reasoning
            state = state_for(target.type, on_delta)
            _read(target, response, state)
            return close_result(state)
    except ProviderError:
        raise
    except (socket.timeout, TimeoutError):
        error = _timeout_error(target)
    except Exception:
        error = _network_error()
    raise error
