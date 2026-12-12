"""A shared picture's bytes, without the generation metadata a drawing writes.

sd-server records its parameters, the prompt first, in a PNG text chunk named
`parameters`, and an edit's prompt is the user's own instruction. Other tools
write `iTXt`, `zTXt` or `eXIf`. Every other chunk is kept byte for byte, so the
picture is unchanged.
"""

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# The chunks that carry text or EXIF, where a prompt hides.
_GENERATION_CHUNKS = frozenset({b"tEXt", b"iTXt", b"zTXt", b"eXIf"})


def without_generation_metadata(data: bytes) -> bytes:
    """The PNG without its text and EXIF chunks; anything else is returned as is."""
    if not data.startswith(PNG_SIGNATURE):
        return data
    kept = bytearray(PNG_SIGNATURE)
    offset = len(PNG_SIGNATURE)
    ended = False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        end = offset + 12 + length
        if end > len(data):
            return data  # Truncated: serve it whole rather than half-filtered.
        kind = data[offset + 4 : offset + 8]
        if kind not in _GENERATION_CHUNKS:
            kept += data[offset:end]
        offset = end
        if kind == b"IEND":
            ended = True
            break
    # Only a whole PNG, ending at IEND, is filtered; anything else stays as it is.
    return bytes(kept) if ended and offset == len(data) else data
