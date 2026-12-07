import logging

from uvicorn.config import LOGGING_CONFIG

from api.access_log import ShareTokenFilter, access_log_config


def access_record(path: str) -> logging.LogRecord:
    """One uvicorn access line, as its logger sends it."""
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", path, "1.1", 404),
        None,
    )


def test_a_share_token_path_is_dropped_from_the_access_log() -> None:
    """The token is the capability, so its line never reaches the log."""
    keep = ShareTokenFilter()

    for path in (
        "/notebook/abc-DEF_123",
        "/public/notebooks/abc-DEF_123",
        "/public/notebooks/abc-DEF_123/files/primary?download=1",
        "/api/notebook/abc-DEF_123",
        "/API/Notebook/abc-DEF_123",
    ):
        assert keep.filter(access_record(path)) is False, path


def test_every_other_path_is_kept() -> None:
    """Only the share paths are dropped; ordinary routes still log."""
    keep = ShareTokenFilter()

    for path in (
        "/",
        "/api/health",
        "/api/documents",
        "/notebooks",
        "/public/notebook",
        "/api/public/notebooks",
    ):
        assert keep.filter(access_record(path)) is True, path


def test_a_record_of_another_shape_is_kept_rather_than_crashing() -> None:
    """A formatter may log without a path; the filter must not break it."""
    keep = ShareTokenFilter()

    assert keep.filter(
        logging.LogRecord(
            "uvicorn.access", logging.INFO, __file__, 1, "hello", (), None
        )
    )


def test_the_config_puts_the_filter_on_the_access_handler_only() -> None:
    """The filter goes on the access handler, and uvicorn's own config stays as it was."""
    config = access_log_config()

    assert config["handlers"]["access"]["filters"] == ["share_token"]
    assert "filters" not in LOGGING_CONFIG.get("handlers", {}).get("access", {})
    assert config["handlers"]["default"] == LOGGING_CONFIG["handlers"]["default"]
