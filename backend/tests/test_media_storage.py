from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from coframe_backend.config import Settings
from coframe_backend.media.errors import MediaError
from coframe_backend.media.storage import MediaStorage, safe_display_name, sha256_file


def _settings(root: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        media_root=root / "dev-media",
        media_test_root=root / "test-media",
        media_quota_gib=1,
        media_min_free_gib=1,
    )


def test_stage_commit_and_physical_deduplication() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        sources = root / "sources"
        sources.mkdir()
        source = sources / "clip.bin"
        source.write_bytes(b"synthetic-media-content" * 1000)
        storage = MediaStorage(_settings(root))

        first_staged = storage.stage(source)
        first = storage.commit(first_staged, "mp4")
        second_staged = storage.stage(source)
        second = storage.commit(second_staged, "mp4")

        assert first.object_key == second.object_key
        assert first.path == second.path
        assert storage.iter_object_paths() == [first.path]
        assert first.sha256 == sha256_file(source)


def test_unsafe_paths_and_reparse_sources_are_rejected() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        storage = MediaStorage(_settings(root))
        with pytest.raises(MediaError, match="Unsafe storage object key"):
            storage.resolve_object_path("../escape.mp4")

        inside = storage.root / "inside.mp4"
        inside.write_bytes(b"data")
        with pytest.raises(MediaError, match="outside the controlled media root"):
            storage.stage(inside)


def test_symlink_source_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        storage = MediaStorage(_settings(root))
        source = root / "source.mp4"
        source.write_bytes(b"data")
        monkeypatch.setattr(Path, "is_symlink", lambda value: value == source)

        with pytest.raises(MediaError, match="symlink or reparse point"):
            storage.stage(source)


def test_quota_and_minimum_free_space_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        storage = MediaStorage(_settings(root))
        monkeypatch.setattr(storage, "used_bytes", lambda: 1024**3)
        with pytest.raises(MediaError, match="quota"):
            storage.check_capacity(1)

        monkeypatch.setattr(storage, "used_bytes", lambda: 0)
        monkeypatch.setattr(
            "coframe_backend.media.storage.shutil.disk_usage",
            lambda _: SimpleNamespace(free=1024**3),
        )
        with pytest.raises(MediaError, match="free disk space"):
            storage.check_capacity(1)


def test_concurrent_commit_produces_one_physical_file() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        sources = root / "sources"
        sources.mkdir()
        source = sources / "same.bin"
        source.write_bytes(b"same-content" * 1000)
        storage = MediaStorage(_settings(root))

        def commit_once() -> str:
            staged = storage.stage(source)
            return storage.commit(staged, "mp4").object_key

        with ThreadPoolExecutor(max_workers=2) as executor:
            keys = list(executor.map(lambda _: commit_once(), range(2)))

        assert keys[0] == keys[1]
        assert len(storage.iter_object_paths()) == 1


def test_display_name_never_contains_a_path() -> None:
    assert safe_display_name(r"..\private\clip.mp4") == "clip.mp4"
    assert "\x00" not in safe_display_name("bad\x00name.mp4")


def test_source_size_limit_is_enforced() -> None:
    with TemporaryDirectory(dir=Path.cwd() / ".tools") as directory:
        root = Path(directory)
        source = root / "too-large.mp4"
        source.write_bytes(b"x" * 101)
        settings = _settings(root).model_copy(update={"media_max_file_bytes": 100})
        with pytest.raises(MediaError) as caught:
            MediaStorage(settings).stage(source)
        assert caught.value.code == "SOURCE_TOO_LARGE"
