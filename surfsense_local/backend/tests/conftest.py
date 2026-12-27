import os
import shutil
import tempfile
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

# Before the first import that reads settings: shared.queue opens its file at
# import time, and no test may write to the developer's own ~/.surfsense.
# A parallel worker inherits the folder its controller made, so it makes its
# own: every test empties the queue, and a shared file loses another's jobs.
os.environ["SURFSENSE_LOCAL_DATA_DIR"] = (
    tempfile.mkdtemp(prefix=f"surfsense-tests-{worker}-")
    if (worker := os.environ.get("PYTEST_XDIST_WORKER"))
    else os.environ.get("SURFSENSE_LOCAL_DATA_DIR")
    or tempfile.mkdtemp(prefix="surfsense-tests-")
)
os.environ.setdefault("SURFSENSE_LOCAL_SECRET", "test-secret")
# The licensing code is off in every release (ADR 0092) but kept, so its tests run it on;
# the off-mode tests unset this themselves.
os.environ.setdefault("SURFSENSE_LOCAL_LICENSING", "1")

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Engine

from api.main import create_app
from modules.embedding.bundled import BGE
from modules.embedding.lock import lock_index
from shared.config import get_storage_settings
from shared.db import (
    create_db_engine,
    create_session_factory,
    import_models,
)
from shared.migrations import upgrade_to_head
from shared.queue import ingest_queue, plugins_queue, studio_queue
from tests.first_party_sample import use_sample_first_party_list
from tests.office_stand_in import office_off

# A feature missing from Base.metadata is one the drift test cannot check.
import_models()

# Where the real embedding model might be: the staged pack `pnpm dev` points the
# app at, then the default data dir scripts/fetch_embedding_model.py writes to.
# Checking both means a checkout that has run either one exercises the real
# encoder instead of silently skipping.
_STAGED_MODELS = Path(__file__).resolve().parents[1] / "models"
_DEFAULT_MODELS = Path.home() / ".surfsense" / "models"
REAL_MODELS = next(
    (
        candidate
        for candidate in (_STAGED_MODELS, _DEFAULT_MODELS)
        if (candidate / "bge-small-en-v1.5" / "model_optimized.onnx").is_file()
    ),
    _DEFAULT_MODELS,
)


@pytest.fixture
async def client(engine: Engine) -> AsyncGenerator[AsyncClient, None]:
    """Drive a fresh app in-process, so tests never bind a port."""
    async with _client_over(engine) as async_client:
        yield async_client


@pytest.fixture
async def unlocked_client(
    unlocked_engine: Engine,
) -> AsyncGenerator[AsyncClient, None]:
    """The app before onboarding has chosen an embedder."""
    async with _client_over(unlocked_engine) as async_client:
        yield async_client


def _client_over(engine: Engine) -> AsyncClient:
    app = create_app()
    app.state.session_factory = create_session_factory(engine)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture(scope="session")
def migrated_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A database built the way a user's is, by migrations, once for every test to copy."""
    path = tmp_path_factory.mktemp("migrated") / "surfsense.db"
    engine = create_db_engine(path)
    upgrade_to_head(engine)
    # The last connection to close writes the log into the file that is copied.
    engine.dispose()
    return path


@pytest.fixture
def unlocked_engine(tmp_path: Path, migrated_database: Path) -> Engine:
    """A migrated database before onboarding has chosen an embedder."""
    path = tmp_path / "surfsense.db"
    shutil.copyfile(migrated_database, path)
    return create_db_engine(path)


@pytest.fixture
def engine(unlocked_engine: Engine) -> Engine:
    """A user's database once onboarding has fixed the bundled embedder."""
    with create_session_factory(unlocked_engine)() as session:
        lock_index(session, BGE)
        session.commit()
    return unlocked_engine


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point uploads at this test's own tree, and empty the queue it enqueues to.

    Both are process-wide: the settings object is cached, and Huey binds one
    file for the whole session, so leaving either shared would let one test see
    another's files and jobs.
    """
    monkeypatch.setattr(get_storage_settings(), "data_dir", tmp_path)
    ingest_queue.flush()
    studio_queue.flush()
    plugins_queue.flush()
    yield tmp_path
    ingest_queue.flush()
    studio_queue.flush()
    plugins_queue.flush()


@pytest.fixture(autouse=True)
def no_codes_held_back() -> Iterator[None]:
    """The job codes a run held back are recorded process-wide too: each test starts and
    ends with none, so no test's deferral is checked again in another's schedule."""
    from modules.jobs.packs.delivery.held_back import HELD_BACK

    HELD_BACK.release(HELD_BACK.held())
    yield
    HELD_BACK.release(HELD_BACK.held())


@pytest.fixture(autouse=True)
def no_schema_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Which models refuse a JSON schema is remembered process-wide too: each test starts
    with none, so one test's refusal never changes what another's model is sent."""
    from modules.llm.providers.openai_compatible import chat

    monkeypatch.setattr(chat, "_refuses_schema", set())


@pytest.fixture(autouse=True)
def test_pack_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """While tests run, the app trusts the test key for job packs besides the shipped keys, so
    a live test still installs a pack SurfSense signed."""
    from modules.jobs.packs import signature
    from tests.job_pack_samples import TEST_PACK_PUBLIC_KEY_HEX

    monkeypatch.setattr(
        signature,
        "PACK_PUBLIC_KEYS_HEX",
        (TEST_PACK_PUBLIC_KEY_HEX, *signature.PACK_PUBLIC_KEYS_HEX),
    )


@pytest.fixture(autouse=True)
def no_office_support(monkeypatch: pytest.MonkeyPatch) -> None:
    """Office support starts off in every test, whatever LibreOffice this machine has;
    a test of the Office path turns it on (tests/office_stand_in.py)."""
    office_off(monkeypatch)


@pytest.fixture(autouse=True)
def no_system_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scans and photos go to Docling, as the tests of Docling's readings expect,
    whatever OCR this machine has; a test of the system's OCR turns it on."""
    monkeypatch.setenv("SURFSENSE_LOCAL_SCAN_OCR", "off")


@pytest.fixture
def first_party_sample(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """One sample first-party plugin, `news`: the packaged list is empty."""
    return use_sample_first_party_list(monkeypatch, tmp_path / "first_party")


@pytest.fixture
def real_model(monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point the encoder at the model fetch_embedding_model.py downloaded, or skip."""
    onnx = REAL_MODELS / "bge-small-en-v1.5" / "model_optimized.onnx"
    if not onnx.is_file():
        pytest.skip("run scripts/fetch_embedding_model.py to exercise the real encoder")

    monkeypatch.setenv("SURFSENSE_LOCAL_MODELS_DIR", str(REAL_MODELS))
    yield REAL_MODELS


@pytest.fixture
def real_silero_vad(monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point voice activity at the model fetch_silero_vad.py staged, or skip."""
    from modules.llm.transcription.voice_activity.model_file import (
        SILERO_VAD,
        VAD_DIR_NAME,
    )

    models = next(
        (
            candidate
            for candidate in (_STAGED_MODELS, _DEFAULT_MODELS)
            if (candidate / VAD_DIR_NAME / SILERO_VAD.weights.name).is_file()
        ),
        None,
    )
    if models is None:
        pytest.skip("run scripts/fetch_silero_vad.py to exercise the real detector")
    monkeypatch.setenv("SURFSENSE_LOCAL_MODELS_DIR", str(models))
    return models / VAD_DIR_NAME / SILERO_VAD.weights.name
