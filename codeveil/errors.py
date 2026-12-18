"""Stable error codes shared by the service and the UI.

Every error that codeveil itself generates reaches the UI as

    {"error": {"code": "<snake_case code>", "message": "<English text>",
               "params": {...optional...}}}

The UI translates by `code` (and `params`) and falls back to
`message`. Errors that come from the AI provider (an HTTP error answer)
use the single code `provider_error` and carry the provider response
body verbatim:

    {"error": {"code": "provider_error", "status": <http status or null>,
               "message": "<provider body text, verbatim>"}}

All the codes live in ErrorCode (ALL_CODES lists them).
"""

from __future__ import annotations


class ErrorCode:
    # Requests
    INTERNAL_ERROR = "internal_error"
    INVALID_TERMS = "invalid_terms"
    INVALID_FRAGMENT = "invalid_fragment"
    INVALID_NAME = "invalid_name"
    # Chats
    INVALID_CHAT_ID = "invalid_chat_id"
    CHAT_NOT_FOUND = "chat_not_found"
    CHAT_CORRUPT = "chat_corrupt"
    CHAT_CORRUPT_JSON = "chat_corrupt_json"
    CHAT_CORRUPT_MAP = "chat_corrupt_map"
    INVALID_CHAT_REASONING = "invalid_chat_reasoning"
    CHAT_ARCHIVED = "chat_archived"
    # Another operation (usually a send) holds the chat: try again later.
    CHAT_BUSY = "chat_busy"
    BLOCK_NOT_FOUND = "block_not_found"
    # Projects and subprojects (chat/projects.py).
    PROJECT_NOT_FOUND = "project_not_found"
    SUBPROJECT_NOT_FOUND = "subproject_not_found"
    PROJECT_NAME_INVALID = "project_name_invalid"
    PROJECT_NAME_TAKEN = "project_name_taken"
    PROJECTS_CORRUPT = "projects_corrupt"
    # Edit or fork from a turn that is not a message of the chat.
    INVALID_TURN = "invalid_turn"
    # Language or variant chosen for an AI code block (set_block_language).
    INVALID_BLOCK_LANGUAGE = "invalid_block_language"
    # Sending
    EMPTY_SEND = "empty_send"
    NAME_EMPTY = "name_empty"
    NAME_HAS_SEPARATORS = "name_has_separators"
    UNSUPPORTED_EXTENSION = "unsupported_extension"
    INVALID_FRAGMENT_MODE = "invalid_fragment_mode"
    LABEL_EXISTS = "label_exists"
    BLOCK_TO_UPDATE_MISSING = "block_to_update_missing"
    ROUNDTRIP_FAILED = "roundtrip_failed"
    LEAKS_DETECTED = "leaks_detected"
    UNSUPPORTED_VARIANT = "unsupported_variant"
    # Naming NEW_ names
    INVALID_NEW_NAME = "invalid_new_name"
    NEW_NAME_ALREADY_NAMED = "new_name_already_named"
    REAL_NAME_REQUIRED = "real_name_required"
    INVALID_REAL_NAME = "invalid_real_name"
    REAL_NAME_STARTS_WITH_NEW = "real_name_starts_with_new"
    REAL_NAME_ALIAS_SHAPE = "real_name_alias_shape"
    REAL_NAME_IN_USE = "real_name_in_use"
    REAL_NAME_HAS_TERM = "real_name_has_term"
    REAL_NAME_RESERVED_WORD = "real_name_reserved_word"
    REAL_NAME_PUBLIC = "real_name_public"
    # Location of CODEVEIL_HOME
    PATHS_HOME_IS_ROOT = "paths_home_is_root"
    PATHS_HOME_INSIDE_AI_ROOT = "paths_home_inside_ai_root"
    PATHS_INSIDE_GIT_REPO = "paths_inside_git_repo"
    PATHS_HOME_IN_TEMP = "paths_home_in_temp"
    # Settings
    INVALID_SETTINGS = "invalid_settings"
    CONFIG_MALFORMED = "config_malformed"
    SETTING_NOT_TEXT = "setting_not_text"
    SETTING_EMPTY = "setting_empty"
    SETTING_INVALID_TEXT = "setting_invalid_text"
    SETTING_NOT_NUMBER = "setting_not_number"
    SETTING_NOT_BOOLEAN = "setting_not_boolean"
    SETTING_NOT_INTEGER = "setting_not_integer"
    SETTING_OUT_OF_RANGE = "setting_out_of_range"
    SETTING_INVALID_LIST = "setting_invalid_list"
    MODELS_REQUIRED = "models_required"
    TOO_MANY_MODELS = "too_many_models"
    INVALID_MODEL = "invalid_model"
    DUPLICATE_MODEL_ID = "duplicate_model_id"
    INVALID_REASONING_DISPLAY = "invalid_reasoning_display"
    INVALID_REASONING_EFFORT = "invalid_reasoning_effort"
    INVALID_PROVIDER_FORMAT = "invalid_provider_format"
    INVALID_PROVIDER_NAME = "invalid_provider_name"
    INVALID_PROVIDER_TYPE = "invalid_provider_type"
    ANTHROPIC_BASE_URL_NO_V1 = "anthropic_base_url_no_v1"
    INVALID_PROVIDERS_LIST = "invalid_providers_list"
    DUPLICATE_PROVIDER_NAME = "duplicate_provider_name"
    INVALID_DEFAULT_MODEL = "invalid_default_model"
    DEFAULT_MODEL_NOT_CONFIGURED = "default_model_not_configured"
    SETTINGS_WRITE_FAILED = "settings_write_failed"
    # Schema versions of the CODEVEIL_HOME files (migrations.py)
    FORMAT_TOO_NEW = "format_too_new"
    FORMAT_INVALID_VERSION = "format_invalid_version"
    MIGRATION_FAILED = "migration_failed"
    # API keys
    PROVIDER_NOT_SAVED = "provider_not_saved"
    API_KEY_INVALID = "api_key_invalid"
    API_KEY_EMPTY = "api_key_empty"
    API_KEY_TOO_LONG = "api_key_too_long"
    API_KEY_HAS_SPACE = "api_key_has_space"
    API_KEY_BAD_CHARACTER = "api_key_bad_character"
    API_KEY_NOT_FOUND = "api_key_not_found"
    API_KEY_DELETE_FAILED = "api_key_delete_failed"
    API_KEY_MISSING = "api_key_missing"
    API_KEY_INVALID_CHARACTERS = "api_key_invalid_characters"
    API_KEY_UNREADABLE = "api_key_unreadable"
    API_KEY_STORE_FAILED = "api_key_store_failed"
    API_KEY_TARGET_CHANGED = "api_key_target_changed"
    API_KEY_RETARGET_CONFIRM = "api_key_retarget_confirm"
    # Provider (generated by codeveil, not by the provider)
    NO_PROVIDERS = "no_providers"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    PROVIDER_NO_MODELS = "provider_no_models"
    MODEL_NOT_CONFIGURED = "model_not_configured"
    INVALID_BASE_URL = "invalid_base_url"
    BASE_URL_REQUIRES_HTTPS = "base_url_requires_https"
    PROVIDER_TIMEOUT = "provider_timeout"
    PROVIDER_NETWORK_ERROR = "provider_network_error"
    PROVIDER_INVALID_RESPONSE = "provider_invalid_response"
    PROVIDER_RESPONSE_TOO_LARGE = "provider_response_too_large"
    PROVIDER_EMPTY_RESPONSE = "provider_empty_response"
    PROVIDER_STREAM_CUT = "provider_stream_cut"
    # Provider answered with an error: passed through unmodified
    PROVIDER_ERROR = "provider_error"
    # Pull request review from a link (pr_review.py)
    PR_INVALID_LINK = "pr_invalid_link"
    PR_GH_MISSING = "pr_gh_missing"
    PR_GH_AUTH = "pr_gh_auth"
    PR_NOT_FOUND = "pr_not_found"
    PR_FETCH_FAILED = "pr_fetch_failed"
    PR_NO_SUPPORTED_FILES = "pr_no_supported_files"


ALL_CODES = tuple(sorted(
    value for name, value in vars(ErrorCode).items()
    if name.isupper() and isinstance(value, str)
))


def error_payload(code: str, message: str, params: dict = None) -> dict:
    """The JSON object sent under "error" for a codeveil error."""
    payload = {"code": code, "message": message}
    if params:
        payload["params"] = dict(params)
    return payload


class AppError(Exception):
    """Base of the errors codeveil generates: code, English message,
    optional params and a status class: 400 for invalid input (the
    default), 404/409 for missing or conflicting state, 500 for failures
    writing CODEVEIL_HOME.

    str(error) is the English message.
    """

    default_status = 400

    def __init__(self, code: str, message: str, params: dict = None,
                 status: int = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.params = dict(params) if params else None
        self.status = status if status is not None else self.default_status

    def payload(self) -> dict:
        return error_payload(self.code, self.message, self.params)


def provider_error_payload(status, message: str) -> dict:
    """Error object for a provider HTTP error: body text verbatim."""
    return {"code": ErrorCode.PROVIDER_ERROR, "status": status, "message": message}


LEAKS_ERROR = error_payload(
    ErrorCode.LEAKS_DETECTED, "leaks detected: check the report")
