"""List the public videos exposed by a YouTube playlist page."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

from curl_cffi import requests

from modules.documents.web_sources.youtube_reading.video_links import YOUTUBE_HOST

TIMEOUT = (10, 30)
MAX_PAGES = 5
PAGE_SIZE = 100
_INITIAL_DATA = re.compile(r"var ytInitialData = ")


class PlaylistReadError(Exception):
    """The playlist page did not expose a readable public playlist."""


@dataclass(frozen=True)
class PlaylistVideo:
    video_id: str
    title: str

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"


def playlist_id(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.hostname not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        return None
    if parts.path.rstrip("/") != "/playlist":
        return None
    return next(iter(parse_qs(parts.query).get("list", [])), None)


def read_playlist(
    url: str, *, page: int, reach: Callable[[str], None]
) -> tuple[list[PlaylistVideo], bool]:
    if page < 0 or page >= MAX_PAGES:
        raise PlaylistReadError
    if playlist_id(url) is None:
        raise PlaylistReadError
    reach(YOUTUBE_HOST)
    with requests.Session(impersonate="chrome") as session:
        html = _get(session, _playlist_request_url(url))
        data = _json_after(html, "var ytInitialData = ")
        if data is None:
            raise PlaylistReadError
        videos, continuation = _videos(data)
        api_key = _value_after(html, '"INNERTUBE_API_KEY":"')
        context = _json_after(html, '"INNERTUBE_CONTEXT":')
        for _ in range(page):
            if not continuation or not api_key or context is None:
                return [], False
            data = _continue(session, api_key, context, continuation)
            videos, continuation = _videos(data)
        unique = list({video.video_id: video for video in videos}.values())
        page_videos = unique[:PAGE_SIZE]
        # The UI only allows up to MAX_PAGES pages to be loaded.
        # An available continuation token is authoritative even when unavailable
        # entries or deduplication make this page shorter than PAGE_SIZE.
        more = page + 1 < MAX_PAGES and continuation is not None
        return page_videos, more


def _get(session: requests.Session, url: str) -> str:
    try:
        response = session.get(url, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as error:
        raise PlaylistReadError from error
    return response.text


def _playlist_request_url(url: str) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update({"cbrd": "1", "ucbcb": "1"})
    return urlunsplit(parts._replace(query=urlencode(query)))


def _continue(
    session: requests.Session, api_key: str, context: dict, token: str
) -> dict:
    endpoint = f"https://{YOUTUBE_HOST}/youtubei/v1/browse?{urlencode({'key': api_key})}"
    try:
        response = session.post(
            endpoint,
            json={"context": context, "continuation": token},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as error:
        raise PlaylistReadError from error


def _json_after(text: str, marker: str) -> dict | None:
    start = text.find(marker)
    if start < 0:
        return None
    start += len(marker)
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:].lstrip())
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _value_after(text: str, marker: str) -> str | None:
    start = text.find(marker)
    if start < 0:
        return None
    start += len(marker)
    end = text.find('"', start)
    return text[start:end] if end >= start else None


def _videos(data: dict | None) -> tuple[list[PlaylistVideo], str | None]:
    videos: list[PlaylistVideo] = []
    continuation: str | None = None

    def visit(value: object) -> None:
        nonlocal continuation
        if isinstance(value, dict):
            lockup = value.get("lockupViewModel")
            if isinstance(lockup, dict):
                video_id = lockup.get("contentId")
                metadata = lockup.get("metadata")
                title_model = (
                    metadata.get("lockupMetadataViewModel", {}).get("title", {})
                    if isinstance(metadata, dict)
                    else {}
                )
                if (
                    lockup.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO"
                    and isinstance(video_id, str)
                ):
                    title = title_model.get("content")
                    if isinstance(title, str):
                        videos.append(PlaylistVideo(video_id, title))
            renderer = value.get("playlistVideoRenderer")
            if isinstance(renderer, dict):
                video_id = renderer.get("videoId")
                title_model = renderer.get("title")
                runs = title_model.get("runs") if isinstance(title_model, dict) else None
                title = (
                    runs[0].get("text")
                    if isinstance(runs, list)
                    and runs
                    and isinstance(runs[0], dict)
                    else None
                )
                if isinstance(video_id, str) and isinstance(title, str):
                    videos.append(PlaylistVideo(video_id, title))
            command = value.get("continuationCommand")
            if (
                continuation is None
                and isinstance(command, dict)
                and isinstance(command.get("token"), str)
            ):
                continuation = command["token"]
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(data)
    return videos, continuation
