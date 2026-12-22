import json

import pytest

from modules.documents.web_sources.youtube_reading import playlist

pytestmark = pytest.mark.unit


def _html(videos: list[tuple[str, str]], continuation: str | None = None) -> str:
    items = [
        {
            "lockupViewModel": {
                "contentId": video_id,
                "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                "metadata": {
                    "lockupMetadataViewModel": {
                        "title": {"content": title},
                    }
                },
            }
        }
        for video_id, title in videos
    ]
    if continuation:
        items.append({"continuationCommand": {"token": continuation}})
    data = {"contents": items}
    return (
        f'var ytInitialData = {json.dumps(data)};'
        '"INNERTUBE_API_KEY":"key",'
        '"INNERTUBE_CONTEXT":{"client":{"clientName":"WEB"}}'
    )


class _Response:
    def __init__(self, text: str, data: dict | None = None) -> None:
        self.text = text
        self._data = data

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        assert self._data is not None
        return self._data


class _Session:
    html = _html([("abcdefghijk", "First")])

    def __init__(self, **_: object) -> None:
        pass

    def __enter__(self) -> "_Session":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def get(self, *_: object, **__: object) -> _Response:
        return _Response(self.html)

    def post(self, *_: object, **__: object) -> _Response:
        return _Response("", {"contents": []})


def test_read_playlist_returns_video_rows_without_a_google_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A public playlist can be listed through YouTube's page data."""
    monkeypatch.setattr(playlist.requests, "Session", _Session)

    videos, more = playlist.read_playlist(
        "https://www.youtube.com/playlist?list=PL1",
        page=0,
        reach=lambda _: None,
    )

    assert [(video.video_id, video.title, video.url) for video in videos] == [
        (
            "abcdefghijk",
            "First",
            "https://www.youtube.com/watch?v=abcdefghijk",
        )
    ]
    assert more is False


def test_read_playlist_rejects_html_without_playlist_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A consent, private, or changed page must not look like an empty playlist."""
    class Session(_Session):
        html = "<html><title>Sign in</title></html>"

    monkeypatch.setattr(playlist.requests, "Session", Session)

    with pytest.raises(playlist.PlaylistReadError):
        playlist.read_playlist(
            "https://www.youtube.com/playlist?list=PL1",
            page=0,
            reach=lambda _: None,
        )


def test_read_playlist_stops_offering_more_at_the_last_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A token on page four cannot produce an unsupported page five request."""
    class Session(_Session):
        html = _html([("abcdefghijk", "First")], continuation="next")

    monkeypatch.setattr(playlist.requests, "Session", Session)

    _, more = playlist.read_playlist(
        "https://www.youtube.com/playlist?list=PL1",
        page=playlist.MAX_PAGES - 1,
        reach=lambda _: None,
    )

    assert more is False


def test_read_playlist_continuation_token_keeps_short_pages_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unavailable or duplicate entries cannot hide a real next page."""
    class Session(_Session):
        html = _html([("abcdefghijk", "First")], continuation="next")

    monkeypatch.setattr(playlist.requests, "Session", Session)

    videos, more = playlist.read_playlist(
        "https://www.youtube.com/playlist?list=PL1",
        page=0,
        reach=lambda _: None,
    )

    assert len(videos) == 1
    assert len(videos) < playlist.PAGE_SIZE
    assert more is True


def test_read_playlist_uses_a_bounded_continuation_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later page returns only its own videos, not the first page again."""
    class Session(_Session):
        def post(self, *_: object, **__: object) -> _Response:
            return _Response(
                "",
                {
                    "contents": [
                        {
                            "lockupViewModel": {
                                "contentId": "lmnopqrstuv",
                                "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                                "metadata": {
                                    "lockupMetadataViewModel": {
                                        "title": {"content": "Second"},
                                    }
                                },
                            }
                        }
                    ]
                },
            )

    Session.html = _html([("abcdefghijk", "First")], continuation="next")
    monkeypatch.setattr(playlist.requests, "Session", Session)

    videos, more = playlist.read_playlist(
        "https://www.youtube.com/playlist?list=PL1",
        page=1,
        reach=lambda _: None,
    )

    assert [(video.video_id, video.title) for video in videos] == [
        ("lmnopqrstuv", "Second")
    ]
    assert more is False


def test_read_playlist_uses_the_video_continuation_before_related_playlists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Related playlist shelves must not replace the video's next-page token."""
    class Session(_Session):
        token: str | None = None

        def post(self, *_: object, **kwargs: object) -> _Response:
            payload = kwargs["json"]
            assert isinstance(payload, dict)
            Session.token = payload["continuation"]
            return _Response(
                "",
                {
                    "contents": [
                        {
                            "lockupViewModel": {
                                "contentId": "lmnopqrstuv",
                                "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                                "metadata": {
                                    "lockupMetadataViewModel": {
                                        "title": {"content": "Second"},
                                    }
                                },
                            }
                        },
                        {"continuationCommand": {"token": "video-token"}},
                        {"continuationCommand": {"token": "related-token"}},
                    ]
                },
            )

    Session.html = _html([("abcdefghijk", "First")], continuation="video-token")
    monkeypatch.setattr(playlist.requests, "Session", Session)

    videos, more = playlist.read_playlist(
        "https://www.youtube.com/playlist?list=PL1",
        page=1,
        reach=lambda _: None,
    )

    assert [video.video_id for video in videos] == ["lmnopqrstuv"]
    assert Session.token == "video-token"
    # Available continuation tokens keep pagination open on short pages.
    assert more is True


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abcdefghijk",
        "https://www.youtube.com/playlist",
        "https://example.com/playlist?list=PL1",
    ],
)
def test_only_youtube_playlist_links_are_expanded(url: str) -> None:
    """A watch link or another host is not mistaken for a playlist."""
    assert playlist.playlist_id(url) is None
