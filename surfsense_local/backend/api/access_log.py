"""The API's access log, with a shared artifact's token path left out.

A token is a capability: whoever reads the log, or a Report issue carrying it,
holds the link. The line is dropped, not shortened, since the path is the token.
"""

import logging
import re
from copy import deepcopy
from typing import Any

from uvicorn.config import LOGGING_CONFIG

# /notebook/<token> is the page and /public/notebooks/<token>… the JSON and its
# files. Docker reaches them under /api, which Caddy strips before the API, but
# the prefix is allowed here too, in case a proxy does not.
_SHARE_PATH = re.compile(r"^/+(?:api/)?(?:notebook|public/notebooks)/", re.IGNORECASE)


class ShareTokenFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn's access record is '%s - "%s %s HTTP/%s" %d' with
        # (client, method, full_path, version, status) as its arguments.
        args = record.args
        path = args[2] if isinstance(args, tuple) and len(args) > 2 else None
        return not (isinstance(path, str) and _SHARE_PATH.match(path))


def access_log_config() -> dict[str, Any]:
    """uvicorn's own log config, with the share filter on the access handler."""
    config = deepcopy(LOGGING_CONFIG)
    config.setdefault("filters", {})["share_token"] = {"()": ShareTokenFilter}
    config["handlers"]["access"].setdefault("filters", []).append("share_token")
    return config
