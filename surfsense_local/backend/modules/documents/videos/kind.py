"""Which sources are videos: the server-owned MIME type an upload was given."""

VIDEO_MIME_PREFIX = "video/"


def is_video(mime_type: str | None) -> bool:
    return mime_type is not None and mime_type.startswith(VIDEO_MIME_PREFIX)
