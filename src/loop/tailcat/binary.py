"""tailcat binary location and version assertion.

Hard convention: on version mismatch or absence, raise immediately; never silently downgrade.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings
from ..errors import TAILCAT_MISSING, TAILCAT_VERSION_MISMATCH, LoopError


@dataclass(frozen=True)
class BinaryProbe:
    path: str | None
    found: bool
    executable: bool
    version: str | None
    matches: bool
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "found": self.found,
            "executable": self.executable,
            "version": self.version,
            "matches": self.matches,
            "message": self.message,
        }


def resolve_path(settings: Settings) -> Path:
    path = Path(settings.tailcat_bin)
    if not path.is_absolute():
        path = Path.cwd() / path
    return path


def locate(settings: Settings) -> str | None:
    path = resolve_path(settings)
    if path.exists() and os.access(path, os.X_OK):
        return str(path)
    return shutil.which("tailcat")


def read_version(path: str, timeout: float = 5.0) -> str | None:
    for args in (["version"], ["--version"], ["-version"]):
        try:
            result = subprocess.run(
                [path, *args], capture_output=True, text=True, timeout=timeout
            )
        except (OSError, subprocess.SubprocessError):
            continue
        output = f"{result.stdout or ''}\n{result.stderr or ''}".strip()
        if result.returncode == 0 and output:
            return output.splitlines()[0][:200]
    return None


def probe(settings: Settings) -> BinaryProbe:
    path = locate(settings)
    if path is None:
        return BinaryProbe(
            path=str(resolve_path(settings)),
            found=False,
            executable=False,
            version=None,
            matches=False,
            message="tailcat binary not found; run bash scripts/bootstrap.sh or set LOOP_TAILCAT_BIN",
        )
    if not os.access(path, os.X_OK):
        return BinaryProbe(path, True, False, None, False, "tailcat is not executable; check permissions")

    version = read_version(path)
    expected = settings.tailcat_version_prefix
    matches = bool(version and expected and version.strip().startswith(expected))
    message = "Version matches" if matches else f"Version does not match expected prefix {expected!r} (actual {version!r})"
    return BinaryProbe(path, True, True, version, matches, message)


def require(settings: Settings) -> str:
    """Return a usable binary path, or raise a recoverable error."""
    result = probe(settings)
    if not result.found:
        raise LoopError(TAILCAT_MISSING, result.message, 503)
    if not result.executable:
        raise LoopError(TAILCAT_MISSING, result.message, 503)
    if not result.matches:
        raise LoopError(
            TAILCAT_VERSION_MISMATCH,
            f"{result.message}; install the pinned v0.8.0 binary via bash scripts/fetch-tailcat.sh "
            f"(LOOP_TAILCAT_REF={settings.tailcat_ref})",
            503,
        )
    assert result.path is not None
    return result.path
