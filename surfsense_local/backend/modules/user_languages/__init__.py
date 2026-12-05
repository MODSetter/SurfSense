"""The languages the user reads, most preferred first: SurfSense's own setting, then the OS's.

The OS list is the one multilingual users keep ranked, so it is kept whole; the app's
setting is one of its catalogs. No language is assumed that the user did not list.
"""

from pathlib import Path

from modules.user_languages.preference import stored_preference
from modules.user_languages.system_languages import system_languages

# Electron's pseudo-locale for testing layouts; no one reads it.
_PSEUDO = "en-XA"


def preferred_languages(electron_dir: Path) -> list[str]:
    """BCP 47 tags such as `pt-BR`; empty when nothing can be read."""
    choice = stored_preference(electron_dir)
    tags = [] if choice in ("system", _PSEUDO) else [choice]
    tags += [tag.replace("_", "-") for tag in system_languages()]
    return list(dict.fromkeys(tags))
