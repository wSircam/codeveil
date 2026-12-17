"""Attachments: accepted files, limits, line ranges, snippets and images.

Rules for attaching files, ranges, snippets and images, and the
language helpers of the composer (which languages and variants a snippet
can take, in which order they are offered). Fragments are plain dicts with
the service payload keys: filename, label, code, mode, variant and, for
snippets attached from a file, full / from / to (whole text kept in memory
and the chosen 1-based inclusive line range). `variant_auto` (memory only)
tells whether the variant was detected rather than chosen. Only
`filename` (base name), `label`, `code`, `mode`, `variant` and `source`
go to the service (see `fragments_payload`), and only the code and an
alias of the file name reach the AI.

Files with the same name from different folders get a local `label`: the
shortest folder suffix that tells them apart ("groups/adapter"), shown as
"groups/adapter/File.kt" (`display_name`). `source` is the local path of
an attached file: it lets the same file land on the same chat block when
it is attached again. Neither ever reaches the AI, which tells the blocks
apart by their alias ("Cls1.kt", "Cls1.kt #2").

A fragment's language is never stored: it is the language of its file
name's extension. Nothing here names a language: everything comes from the
language registry or the config languages.

User facing strings are returned as `Msg`, never translated.

The rules are split by area (common, language_options, fragments,
selection, images, blocks); this package exports their public names, so
callers keep using `attachments.<name>`. The pull request diffs live in
codeveil.ui_logic.diff.
"""

from __future__ import annotations

from .blocks import (  # noqa: F401
    AUTO_SOURCES,
    UNKNOWN_SOURCE,
    chat_units,
    block_language_options,
    block_language_state,
)
from .common import (  # noqa: F401
    ATTACHMENT_LIMITS,
    IGNORED_FOLDERS,
    IMAGE_LIMITS,
    normalize_newlines,
    count_lines,
    format_size,
    base_name,
    display_name,
    source_path,
    same_source,
    extension_of,
    is_supported_extension,
    in_ignored_folder,
    line_segment,
)
from .fragments import (  # noqa: F401
    fragments_payload,
    ATTACHMENT_GROUPS,
    attachment_group,
    pr_pairs,
    is_attachment,
    range_text,
    chip_detail,
    RangeResult,
    parse_range,
    apply_range,
    fragment_named,
    save_fragment,
)
from .images import (  # noqa: F401
    is_image,
    image_notice,
    check_image,
    image_name,
    has_something_to_send,
)
from .language_options import (  # noqa: F401
    GENERIC_VARIANT_KEY,
    WITH_VARIANT_KEY,
    LARGE_LINES,
    LARGE_BYTES,
    language_entries,
    all_extensions,
    entry_by_id,
    language_of_name,
    order_by_usage,
    usage_by_extension,
    usage_by_language,
    supported_extensions,
    language_options,
    last_language,
    variant_options,
    valid_variant,
    detect_variant,
    variant_after_detection,
    auto_tag,
    rename_for_language,
    is_large_text,
    name_msg,
    unit_msg,
    pill_label,
)
from .selection import (  # noqa: F401
    FileEntry,
    Row,
    classify,
    read_local_text,
    build_row,
    compute_notices,
    row_notices,
    assign_labels,
    check_all,
    Selection,
    process_files,
    identity,
    name_error,
    Evaluation,
    evaluate_selection,
    add_selected,
)
