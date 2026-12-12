"""Refuse a download the disk cannot hold, before any byte moves."""

from pathlib import Path
from shutil import disk_usage

from modules.llm.catalog.local.install.codes import InstallCode
from modules.llm.catalog.local.install.plan import InstallRefusedError
from modules.llm.providers.llamacpp.download import partial_path

# Left free once it lands: a full disk takes the database and the logs with it.
HEADROOM = 1 << 30


def bytes_left(destination: Path, size: int) -> int:
    """What a download of `destination` still writes: a `.part` is resumed."""
    if destination.exists():
        return 0
    partial = partial_path(destination)
    held = partial.stat().st_size if partial.exists() else 0
    return max(size - held, 0)


def refuse_without_room(folder: Path, needed: int) -> None:
    """`needed` is what the download fetches, not what is already there."""
    existing = next(p for p in (folder, *folder.parents) if p.exists())
    free = disk_usage(existing).free
    if free < needed + HEADROOM:
        raise InstallRefusedError(
            f"This download needs {_gb(needed + HEADROOM)} free; "
            f"this drive has {_gb(free)}.",
            InstallCode.NOT_ENOUGH_DISK,
            needed_bytes=needed + HEADROOM,
            free_bytes=free,
        )


def _gb(size: int) -> str:
    return f"{size / 1e9:.1f} GB"
