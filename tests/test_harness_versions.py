"""Tests for file-authoritative harness version storage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from loop.errors import HARNESS_INVALID, HARNESS_NOT_FOUND, LoopError
from loop.harness import HarnessStore, atomic_write, safe_name
from loop.harness.components import COMPONENT_FILES, DEFAULT_COMPONENT_CONTENT, build_harness


def test_safe_name() -> None:
    assert safe_name("h-v1_2.3") == "h-v1_2.3"
    for value in ("", "../escape", "/abs", "a/b", 12, "x" * 129):
        with pytest.raises(LoopError) as exc:
            safe_name(value)  # type: ignore[arg-type]
        assert exc.value.code == HARNESS_INVALID


def test_atomic_write(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "file.md"
    atomic_write(target, "content")
    assert target.read_text(encoding="utf-8") == "content"
    assert not target.with_name(".file.md.tmp").exists()


def test_load_base_fallback(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness")
    harness = store.load_base()
    assert harness.version == "base"
    assert harness.components == DEFAULT_COMPONENT_CONTENT


def test_load_base_from_files_and_manifest(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness")
    store.base_dir.mkdir(parents=True)
    for name, filename in COMPONENT_FILES.items():
        (store.base_dir / filename).write_text(f"{name} seed\n", encoding="utf-8")
    (store.base_dir / "manifest.json").write_text(json.dumps({"version": "seed-1"}), encoding="utf-8")
    harness = store.load_base()
    assert harness.version == "seed-1"
    assert harness.components["memory"] == "memory seed\n"


@pytest.mark.parametrize(
    "content",
    ["{not json", json.dumps([]), json.dumps({"version": ""}), json.dumps({"version": "../bad"})],
)
def test_load_base_bad_manifest(tmp_path: Path, content: str) -> None:
    store = HarnessStore(tmp_path / "harness")
    store.base_dir.mkdir(parents=True)
    (store.base_dir / "manifest.json").write_text(content, encoding="utf-8")
    with pytest.raises(LoopError) as exc:
        store.load_base()
    assert exc.value.code == HARNESS_INVALID


def test_save_load_list_versions(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness")
    assert store.list_versions() == ()
    harness = build_harness("h-1")
    assert store.save_version(harness) == "h-1"
    assert store.list_versions() == ("h-1",)
    loaded = store.load_version("h-1")
    assert loaded.digest() == harness.digest()
    with pytest.raises(LoopError) as exc:
        store.load_version("missing")
    assert exc.value.code == HARNESS_NOT_FOUND
    (store.versions_dir / "h-1" / COMPONENT_FILES["memory"]).unlink()
    with pytest.raises(LoopError) as exc:
        store.load_version("h-1")
    assert exc.value.code == HARNESS_NOT_FOUND


def test_save_version_rejects_bad_content(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness", max_chars=20)
    with pytest.raises(LoopError) as exc:
        store.save_version(build_harness("h-1"))
    assert exc.value.code == HARNESS_INVALID


def test_current_version(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness")
    assert store.current_version() is None
    store.save_version(build_harness("h-1"))
    assert store.set_current("h-1") == "h-1"
    assert store.current_version() == "h-1"
    with pytest.raises(LoopError) as exc:
        store.set_current("missing")
    assert exc.value.code == HARNESS_NOT_FOUND
    current = store.versions_dir / "current.json"
    current.write_text(json.dumps({"version": None}), encoding="utf-8")
    assert store.current_version() is None
    current.write_text("{bad", encoding="utf-8")
    with pytest.raises(LoopError):
        store.current_version()
    current.write_text("[]", encoding="utf-8")
    with pytest.raises(LoopError):
        store.current_version()
    current.write_text(json.dumps({"version": 1}), encoding="utf-8")
    with pytest.raises(LoopError):
        store.current_version()


def test_experience_file(tmp_path: Path) -> None:
    store = HarnessStore(tmp_path / "harness")
    assert store.read_experience() == ""
    path = store.write_experience("# notes\n")
    assert path.read_text(encoding="utf-8") == "# notes\n"
    assert store.read_experience() == "# notes\n"
    with pytest.raises(LoopError):
        store.write_experience(1)  # type: ignore[arg-type]
