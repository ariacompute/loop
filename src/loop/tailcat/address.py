"""tc... tunnel address parsing, out-of-band read/write and redaction.

A real address is a `tc` prefix + base64-encoded CBOR (server WireGuard public key, path-
discovery public key, optional PSK, DERP info). This module does not depend on a CBOR
library; it only does format validation, fingerprinting and out-of-band delivery, avoiding
reimplementing the binary encoding details in the PoC.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from ..errors import LoopError

ADDRESS_PATTERN = re.compile(r"^tc[0-9A-Za-z_\-=+/]{10,}$")
BAD_ADDRESS = "BAD_ADDRESS"


@dataclass(frozen=True)
class AddressInfo:
    raw: str
    fingerprint: str
    length: int

    def redacted(self) -> str:
        return f"tc:sha256:{self.fingerprint}…({self.length}B)"

    def to_dict(self) -> dict[str, object]:
        return {
            "redacted": self.redacted(),
            "fingerprint": self.fingerprint,
            "length": self.length,
        }


def parse(raw: str | None) -> AddressInfo:
    value = (raw or "").strip()
    if not value:
        raise LoopError(BAD_ADDRESS, "Tunnel address is empty", 400)
    if not ADDRESS_PATTERN.match(value):
        raise LoopError(BAD_ADDRESS, "Not a valid tc... tunnel address (expected tc prefix + base64)", 400)
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return AddressInfo(raw=value, fingerprint=digest, length=len(value))


def write_address(path: str | Path, address: str) -> Path:
    info = parse(address)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(info.raw + "\n", encoding="utf-8")
    return target


def read_address(path: str | Path) -> AddressInfo:
    target = Path(path)
    if not target.exists():
        raise LoopError(BAD_ADDRESS, f"Address file does not exist: {target}", 404)
    return parse(target.read_text(encoding="utf-8").strip())


def load_allowed_peers(path: str | Path) -> tuple[str, ...]:
    """Read the `--allow` public-key allow-list, one per line; ignore blank lines and # comments."""
    target = Path(path)
    if not target.exists():
        return ()
    peers: list[str] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        peers.append(item)
    return tuple(peers)
