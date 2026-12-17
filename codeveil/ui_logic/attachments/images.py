"""Images in the composer (never sent): limits, names, and whether there
is anything to send."""

from __future__ import annotations

import re

from ..messages import Msg, msg
from .common import IMAGE_LIMITS, format_size


def is_image(mime_type) -> bool:
    """True for an image/* MIME type (isImage)."""
    return str(mime_type or "").startswith("image/")


def image_notice() -> Msg:
    """Notice shown while images are attached: they are not sent."""
    return msg("images.notSent")


def check_image(current_count: int, size: int) -> Msg | None:
    """Error for adding one more image, or None (addImages)."""
    if current_count >= IMAGE_LIMITS["max"]:
        return msg("images.max", max=IMAGE_LIMITS["max"])
    if size > IMAGE_LIMITS["max_bytes"]:
        return msg("images.tooLarge", size=format_size(IMAGE_LIMITS["max_bytes"]))
    return None


def image_name(name, mime_type, current_count: int) -> str:
    """Display name of an image: its own, or "image-N.ext" for the generic
    pasted "image.png" or no name (addImages)."""
    if name and name != "image.png":
        return name
    parts = str(mime_type).split("/")
    ext = re.sub(r"[^a-z0-9]", "", (parts[1] if len(parts) > 1 else "") or "png", flags=re.I)
    return "image-%d.%s" % (current_count + 1, ext)


def has_something_to_send(message, fragments, images) -> Msg | None:
    """None when there is something to send; otherwise the notice
    (hasSomethingToSend). Images block the send: they cannot be obfuscated."""
    if images:
        return image_notice()
    if (message or "").strip() or fragments:
        return None
    return msg("send.nothing")
