"""tc... 隧道地址解析、带外读写与脱敏。

真实地址是 `tc` 前缀 + base64 编码的 CBOR（服务端 WireGuard 公钥、路径发现公钥、
可选 PSK、DERP 信息）。本模块不依赖 CBOR 库，只做格式校验、指纹与带外交付，
避免在 PoC 中复刻二进制编码细节。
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
        raise LoopError(BAD_ADDRESS, "隧道地址为空", 400)
    if not ADDRESS_PATTERN.match(value):
        raise LoopError(BAD_ADDRESS, "不是合法的 tc... 隧道地址（应为 tc 前缀 + base64）", 400)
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
        raise LoopError(BAD_ADDRESS, f"地址文件不存在：{target}", 404)
    return parse(target.read_text(encoding="utf-8").strip())


def load_allowed_peers(path: str | Path) -> tuple[str, ...]:
    """读取 `--allow` 公钥白名单，每行一个；忽略空行与 # 注释。"""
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
