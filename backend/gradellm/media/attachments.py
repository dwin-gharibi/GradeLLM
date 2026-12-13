from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass, field

MEDIA_TYPES = {
    "image/png": "image_url",
    "image/jpeg": "image_url",
    "image/webp": "image_url",
    "image/gif": "image_url",
    "audio/wav": "input_audio",
    "audio/x-wav": "input_audio",
    "audio/mpeg": "input_audio",
    "video/mp4": "video_url",
    "video/webm": "video_url",
}
MAX_MEDIA_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class MediaAttachment:
    path: str
    mime_type: str
    data: bytes = field(repr=False)

    @property
    def fingerprint(self):
        return (self.path, self.mime_type, hashlib.sha256(self.data).hexdigest())

    def content_parts(self):
        kind = MEDIA_TYPES[self.mime_type]
        encoded = base64.b64encode(self.data).decode("ascii")
        if kind == "input_audio":
            body = {
                "data": encoded,
                "format": "mp3" if self.mime_type == "audio/mpeg" else "wav",
            }
        else:
            body = {"url": f"data:{self.mime_type};base64,{encoded}"}
        return [
            {"type": "text", "text": f"Submission file: {self.path}"},
            {"type": kind, kind: body},
        ]


def accepts_media(judge, attachments: list[MediaAttachment]) -> bool:
    if not getattr(judge, "accepts_native_media", False):
        return False
    kinds = getattr(judge, "native_media_kinds", ("image", "audio", "video"))
    return all(attachment.mime_type.partition("/")[0] in kinds for attachment in attachments)
