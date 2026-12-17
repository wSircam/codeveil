"""Model provider client for API mode.

Two provider types, both with urllib.request from the standard library:

- "openai" (default, compatible): POST {baseURL}/chat/completions with
  Authorization: Bearer KEY and body {model, messages}.
- "anthropic": POST {baseURL}/v1/messages with x-api-key and
  anthropic-version, body {model, max_tokens, system, messages}.

The API key is read through keystore.py (the system keychain, or a file
in CODEVEIL_HOME when no keychain is usable; saved from Settings, with no
environment-variable source). It is never saved in config.json, never
logged and never appears in an error message:
every urllib exception is translated to a ProviderError, without URL or
headers and without chaining the original exception. When the provider
itself answers with an HTTP error, the error carries the provider
response body UNMODIFIED (code "provider_error", with the HTTP status);
every other failure has its own codeveil error code and English text.
"""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from ..configuration.config import model_reasoning
from ..errors import AppError, ErrorCode, provider_error_payload
from . import keystore

# Seconds without receiving data before a call gives up (per read, not a
# total: a streamed answer keeps it alive while pieces arrive).
DEFAULT_TIMEOUT = 300
DEFAULT_MAX_TOKENS = 4096
ANTHROPIC_VERSION = "2023-06-01"
TYPES = ("openai", "anthropic")
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LOOPBACK = ("127.0.0.1", "localhost", "::1")

NO_PROVIDERS = (
    "no providers configured: add one to the providers list"
    " of CODEVEIL_HOME/config.json"
)


class ProviderError(AppError):
    """Error when resolving or calling a provider.

    The message never includes the API key, the full URL or headers.
    For code "provider_error" the message is the provider response body,
    verbatim, and provider_status is its HTTP status.
    """

    def __init__(self, code: str, message: str, params: dict = None,
                 provider_status: int = None):
        super().__init__(code, message, params)
        self.provider_status = provider_status

    def payload(self) -> dict:
        if self.code == ErrorCode.PROVIDER_ERROR:
            return provider_error_payload(self.provider_status, self.message)
        return super().payload()


@dataclass
class Target:
    """Resolved provider and model, ready to call."""

    name: str
    type: str
    base_url: str
    model: str
    timeout: float
    max_tokens: int
    # Model reasoning (config.REASONING_DISPLAY / REASONING_EFFORT).
    reasoning_display: str = "final"
    reasoning_effort: str = "default"
    # (type, normalized baseURL) of the provider entry: the target a saved
    # key must have been recorded for (key_target).
    key_target: tuple = None
    # Ask for the answer over SSE (stream.py) when someone shows progress.
    # On by default; a provider entry with "stream": false turns it off
    # (gateways that reject or mishandle stream=true).
    stream: bool = True


# Reasoning request: openai-compatible -> reasoning_effort;
# anthropic -> thinking with these budget_tokens.
EFFORT_OPENAI = {"low": "low", "medium": "medium", "high": "high"}
BUDGET_ANTHROPIC = {"low": 1024, "medium": 4096, "high": 16384}


def _model_id(model) -> str:
    """Id of a model from the list: a dict with id or plain text."""
    if isinstance(model, dict):
        return str(model.get("id") or "")
    return str(model or "")


def _timeout(config: dict, provider: dict) -> float:
    """Provider timeout, or global timeout, or DEFAULT_TIMEOUT."""
    for value in (provider.get("timeout"), config.get("timeout")):
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            return number
    return float(DEFAULT_TIMEOUT)


def _base_url(value) -> str:
    """Validates baseURL: https, or http only towards the machine itself."""
    text = str(value or "").strip().rstrip("/")
    parts = urlparse(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ProviderError(ErrorCode.INVALID_BASE_URL, "invalid provider baseURL")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise ProviderError(ErrorCode.INVALID_BASE_URL, "invalid provider baseURL")
    if parts.scheme == "http" and parts.hostname not in LOOPBACK:
        raise ProviderError(
            ErrorCode.BASE_URL_REQUIRES_HTTPS,
            "provider baseURL must use https (http only for 127.0.0.1)",
        )
    return text


def resolve(config: dict, provider: str = None, model: str = None) -> Target:
    """Looks up provider and model in the configuration.

    Without a chosen provider it uses default_model, and if there is none,
    the first model of the first provider. ProviderError if there are no
    providers or the chosen one does not exist.
    """
    config = config or {}
    providers = [p for p in (config.get("providers") or []) if isinstance(p, dict)]
    if not providers:
        raise ProviderError(ErrorCode.NO_PROVIDERS, NO_PROVIDERS)
    if not provider:
        default = config.get("default_model") or {}
        if isinstance(default, dict) and default.get("provider"):
            provider = str(default.get("provider"))
            model = model or str(default.get("model") or "")
        else:
            provider = str(providers[0].get("name") or "")
    chosen = None
    for item in providers:
        if str(item.get("name") or "") == provider:
            chosen = item
            break
    if chosen is None:
        raise ProviderError(
            ErrorCode.PROVIDER_NOT_CONFIGURED, "the chosen provider is not configured")
    models = chosen.get("models") or []
    ids = [_model_id(m) for m in models]
    ids = [i for i in ids if i]
    if not model:
        if not ids:
            raise ProviderError(
                ErrorCode.PROVIDER_NO_MODELS, "the provider has no models configured")
        model = ids[0]
    elif ids and model not in ids:
        raise ProviderError(
            ErrorCode.MODEL_NOT_CONFIGURED, "the chosen model is not configured")
    kind = str(chosen.get("type") or "openai").lower()
    if kind not in TYPES:
        raise ProviderError(
            ErrorCode.INVALID_PROVIDER_TYPE, "invalid provider type (openai or anthropic)")
    try:
        max_tokens = int(chosen.get("max_tokens") or DEFAULT_MAX_TOKENS)
    except (TypeError, ValueError):
        max_tokens = DEFAULT_MAX_TOKENS
    entry = next((m for m in models if isinstance(m, dict)
                  and _model_id(m) == str(model)), None)
    display, effort = model_reasoning(entry)
    return Target(
        name=provider,
        type=kind,
        base_url=_base_url(chosen.get("baseURL")),
        model=str(model),
        timeout=_timeout(config, chosen),
        max_tokens=max(1, max_tokens),
        reasoning_display=display,
        reasoning_effort=effort,
        key_target=key_target(chosen),
        stream=chosen.get("stream") is not False,
    )


def key_target(item) -> tuple:
    """(type, normalized baseURL) a saved key is bound to.

    The type defaults to "openai" (as resolve does); a baseURL that does
    not validate is only trimmed. Used when a key is saved (recorded in
    keys.json) and when it is read (compared), so both always agree.
    """
    if not isinstance(item, dict):
        return (None, None)
    try:
        url = _base_url(item.get("baseURL"))
    except ProviderError:
        url = str(item.get("baseURL") or "").strip().rstrip("/")
    kind = str(item.get("type") or "").strip().lower() or "openai"
    return (kind, url)


def read_api_key(home, name: str, target=None) -> str:
    """API key of a provider from the key store, the only key source.

    target: the provider's current (type, normalized baseURL), from
    key_target. A key recorded for another target is never returned
    (api_key_target_changed): it is not read from the backend at all.
    """
    if not NAME_RE.match(name or ""):
        raise ProviderError(
            ErrorCode.INVALID_PROVIDER_NAME,
            "invalid provider name for the API key (use letters,"
            " digits, - or _)",
        )
    if target is not None:
        found = keystore.entry(home, name)
        if found is not None and tuple(target) != (found["type"], found["baseURL"]):
            raise ProviderError(
                ErrorCode.API_KEY_TARGET_CHANGED,
                "the saved API key was saved for a different type or baseURL:"
                " confirm it or clear it in Settings",
            )
    try:
        key = keystore.read(home, name)
    except keystore.KeyUnreadable:
        raise ProviderError(
            ErrorCode.API_KEY_UNREADABLE,
            "the saved API key cannot be read: paste it again in Settings or delete it",
        ) from None
    key = (key or "").strip()
    if not key:
        raise ProviderError(
            ErrorCode.API_KEY_MISSING,
            "the provider API key is missing: paste it in Settings",
        )
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in key):
        raise ProviderError(
            ErrorCode.API_KEY_INVALID_CHARACTERS, "the API key has invalid characters")
    return key


def build_request(target: Target, key: str, system: str, messages: list,
                  stream: bool = False):
    """(url, headers, JSON body) according to the provider type.

    With "Reasoning: effort" (target.reasoning_effort) other than default:
    openai sends reasoning_effort; anthropic sends thinking with
    budget_tokens and, if max_tokens does not exceed the budget, raises it
    to budget + max_tokens (so the answer keeps its margin). stream=True
    asks for the answer over SSE (provider_stream.py).
    """
    headers = {"Content-Type": "application/json",
               "Accept": "text/event-stream" if stream else "application/json"}
    effort = target.reasoning_effort
    if target.type == "anthropic":
        url = target.base_url + "/v1/messages"
        headers["x-api-key"] = key
        headers["anthropic-version"] = ANTHROPIC_VERSION
        body = {
            "model": target.model,
            "max_tokens": target.max_tokens,
            "system": system,
            "messages": list(messages),
        }
        if effort in BUDGET_ANTHROPIC:
            budget = BUDGET_ANTHROPIC[effort]
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}
            if body["max_tokens"] <= budget:
                body["max_tokens"] = budget + target.max_tokens
        if stream:
            body["stream"] = True
    else:
        url = target.base_url + "/chat/completions"
        headers["Authorization"] = "Bearer " + key
        body = {
            "model": target.model,
            "messages": [{"role": "system", "content": system}] + list(messages),
        }
        if effort in EFFORT_OPENAI:
            body["reasoning_effort"] = EFFORT_OPENAI[effort]
        if stream:
            body["stream"] = True
            body["stream_options"] = {"include_usage": True}
    return url, headers, json.dumps(body, ensure_ascii=False).encode("utf-8")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Does not follow redirects: the API key does not travel to another destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener(url: str):
    """Opener without redirects; no proxy towards the machine itself."""
    handlers = [_NoRedirect()]
    if urlparse(url).hostname in LOOPBACK:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _post(target: Target, url: str, headers: dict, body: bytes) -> bytes:
    """Sanitized POST: every failure comes out as a ProviderError."""
    response = open_post(target, url, headers, body)
    try:
        with response:
            return response.read(MAX_RESPONSE_BYTES + 1)
    except (socket.timeout, TimeoutError):
        error = _timeout_error(target)
    except Exception:
        error = _network_error()
    raise error


def _timeout_error(target: Target) -> ProviderError:
    return ProviderError(
        ErrorCode.PROVIDER_TIMEOUT, "timed out (%g s)" % target.timeout,
        {"seconds": target.timeout})


def _network_error() -> ProviderError:
    return ProviderError(
        ErrorCode.PROVIDER_NETWORK_ERROR, "network error calling the provider")


def open_post(target: Target, url: str, headers: dict, body: bytes):
    """Opens the POST and returns the HTTP response without reading the body.

    A provider HTTP error comes out as ProviderError "provider_error" with
    the HTTP status and the response body verbatim; every other failure
    is a codeveil ProviderError (see _post).
    """
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    error = None
    try:
        return _opener(url).open(request, timeout=target.timeout)
    except urllib.error.HTTPError as failure:
        code = int(getattr(failure, "code", 0) or 0)
        text = _error_body(failure)
        try:
            failure.close()
        except Exception:
            pass
        error = ProviderError(
            ErrorCode.PROVIDER_ERROR, text, provider_status=code or None)
    except urllib.error.URLError as failure:
        if isinstance(getattr(failure, "reason", None), (socket.timeout, TimeoutError)):
            error = _timeout_error(target)
        else:
            error = _network_error()
    except (socket.timeout, TimeoutError):
        error = _timeout_error(target)
    except Exception:
        error = _network_error()
    # Raised outside the except blocks so the original exception is not
    # chained (it could carry the URL or the headers).
    raise error


def _error_body(failure) -> str:
    """The provider error response body as text, verbatim (falls back to
    the HTTP reason phrase when the body is empty or unreadable)."""
    try:
        text = failure.read(MAX_RESPONSE_BYTES + 1).decode("utf-8", "replace")
    except Exception:
        text = ""
    if not text.strip():
        text = str(getattr(failure, "reason", "") or "")
    return text


def _response_text(kind: str, data) -> str:
    """Model text according to the provider format."""
    if kind == "anthropic":
        parts = data.get("content") or []
        return "".join(
            str(p.get("text") or "")
            for p in parts
            if isinstance(p, dict) and p.get("type") == "text"
        )
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, list):
        return "".join(
            str(p.get("text") or "") for p in content if isinstance(p, dict)
        )
    return str(content or "")


_THINK = re.compile(r"\A\s*<think>(.*?)</think>\s*", re.DOTALL)


def _split_think(text: str):
    """Splits a <think>...</think> at the START of the text: (text, reasoning)."""
    m = _THINK.match(text)
    if not m:
        return text, None
    return text[m.end():], m.group(1).strip() or None


def _reasoning(kind: str, data):
    """Reasoning the provider returns separately, or None (tolerant)."""
    if kind == "anthropic":
        parts = data.get("content") or []
        pieces = [
            str(p.get("thinking") or "")
            for p in parts
            if isinstance(p, dict) and p.get("type") == "thinking"
        ]
        return "\n\n".join(x for x in pieces if x.strip()) or None
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return None
    message = choices[0].get("message")
    if not isinstance(message, dict):
        return None
    for key in ("reasoning_content", "reasoning"):
        value = message.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _integer(value):
    """Non-negative integer, or None (bool, text, decimals and negatives are not valid)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def extract_usage(kind: str, data):
    """Tokens of the response: {"input": int, "output": int} or None.

    Tolerant: if usage is missing or a counter is not a non-negative
    integer, it returns None (never a false 0). In anthropic the input
    adds the cache tokens (cache_creation_input_tokens and
    cache_read_input_tokens) when they are valid integers.
    """
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None
    if kind == "anthropic":
        input_tokens = _integer(usage.get("input_tokens"))
        output_tokens = _integer(usage.get("output_tokens"))
        if input_tokens is not None:
            for key in ("cache_creation_input_tokens", "cache_read_input_tokens"):
                extra = _integer(usage.get(key))
                if extra is not None:
                    input_tokens += extra
    else:
        input_tokens = _integer(usage.get("prompt_tokens"))
        output_tokens = _integer(usage.get("completion_tokens"))
    if input_tokens is None or output_tokens is None:
        return None
    return {"input": input_tokens, "output": output_tokens}


def call_full(target: Target, key: str, system: str, messages: list):
    """Sends the conversation and returns (text, usage, reasoning).

    usage is {"input": int, "output": int} or None if the provider did
    not give it. reasoning is a string or None (reasoning_content /
    reasoning, a <think> at the start of the text or anthropic thinking
    blocks); it is only requested if the model has "Reasoning: effort"
    other than default. messages is the list of turns {role:
    user|assistant, content}. No retries and no streaming (streaming is in
    provider_stream.call_live). ProviderError on any failure.
    """
    url, headers, body = build_request(target, key, system, messages)
    return process_json(target, _post(target, url, headers, body))


def process_json(target: Target, raw: bytes):
    """(text, usage, reasoning) of a complete JSON response."""
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ProviderError(
            ErrorCode.PROVIDER_RESPONSE_TOO_LARGE, "provider response too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ProviderError(
            ErrorCode.PROVIDER_INVALID_RESPONSE, "invalid provider response") from None
    if not isinstance(data, dict):
        raise ProviderError(
            ErrorCode.PROVIDER_INVALID_RESPONSE, "invalid provider response")
    text = _response_text(target.type, data)
    reasoning = _reasoning(target.type, data)
    text, think = _split_think(text)
    if think:
        reasoning = think if not reasoning else reasoning + "\n\n" + think
    if not text.strip():
        raise ProviderError(
            ErrorCode.PROVIDER_EMPTY_RESPONSE, "empty provider response")
    return text, extract_usage(target.type, data), reasoning


def call_with_usage(target: Target, key: str, system: str, messages: list):
    """Like call_full, but returns (text, usage)."""
    text, usage, _ = call_full(target, key, system, messages)
    return text, usage


def call(target: Target, key: str, system: str, messages: list) -> str:
    """Like call_with_usage, but returns only the model text."""
    return call_with_usage(target, key, system, messages)[0]
