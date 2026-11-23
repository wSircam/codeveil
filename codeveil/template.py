"""Folder mode and API mode templates.

load_folder_instructions() reads folder_instructions.md and replaces
{{CONVENTIONS}} with the content of conventions.txt (or with the
fallback text if it is missing or empty). render_prompt_md() fills
folder_prompt.md with the turn, the goal, the message, the state of the
files, the open requests and the re-obfuscated history.

Every template has a fallback constant with the same text in case the
file is missing. All the texts are ASCII.
"""

from __future__ import annotations

import os

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

HISTORY_LIMIT = 20000
NO_CONVENTIONS = "- (no additional conventions)"
NO_MESSAGE = "(no message; review the new or updated files)"
NONE_TEXT = "(none)"
NO_HISTORY = "(no previous messages)"
HISTORY_CUT = "(history trimmed)"

STARTER_MESSAGE = (
    "Read INSTRUCTIONS.md and PROMPT.md in this folder, solve the task "
    "by editing the files and write RESPONSE.md."
)

# Fallback of the API mode system message (templates/system_api.md),
# with the same gaps as the template (filled in according to the profile).
SYSTEM_API_FALLBACK = (
    "You are a programming assistant that works with obfuscated code."
    " This chat is about {{LANGUAGES}}. Names are aliases (Cls1, fn1,"
    " prop1, CONST_1, STR_1, TERM_1): use them exactly as they are.\n{{EXTRA}}Every new"
    " name, id or resource starts with NEW_ (for example {{EXAMPLE}})."
    " Answer in markdown and put code in ``` blocks with the correct"
    " language ({{TAGS}}); if it is a file, write before it File:"
    " <alias name>, for example File: Cls1{{EXTENSION}}."
)

# Fallback of the summary instruction of "Rebuild context" with summary
# (templates/summary_api.md).
SUMMARY_API_FALLBACK = (
    "Before continuing, summarize the conversation so far. This summary"
    " will replace the history. Write a concise summary in markdown with:"
    " goal, bugs and findings, decisions, proposed changes (with the"
    " file name), pending items and open questions. Use the same"
    " identifiers exactly as they appear; do not rewrite the complete code."
    " Answer only with the summary."
)

# Fallback of the automatic title instruction of a new chat
# (templates/title_api.md).
TITLE_API_FALLBACK = (
    "Write a short title (3 to 6 words, in the language of the message,"
    " a single line, without quotes or markdown) for a conversation that"
    " starts with the message below. Use the identifiers exactly as they"
    " appear. Answer only with the title."
)

FOLDER_INSTRUCTIONS_FALLBACK = """# INSTRUCTIONS (folder mode)

You are a senior Android/Kotlin engineer. This folder contains code that was deliberately OBFUSCATED for privacy, in fragments. The task is in PROMPT.md.

## 1. How to read the obfuscated code

- Real names were replaced by aliases with a type prefix: Cls = class, interface or object; fn = function; prop = property, parameter or variable; CONST_ = constant or enum entry; pkg = package; STR_ = string literal; TERM_ = sensitive term.
- To you the aliases ARE the real names. Do not translate them, do not rename them, do not try to guess the original name and do not mention that they are obfuscated.
- Names from Kotlin, Android and well-known libraries (ViewModel, Flow, Retrofit, Hilt, etc.) are NOT obfuscated.
- Each file is a PARTIAL FRAGMENT of a larger real file. Whatever does not appear (imports, other properties, constructors, other functions, other classes) EXISTS and works. Do not invent it and do not rewrite it.
- `...` means code omitted by the human. Leave it as it is; do not delete it and do not complete it.
- Comments that start with //@ai are notes from the human to you.

## 2. What you can do in this folder

- Edit the code files IN PLACE.
- To create code in a new file, create a file whose name starts with NEW_ (for example NEW_Validator.kt).
- Do not delete, rename or move files.
- Do not edit INSTRUCTIONS.md or PROMPT.md.
- Do not run commands, do not compile and do not install anything. Do not read or write outside this folder.
- Write your answer in RESPONSE.md (overwrite it every turn) with exactly these sections:
  - "## Notes": what you changed and why, brief and in English.
  - "## Requests": one line per request, each starting with "- ", with what you are missing to solve it properly (naming the alias or describing what is missing). Omit the section if you are not missing anything.

## 3. Code rules

1. Solve only what PROMPT.md asks. Do not refactor or "improve" code that is unrelated.
2. Do not change existing names or signatures unless PROMPT.md asks for it.
3. Every NEW name (function, class, property, parameter, constant, file) must start with NEW_, for example NEW_validateAmount. Building new names from an alias is forbidden (no Cls2Impl, fn3Mapper, prop4Id). If you need a derived name, use NEW_ plus your own descriptive words.
4. Existing strings appear as "STR_n": reuse them as they are. Write new strings normally.
5. Do not invent what is not in the folder. If you are missing information, ask for it in "## Requests".
6. Leave the code complete in every file you modify. Never use "// rest unchanged", "// existing code" or "// no changes".
7. If PROMPT.md only asks for analysis or explanation, do not touch the files and answer only in RESPONSE.md.

## 4. Team conventions

{{CONVENTIONS}}
"""

FOLDER_PROMPT_FALLBACK = """# TASK - turn {{TURN}}

Read INSTRUCTIONS.md first. Then solve what this file asks, editing the files in this folder, and write RESPONSE.md.

## Chat goal

{{GOAL}}

## Message of this turn

{{MESSAGE}}

## State of the files

- new in this turn: {{NEW}}
- updated by the human (new version, replaces what was there): {{UPDATED}}
- unchanged: {{UNCHANGED}}

## Your requests that are still open

{{REQUESTS}}

## History of previous messages

{{HISTORY}}
"""


def _read_file(name: str):
    """Reads a template file; None if it does not exist."""
    path = os.path.join(TEMPLATE_DIR, name)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def _load_conventions() -> str:
    """Content of conventions.txt or the fallback text."""
    text = _read_file("conventions.txt")
    if text is None or not text.strip():
        return NO_CONVENTIONS
    return text.rstrip("\n")


def _fill(text: str, replacements: dict) -> str:
    """Replaces {{X}} keys in a fixed order."""
    for key, value in replacements.items():
        text = text.replace("{{%s}}" % key, value)
    return text


def load_api_system(profile=None) -> str:
    """API mode system message (templates/system_api.md) with the gaps
    filled in according to the chat profile (None: the default)."""
    from .languages import profiles

    profile = profile or profiles.default()
    text = _read_file("system_api.md")
    if text is None or not text.strip():
        text = SYSTEM_API_FALLBACK
    extra = "".join(line + "\n" for line in profile.system_extra)
    text = _fill(text.replace("\r\n", "\n"), {
        "LANGUAGES": profile.system_languages,
        "TAGS": profile.system_tags,
        "EXAMPLE": profile.system_example,
        "EXTENSION": profile.extensions()[0],
        "EXTRA": extra,
    })
    return text.rstrip("\n")


def load_api_summary() -> str:
    """Summary instruction of "Rebuild context" (templates/summary_api.md)."""
    text = _read_file("summary_api.md")
    if text is None or not text.strip():
        text = SUMMARY_API_FALLBACK
    return text.replace("\r\n", "\n").strip()


def load_api_title() -> str:
    """Automatic title instruction (templates/title_api.md)."""
    text = _read_file("title_api.md")
    if text is None or not text.strip():
        text = TITLE_API_FALLBACK
    return text.replace("\r\n", "\n").strip()


def load_folder_instructions() -> str:
    """Returns INSTRUCTIONS.md with {{CONVENTIONS}} already replaced."""
    text = _read_file("folder_instructions.md")
    if text is None:
        text = FOLDER_INSTRUCTIONS_FALLBACK
    return _fill(text, {"CONVENTIONS": _load_conventions()})


def render_history(entries: list) -> str:
    """History with per-turn headings and trimming.

    Receives pairs (turn number, already obfuscated text). If the whole
    exceeds 20000 characters, it is trimmed from the oldest and the
    history-trimmed line is prepended.
    """
    if not entries:
        return NO_HISTORY
    blocks = []
    for number, text in entries:
        blocks.append("### Turn %d\n%s" % (number, text))
    history = "\n\n".join(blocks)
    cut = False
    while len(history) > HISTORY_LIMIT and len(blocks) > 1:
        blocks = blocks[1:]
        cut = True
        history = "\n\n".join(blocks)
    if len(history) > HISTORY_LIMIT:
        cut = True
        history = history[-HISTORY_LIMIT:]
    if cut:
        history = HISTORY_CUT + "\n\n" + history
    return history


def render_prompt_md(
    turn: int,
    goal: str,
    message: str,
    new: list,
    updated: list,
    unchanged: list,
    requests: list,
    history: list,
) -> str:
    """Fills the PROMPT.md template.

    goal and message arrive already obfuscated with the current map. The
    file lists are alias names. The requests are already obfuscated
    lines. history is a list of pairs (turn number, obfuscated text) of
    the previous messages.
    """
    text = _read_file("folder_prompt.md")
    if text is None:
        text = FOLDER_PROMPT_FALLBACK
    if not message:
        message = NO_MESSAGE
    return _fill(
        text,
        {
            "TURN": str(turn),
            "GOAL": goal or "",
            "MESSAGE": message,
            "NEW": ", ".join(new) if new else NONE_TEXT,
            "UPDATED": ", ".join(updated) if updated else NONE_TEXT,
            "UNCHANGED": ", ".join(unchanged) if unchanged else NONE_TEXT,
            "REQUESTS": "\n".join(requests) if requests else NONE_TEXT,
            "HISTORY": render_history(history),
        },
    )
