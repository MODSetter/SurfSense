"""The local catalog service: the machine, the models folder, installs."""

import hashlib
import shutil
import threading
import time
from pathlib import Path

import httpx
import pytest

from modules.llm.catalog.local import service as service_module
from modules.llm.catalog.local.build import Build, BuildFile, FileRole
from modules.llm.catalog.local.install import disk_room
from modules.llm.catalog.local.install import download as download_module
from modules.llm.catalog.local.install.plan import InstallPlan, InstallRefusedError
from modules.llm.catalog.local.installs import projector_filename, read_installs
from modules.llm.catalog.local.manifest import load_local_manifest
from modules.llm.catalog.local.rows import Origin
from modules.llm.catalog.local.service import LocalCatalogService
from modules.llm.fit import BadgeLevel
from modules.llm.hardware import GpuStatus
from modules.llm.providers.types import DownloadProgress
from tests.unit.llm.gguf.build import BOOL, STRING, UINT32, array, gguf, kv

pytestmark = pytest.mark.unit


@pytest.fixture
def service(tmp_path: Path) -> LocalCatalogService:
    """The shipped manifest against an empty models folder."""
    return LocalCatalogService(
        load_local_manifest(), tmp_path / "models", tmp_path / "lib"
    )


def test_the_catalog_renders_before_anything_is_installed(service) -> None:
    """The catalog renders before anything is installed."""
    catalog = service.catalog()

    curated = [
        r for r in catalog.rows if r.origin is Origin.CURATED and r.engine == "llamacpp"
    ]
    assert curated
    # A badge names a verdict exactly when it warns.
    assert all(
        bool(b.badge.verdict) == (b.badge.level is not BadgeLevel.NONE)
        for r in curated
        for b in r.builds
    )
    assert not any(b.installed_as for r in curated for b in r.builds)


def test_a_missing_runtime_does_not_stop_the_catalog(service) -> None:
    """A missing runtime does not stop the catalog."""
    catalog = service.catalog()

    assert catalog.devices == ()
    assert catalog.rows


def test_every_curated_build_has_a_stable_opaque_id(service) -> None:
    """Keyed per build, not by list position: row order follows fit, which moves
    with what the machine has free between two calls."""

    def ids() -> dict[tuple[str, str], str]:
        return {
            (r.id, b.build.quantization): b.catalog_id
            for r in service.catalog().rows
            for b in r.builds
        }

    first, second = ids(), ids()
    assert first == second
    assert len(set(first.values())) == len(first)
    assert all("/" not in t and ".gguf" not in t for t in first.values())


def test_the_machine_is_probed_once_however_many_threads_ask(tmp_path) -> None:
    """The machine is probed once however many threads ask."""
    calls = []

    def slow_probe(_):
        time.sleep(0.2)
        calls.append(1)
        return []

    service = LocalCatalogService(
        load_local_manifest(),
        tmp_path,
        tmp_path,
        probe=slow_probe,
        os_gpu=lambda: False,
    )
    threads = [threading.Thread(target=service.inventory) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    assert len(calls) == 1


def test_a_broken_install_is_never_reported_as_a_machine_without_a_card(
    tmp_path,
) -> None:
    """A broken install is never reported as a machine without a card."""

    def no_runtime(_):
        raise OSError("no staged runtime")

    service = LocalCatalogService(
        load_local_manifest(), tmp_path, tmp_path, probe=no_runtime, os_gpu=lambda: True
    )

    catalog = service.catalog()

    assert catalog.gpu_status is GpuStatus.BROKEN_INSTALL
    assert catalog.devices == ()


# installing -----------------------------------------------------------------

WEIGHTS = b"GGUF-weights"
PROJECTOR = b"GGUF-projector"


def sha(data: bytes) -> str:
    """The hex digest a manifest pins a file by."""
    return hashlib.sha256(data).hexdigest()


def vision_build() -> Build:
    """Weights and a projector that sees, pinned to one commit."""
    return Build(
        "Q4_K_M",
        (
            BuildFile(
                FileRole.WEIGHTS,
                "gemma-Q4_K_M.gguf",
                len(WEIGHTS),
                sha(WEIGHTS),
                "g/gemma-GGUF",
                "r1",
            ),
            BuildFile(
                FileRole.PROJECTOR,
                "mmproj-F16.gguf",
                len(PROJECTOR),
                sha(PROJECTOR),
                "g/gemma-GGUF",
                "r1",
                {"clip.has_vision_encoder": True},
            ),
        ),
    )


@pytest.fixture
def fake_hub(monkeypatch):
    """Serve each file's bytes to the downloader, and record the URLs asked for."""
    asked: list[str] = []

    async def download(url, destination, *, sha256=None, transport=None):
        asked.append(url)
        data = PROJECTOR if "mmproj" in url else WEIGHTS
        if sha256 is not None and sha(data) != sha256:
            raise ValueError("checksum mismatch")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        yield DownloadProgress("complete", len(data), len(data))

    monkeypatch.setattr(download_module, "download_gguf", download)
    return asked


async def test_a_build_installs_as_its_whole_file_set_pinned_and_recorded(
    service, tmp_path, fake_hub
) -> None:
    """A build installs as its whole file set pinned and recorded."""
    plan = InstallPlan("gemma-Q4_K_M", vision_build(), "llamacpp")

    steps = [step async for step in service.install(plan)]

    models = tmp_path / "models"
    assert (models / "gemma-Q4_K_M.gguf").read_bytes() == WEIGHTS
    assert (models / projector_filename("gemma-Q4_K_M")).read_bytes() == PROJECTOR
    assert all("/resolve/r1/" in url for url in fake_hub)
    assert steps[-1].completed == len(WEIGHTS) + len(PROJECTOR)
    record = read_installs(models)["gemma-Q4_K_M"]
    assert record.projector == projector_filename("gemma-Q4_K_M")
    assert record.projector_gguf["clip.has_vision_encoder"] is True


@pytest.fixture
def cut_off_hub(monkeypatch):
    """Serve the weights, drop the connection on the projector once, then serve it."""
    asked: list[str] = []
    dropped = False

    async def download(url, destination, *, sha256=None, transport=None):
        nonlocal dropped
        asked.append(url)
        if "mmproj" in url and not dropped:
            dropped = True
            raise httpx.ReadError("connection dropped")
        data = PROJECTOR if "mmproj" in url else WEIGHTS
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        yield DownloadProgress("complete", len(data), len(data))

    monkeypatch.setattr(download_module, "download_gguf", download)
    return asked


async def test_an_install_cut_off_before_its_projector_is_recorded_as_unfinished(
    service, tmp_path, cut_off_hub
) -> None:
    """The weights landed under their final name, so with no record the build
    would read installed by name and load as text only. The record is written
    as each file lands and names what is still to come; the retry fetches only
    that, and the record is whole once it has."""
    plan = InstallPlan("gemma-Q4_K_M", vision_build(), "llamacpp")

    with pytest.raises(httpx.ReadError):
        [step async for step in service.install(plan)]

    models = tmp_path / "models"
    unfinished = read_installs(models)["gemma-Q4_K_M"]
    assert unfinished.weights == ("gemma-Q4_K_M.gguf",)
    assert unfinished.projector is None
    assert unfinished.pending == (projector_filename("gemma-Q4_K_M"),)

    asked_before = len(cut_off_hub)
    [step async for step in service.install(plan)]

    assert [url for url in cut_off_hub[asked_before:] if "mmproj" not in url] == []
    finished = read_installs(models)["gemma-Q4_K_M"]
    assert finished.projector == projector_filename("gemma-Q4_K_M")
    assert finished.pending == ()


async def test_an_image_build_lands_in_sd_servers_folder_not_llama_servers(
    tmp_path, fake_hub
) -> None:
    """llama-server lists every GGUF in its folder, so a diffusion file there
    would show up as a chat model that fails to load."""
    service = LocalCatalogService(
        load_local_manifest(),
        tmp_path / "models",
        tmp_path / "lib",
        images_dir=tmp_path / "images",
    )
    build = Build(
        "Q4_0",
        (
            BuildFile(
                FileRole.WEIGHTS,
                "v1-5-pruned_Q4_0.gguf",
                len(WEIGHTS),
                sha(WEIGHTS),
                "kostakoff/stable-diffusion-v1-5-GGUF",
                "r1",
            ),
        ),
    )
    plan = InstallPlan("v1-5-pruned_Q4_0", build, "sdcpp")

    [step async for step in service.install(plan)]

    images = tmp_path / "images"
    assert (images / "v1-5-pruned_Q4_0.gguf").read_bytes() == WEIGHTS
    assert not (tmp_path / "models" / "v1-5-pruned_Q4_0.gguf").exists()
    record = read_installs(images)["v1-5-pruned_Q4_0"]
    assert record.repo == "kostakoff/stable-diffusion-v1-5-GGUF"
    assert record.quantization == "Q4_0"
    assert read_installs(tmp_path / "models") == {}


async def test_a_file_that_does_not_match_its_hash_fails_the_install(
    service, fake_hub
) -> None:
    """A file that does not match its hash fails the install."""
    bad = Build(
        "Q4_K_M",
        (BuildFile(FileRole.WEIGHTS, "x-Q4_K_M.gguf", 3, "0" * 64, "r/x", "r1"),),
    )

    with pytest.raises(ValueError):
        [
            step
            async for step in service.install(InstallPlan("x-Q4_K_M", bad, "llamacpp"))
        ]


async def test_removing_a_model_takes_its_projector_with_it(
    service, tmp_path, fake_hub
) -> None:
    """Removing a model takes its projector with it."""
    plan = InstallPlan("gemma-Q4_K_M", vision_build(), "llamacpp")
    [step async for step in service.install(plan)]

    service.remove("gemma-Q4_K_M", engine="llamacpp")

    assert list((tmp_path / "models").glob("*.gguf")) == []
    assert read_installs(tmp_path / "models") == {}


# files models share ---------------------------------------------------------

VAE = b"safetensors-vae"
ENCODER = b"GGUF-text-encoder"


def diffusion_build(name: str) -> Build:
    """A diffusion model and the VAE and text encoder it runs with, each from
    its own repo, as sd.cpp's newer families ship. The hub serves a weights
    file as its own name's bytes."""
    weights = f"{name}-Q4_0.gguf".encode()
    return Build(
        "Q4_0",
        (
            BuildFile(
                FileRole.WEIGHTS,
                f"{name}-Q4_0.gguf",
                len(weights),
                sha(weights),
                f"q/{name}-GGUF",
                "r1",
            ),
            BuildFile(
                FileRole.TEXT_ENCODER,
                "Qwen3-4B-Q4_0.gguf",
                len(ENCODER),
                sha(ENCODER),
                "u/Qwen3-4B-GGUF",
                "r2",
            ),
            BuildFile(
                FileRole.VAE,
                "split_files/vae/ae.safetensors",
                len(VAE),
                sha(VAE),
                "c/vae",
                "r3",
            ),
        ),
    )


@pytest.fixture
def image_service(tmp_path: Path) -> LocalCatalogService:
    """The shipped manifest with sd-server's folder, as Electron hands it over."""
    return LocalCatalogService(
        load_local_manifest(),
        tmp_path / "models",
        tmp_path / "lib",
        images_dir=tmp_path / "images",
    )


@pytest.fixture
def hub_by_path(monkeypatch):
    """Serve each file's bytes by its name, and record the URLs asked for."""
    served = {"Qwen3-4B-Q4_0.gguf": ENCODER, "ae.safetensors": VAE}
    asked: list[str] = []

    async def download(url, destination, *, sha256=None, transport=None):
        asked.append(url)
        name = url.rsplit("/", 1)[-1]
        data = served.get(name, name.encode())
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        yield DownloadProgress("complete", len(data), len(data))

    monkeypatch.setattr(download_module, "download_gguf", download)
    return asked


async def test_a_file_two_models_share_lands_once_named_by_its_hash(
    image_service, tmp_path, hub_by_path
) -> None:
    """Two files called ae.safetensors from different repos never collide, and a
    VAE or text encoder several models use is downloaded once."""
    klein = diffusion_build("klein")
    zimage = diffusion_build("zimage")
    klein_plan = InstallPlan(klein.runtime_name, klein, "sdcpp")
    zimage_plan = InstallPlan(zimage.runtime_name, zimage, "sdcpp")

    [step async for step in image_service.install(klein_plan)]
    [step async for step in image_service.install(zimage_plan)]

    images = tmp_path / "images"
    vae = f"shared/{sha(VAE)[:12]}-ae.safetensors"
    encoder = f"shared/{sha(ENCODER)[:12]}-Qwen3-4B-Q4_0.gguf"
    assert (images / vae).read_bytes() == VAE
    assert (images / encoder).read_bytes() == ENCODER
    assert sum("ae.safetensors" in url for url in hub_by_path) == 1
    assert sum("Qwen3-4B" in url for url in hub_by_path) == 1
    for model_id in (klein.runtime_name, zimage.runtime_name):
        assert set(read_installs(images)[model_id].companions) == {vae, encoder}


async def test_deleting_a_model_keeps_the_files_another_still_uses(
    image_service, tmp_path, hub_by_path
) -> None:
    """A shared file goes with the last model that names it."""
    klein = diffusion_build("klein")
    zimage = diffusion_build("zimage")
    for build in (klein, zimage):
        [
            s
            async for s in image_service.install(
                InstallPlan(build.runtime_name, build, "sdcpp")
            )
        ]
    images = tmp_path / "images"
    vae = images / f"shared/{sha(VAE)[:12]}-ae.safetensors"

    image_service.remove(klein.runtime_name, engine="sdcpp")

    assert not (images / "klein-Q4_0.gguf").exists()
    assert vae.exists()

    image_service.remove(zimage.runtime_name, engine="sdcpp")

    assert not vae.exists()
    assert list((images / "shared").iterdir()) == []


async def test_a_file_already_on_disk_with_its_hash_is_not_fetched_again(
    image_service, tmp_path, hub_by_path
) -> None:
    """A file an install left behind before it failed counts once verified."""
    build = diffusion_build("klein")
    images = tmp_path / "images"
    (images / "shared").mkdir(parents=True)
    (images / f"shared/{sha(VAE)[:12]}-ae.safetensors").write_bytes(VAE)

    steps = [
        s
        async for s in image_service.install(
            InstallPlan(build.runtime_name, build, "sdcpp")
        )
    ]

    assert not any("ae.safetensors" in url for url in hub_by_path)
    assert steps[-1].completed == build.footprint_bytes


async def test_a_resumed_download_needs_room_only_for_what_is_left(
    image_service, tmp_path, monkeypatch
) -> None:
    """The bytes a `.part` holds are already off the disk's free space."""
    build = diffusion_build("klein")
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "klein-Q4_0.gguf.part").write_bytes(b"klein")
    free = disk_room.HEADROOM + build.footprint_bytes - len(b"klein")
    monkeypatch.setattr(
        disk_room, "disk_usage", lambda _: shutil._ntuple_diskusage(free, 0, free)
    )
    plan = InstallPlan(build.runtime_name, build, "sdcpp")

    assert await image_service.check(plan) == plan


def test_a_curated_id_resolves_to_its_pinned_build_without_a_check(service) -> None:
    """A curated id resolves to its pinned build without a check."""
    row = next(r for r in service.catalog().rows if r.id == "qwen3-4b")
    build = row.builds[0]

    plan = service.resolve_install(build.catalog_id)

    assert plan is not None
    assert plan.build == build.build
    assert not plan.needs_check
    assert service.resolve_install("never-minted") is None


MIB = 1024**2


def curated_plan(service: LocalCatalogService, row_id: str) -> InstallPlan:
    """The row's leading build, resolved the way the install route does it."""
    row = next(r for r in service.catalog().rows if r.id == row_id)
    plan = service.resolve_install(row.builds[0].catalog_id)
    assert plan is not None
    return plan


async def test_a_curated_build_that_will_not_fit_is_refused_before_download(
    service, monkeypatch, fake_hub
) -> None:
    """The screen's disabled Download is not the only thing in the way: a plan
    that reaches the route from anywhere else is priced from its committed
    shape and refused as a searched build is, before any bytes move."""
    monkeypatch.setattr(service_module, "available_bytes", lambda: 256 * MIB)
    plan = curated_plan(service, "qwen3.8-27b")

    with pytest.raises(InstallRefusedError, match="too big") as refused:
        await service.check(plan)
    assert refused.value.code == "too_big"

    assert fake_hub == []


async def test_a_curated_build_that_merely_spills_installs_with_no_confirmation(
    service, monkeypatch
) -> None:
    """Only TOO_BIG blocks. A build that runs slower is the user's to choose,
    and refusing it would make a working model unreachable."""
    monkeypatch.setattr(service_module, "available_bytes", lambda: 64 * 1024 * MIB)
    plan = curated_plan(service, "qwen3-0.6b")

    assert await service.check(plan) == plan


def header(architecture: str = "qwen3", *, too_big: bool = False) -> bytes:
    """A chat model header, or one too big for any machine."""
    blocks = 4000 if too_big else 28
    return gguf(
        [
            kv("general.architecture", STRING, architecture),
            kv(f"{architecture}.block_count", UINT32, blocks),
            kv(f"{architecture}.embedding_length", UINT32, 1024),
            kv(f"{architecture}.attention.head_count_kv", UINT32, 8),
            kv(f"{architecture}.attention.key_length", UINT32, 128),
            kv(f"{architecture}.attention.value_length", UINT32, 128),
            kv(f"{architecture}.context_length", UINT32, 40960),
            array("tokenizer.ggml.tokens", STRING, ["a", "b"]),
        ]
    )


_REAL = httpx.AsyncClient


def serve(monkeypatch, body: bytes, projector: bytes | None = None) -> None:
    """Point every client the service opens at fixed header bytes."""

    def answer(request: httpx.Request) -> httpx.Response:
        if "mmproj" in request.url.path and projector is not None:
            return httpx.Response(206, content=projector)
        return httpx.Response(206, content=body)

    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **_: _REAL(transport=httpx.MockTransport(answer))
    )


def searched(build: Build, tag: str | None = None) -> InstallPlan:
    """A searched build that still needs its exact check."""
    return InstallPlan("m", build, "llamacpp", needs_check=True, pipeline_tag=tag)


TEXT = Build(
    "Q4_K_M",
    (BuildFile(FileRole.WEIGHTS, "m-Q4_K_M.gguf", 1_000, "a" * 64, "r/m", "s"),),
)


async def test_a_searched_build_is_read_exactly_before_it_downloads(
    service, monkeypatch
) -> None:
    """A searched build is read exactly before it downloads."""
    serve(monkeypatch, header())

    checked = await service.check(searched(TEXT))

    assert not checked.needs_check


async def test_a_searched_build_that_cannot_chat_is_refused_before_download(
    service, monkeypatch
) -> None:
    """A searched build that cannot chat is refused before download."""
    serve(monkeypatch, header("nomic-bert"))

    with pytest.raises(InstallRefusedError, match="search") as refused:
        await service.check(searched(TEXT))
    # The classifier's own sentence, under the classifier's code.
    assert refused.value.code == "embedder"


async def test_a_searched_file_that_is_not_a_model_is_refused(
    service, monkeypatch
) -> None:
    """An importance matrix is a valid GGUF file and nothing a runtime loads."""
    serve(monkeypatch, gguf([kv("general.type", STRING, "imatrix")]))

    with pytest.raises(InstallRefusedError, match="not a model") as refused:
        await service.check(searched(TEXT))
    assert refused.value.code == "not_a_model"


async def test_a_build_for_an_engine_this_app_has_no_folder_for_is_refused(
    service,
) -> None:
    """The fixture's app ships no image runtime, so nothing can land."""
    plan = InstallPlan("sd-1.5-Q4_0", TEXT, "sdcpp")

    with pytest.raises(InstallRefusedError, match="cannot run") as refused:
        [step async for step in service.install(plan)]
    assert refused.value.code == "no_engine"


async def test_a_searched_build_too_big_for_the_machine_is_refused(
    service, monkeypatch
) -> None:
    """A searched build too big for the machine is refused."""
    serve(monkeypatch, header(too_big=True))
    huge = Build(
        "Q4_K_M",
        (BuildFile(FileRole.WEIGHTS, "m-Q4_K_M.gguf", 10**15, "a" * 64, "r/m", "s"),),
    )

    with pytest.raises(InstallRefusedError, match="too big") as refused:
        await service.check(searched(huge))
    assert refused.value.code == "too_big"


async def test_a_projector_that_does_not_belong_is_dropped_by_the_check(
    service, monkeypatch
) -> None:
    """A projector that does not belong is dropped by the check."""
    wrong = gguf(
        [
            kv("general.type", STRING, "mmproj"),
            kv("clip.has_vision_encoder", BOOL, True),
            kv("clip.vision.projection_dim", UINT32, 9999),
        ]
    )
    serve(monkeypatch, header(), projector=wrong)
    build = Build(
        "Q4_K_M",
        (
            *TEXT.files,
            BuildFile(FileRole.PROJECTOR, "mmproj-F16.gguf", 50, "b" * 64, "r/m", "s"),
        ),
    )

    checked = await service.check(searched(build))

    assert checked.build.projector is None


def test_startup_records_image_models_the_old_list_downloaded(tmp_path) -> None:
    """They keep working where they lie: installed, selectable, deletable."""
    images = tmp_path / "images"
    images.mkdir()
    (tmp_path / "models").mkdir()  # Electron creates it before the API starts
    (images / "sd15-q4_0.gguf").write_bytes(WEIGHTS)
    service = LocalCatalogService(
        load_local_manifest(), tmp_path / "models", tmp_path / "lib", images_dir=images
    )

    service.warm()

    record = read_installs(images)["v1-5-pruned_Q4_0"]
    assert record.weights == ("sd15-q4_0.gguf",)
    image = service.sdcpp.installed_image("v1-5-pruned_Q4_0")
    assert image is not None and image.files == (("-m", "sd15-q4_0.gguf"),)


def test_a_recorded_image_model_is_not_recorded_again(tmp_path) -> None:
    """A later start finds the record and leaves it as it was."""
    images = tmp_path / "images"
    images.mkdir()
    (tmp_path / "models").mkdir()  # Electron creates it before the API starts
    (images / "sd15-q4_0.gguf").write_bytes(WEIGHTS)
    service = LocalCatalogService(
        load_local_manifest(), tmp_path / "models", tmp_path / "lib", images_dir=images
    )
    service.warm()
    first = (images / "installs.json").read_text()

    service.warm()

    assert (images / "installs.json").read_text() == first


def test_startup_writes_the_audio_config_from_what_is_installed(tmp_path) -> None:
    """Electron starts audio.cpp's server from this file, so a start heals one
    that is stale or missing, whatever wrote it last."""
    import json

    from modules.llm.catalog.local.installs import InstalledBuild, record_install

    audio = tmp_path / "audio"
    audio.mkdir()
    (tmp_path / "models").mkdir()  # Electron creates it before the API starts
    (audio / "kokoro-82m-q8_0.gguf").write_bytes(WEIGHTS)
    record_install(
        audio,
        InstalledBuild(
            model_id="kokoro-82m-q8_0",
            repo="audio-cpp/audio.cpp-gguf",
            revision="0a104324546d2622985e3c676a4b5550cc772127",
            quantization="Q8_0",
            weights=("kokoro-82m-q8_0.gguf",),
        ),
    )
    (audio / "server.json").write_text(
        '{"lazy_load": true, "models": [{"id": "gone"}]}'
    )
    service = LocalCatalogService(
        load_local_manifest(), tmp_path / "models", tmp_path / "lib", audio_dir=audio
    )

    service.warm()

    config = json.loads((audio / "server.json").read_text())
    assert [(m["id"], m["family"]) for m in config["models"]] == [
        ("kokoro-82m-q8_0", "kokoro_tts")
    ]
