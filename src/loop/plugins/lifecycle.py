"""Plugin lifecycle state machine with lazy loading (solution §2.4)."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..errors import PLUGIN_INVALID, LoopError

REGISTERED = "registered"
DISCOVERED = "discovered"
LOADED = "loaded"
UNLOADED = "unloaded"

LifecycleState = str

_ALLOWED: dict[str, frozenset[str]] = {
    REGISTERED: frozenset({DISCOVERED, UNLOADED}),
    DISCOVERED: frozenset({LOADED, UNLOADED}),
    LOADED: frozenset({UNLOADED}),
    UNLOADED: frozenset(),
}


@dataclass
class Lifecycle:
    plugin_id: str
    state: LifecycleState = REGISTERED
    transitions: list[str] = field(default_factory=lambda: [REGISTERED])

    def can(self, target: LifecycleState) -> bool:
        return target in _ALLOWED.get(self.state, frozenset())

    def discover(self) -> LifecycleState:
        return self._to(DISCOVERED, "discover")

    def load(self) -> LifecycleState:
        return self._to(LOADED, "load")

    def unload(self) -> LifecycleState:
        return self._to(UNLOADED, "unload")

    def _to(self, target: LifecycleState, action: str) -> LifecycleState:
        if not self.can(target):
            raise LoopError(PLUGIN_INVALID, f"cannot {action} plugin from state {self.state}")
        self.state = target
        self.transitions.append(target)
        return target
