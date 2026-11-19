"""File-authoritative harness version and experience storage.

The workspace directory is the source of truth; the storage SPI only indexes
it. Writes use a temporary file plus ``replace`` so a crash cannot leave a
partially written component.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..errors import HARNESS_INVALID, HARNESS_NOT_FOUND, LoopError
from .components import (
    BASE_VERSION,
    COMPONENT_FILES,
    COMPONENT_IDS,
    DEFAULT_COMPONENT_CONTENT,
    DEFAULT_MAX_CHARS,
    Harness,
    validate_content,
)

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
CURRENT_FILE = "current.json"
MANIFEST_FILE = "manifest.json"
EXPERIENCE_FILE = "EXPERIENCE.md"


def safe_name(value: str) -> str:
    """Reject absolute paths, traversal and unusual names before touching disk."""
    if not isinstance(value, str) or not _SAFE_NAME.fullmatch(value) or ".." in value:
        raise LoopError(HARNESS_INVALID, "unsafe harness name", 400, {"name": str(value)[:80]})
    return value


def atomic_write(path: Path, text: str) -> None:
    """Write text atomically, creating parent directories as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


class HarnessStore:
    """Filesystem store for base, versions and the experience library."""

    def __init__(self, root: str | Path, *, max_chars: int = DEFAULT_MAX_CHARS) -> None:
        self.root = Path(root)
        self.base_dir = self.root / "base"
        self.versions_dir = self.root / "versions"
        self.library_dir = self.root / "library"
        self.max_chars = max_chars

    def load_base(self) -> Harness:
        """Load the base harness, falling back to built-in seed text."""
        components: dict[str, str] = {}
        for name in COMPONENT_IDS:
            path = self.base_dir / COMPONENT_FILES[name]
            content = path.read_text(encoding="utf-8") if path.is_file() else DEFAULT_COMPONENT_CONTENT[name]
            components[name] = validate_content(name, content, max_chars=self.max_chars)
        version = BASE_VERSION
        manifest = self.base_dir / MANIFEST_FILE
        if manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (ValueError, UnicodeError) as exc:
                raise LoopError(HARNESS_INVALID, "harness base manifest is not valid JSON") from exc
            if not isinstance(data, dict):
                raise LoopError(HARNESS_INVALID, "harness base manifest must be an object")
            candidate = data.get("version", BASE_VERSION)
            if not isinstance(candidate, str) or not candidate:
                raise LoopError(HARNESS_INVALID, "harness base manifest version is invalid")
            version = safe_name(candidate)
        return Harness(version=version, components=components)

    def save_version(self, harness: Harness) -> str:
        """Persist a harness under its version label and return the label."""
        version = safe_name(harness.version)
        target = self.versions_dir / version
        target.mkdir(parents=True, exist_ok=True)
        for name in COMPONENT_IDS:
            content = validate_content(name, harness.components[name], max_chars=self.max_chars)
            atomic_write(target / COMPONENT_FILES[name], content)
        return version

    def load_version(self, version: str) -> Harness:
        """Load a stored version by label."""
        safe_name(version)
        target = self.versions_dir / version
        if not target.is_dir():
            raise LoopError(HARNESS_NOT_FOUND, "harness version not found", 404, {"version": version})
        components: dict[str, str] = {}
        for name in COMPONENT_IDS:
            path = target / COMPONENT_FILES[name]
            if not path.is_file():
                raise LoopError(HARNESS_NOT_FOUND, "harness component file not found", 404, {"component": name})
            components[name] = validate_content(
                name, path.read_text(encoding="utf-8"), max_chars=self.max_chars
            )
        return Harness(version=version, components=components)

    def list_versions(self) -> tuple[str, ...]:
        """List stored version labels in stable order."""
        if not self.versions_dir.is_dir():
            return ()
        return tuple(sorted(item.name for item in self.versions_dir.iterdir() if item.is_dir()))

    def current_version(self) -> str | None:
        """Return the promoted version label, if any."""
        path = self.versions_dir / CURRENT_FILE
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError) as exc:
            raise LoopError(HARNESS_INVALID, "harness current pointer is not valid JSON") from exc
        if not isinstance(data, dict):
            raise LoopError(HARNESS_INVALID, "harness current pointer must be an object")
        version = data.get("version")
        if version is None:
            return None
        if not isinstance(version, str):
            raise LoopError(HARNESS_INVALID, "harness current pointer version is invalid")
        return safe_name(version)

    def set_current(self, version: str) -> str:
        """Promote a stored version to current, validating that it exists."""
        safe_name(version)
        if not (self.versions_dir / version).is_dir():
            raise LoopError(HARNESS_NOT_FOUND, "harness version not found", 404, {"version": version})
        atomic_write(self.versions_dir / CURRENT_FILE, json.dumps({"version": version}, ensure_ascii=False) + "\n")
        return version

    def write_experience(self, text: str) -> Path:
        """Append-free, atomic replacement of the experience library file."""
        if not isinstance(text, str):
            raise LoopError(HARNESS_INVALID, "experience text must be text")
        path = self.library_dir / EXPERIENCE_FILE
        atomic_write(path, text)
        return path

    def read_experience(self) -> str:
        """Read the experience library, returning empty text when absent."""
        path = self.library_dir / EXPERIENCE_FILE
        return path.read_text(encoding="utf-8") if path.is_file() else ""
