"""Typed resource ledger with import/export hooks and change audit (GC-06).

A domain plugin registers its asset kinds (e.g. the integrations 8-class model); the
component owns CRUD, validation, the change log and CSV/Excel-shaped import rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..audit import AuditLog
from ..errors import LEDGER_INVALID, LoopError


@dataclass(frozen=True)
class Asset:
    id: str
    kind: str
    name: str
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "name": self.name, "attributes": dict(self.attributes)}


class Ledger:
    """In-memory typed asset registry keyed by asset id."""

    def __init__(self, *, kinds: tuple[str, ...] = (), audit: AuditLog | None = None) -> None:
        self.kinds = set(kinds)
        self.audit = audit
        self._assets: dict[str, Asset] = {}
        self._changes: list[dict[str, Any]] = []

    def register_kind(self, kind: str) -> None:
        if not kind:
            raise LoopError(LEDGER_INVALID, "asset kind must not be empty")
        self.kinds.add(kind)

    def upsert(self, asset: Asset) -> str:
        if asset.kind not in self.kinds:
            raise LoopError(LEDGER_INVALID, f"unregistered asset kind {asset.kind}")
        if not asset.id or not asset.name:
            raise LoopError(LEDGER_INVALID, "asset requires id and name")
        previous = self._assets.get(asset.id)
        self._assets[asset.id] = asset
        action = "update" if previous else "create"
        self._change(action, asset.id, {"kind": asset.kind, "name": asset.name})
        return action

    def get(self, asset_id: str) -> Asset | None:
        return self._assets.get(asset_id)

    def list(self, kind: str = "") -> tuple[Asset, ...]:
        if kind:
            return tuple(a for a in self._assets.values() if a.kind == kind)
        return tuple(self._assets.values())

    def remove(self, asset_id: str) -> bool:
        asset = self._assets.pop(asset_id, None)
        if asset is None:
            return False
        self._change("delete", asset_id, {"kind": asset.kind})
        return True

    def import_rows(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Batch import with a validation report (行号 + 错误), mirroring ."""
        report: dict[str, Any] = {"total": len(rows), "imported": 0, "errors": []}
        for line, row in enumerate(rows, start=1):
            try:
                self.upsert(
                    Asset(
                        id=str(row.get("id", "")),
                        kind=str(row.get("kind", "")),
                        name=str(row.get("name", "")),
                        attributes=dict(row.get("attributes") or {}),
                    )
                )
                report["imported"] += 1
            except LoopError as exc:
                report["errors"].append({"row": line, "code": exc.code, "message": exc.message})
        return report

    def export_rows(self) -> list[dict[str, Any]]:
        return [asset.to_dict() for asset in self._assets.values()]

    def changes(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._changes)

    def _change(self, action: str, asset_id: str, detail: dict[str, Any]) -> None:
        entry = {"action": action, "asset_id": asset_id, **detail}
        self._changes.append(entry)
        if self.audit is not None:
            self.audit.record(
                layer="ledger",
                action=f"asset:{action}",
                decision="allow",
                subject=asset_id,
                reason_code="OK",
                detail=detail,
            )
