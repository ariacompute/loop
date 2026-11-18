"""Tests for the plugin lifecycle state machine."""

from __future__ import annotations

import pytest

from loop.errors import PLUGIN_INVALID, LoopError
from loop.plugins.lifecycle import Lifecycle


def test_lifecycle_full_path():
    lc = Lifecycle("p1")
    assert lc.state == "registered"
    assert lc.discover() == "discovered"
    assert lc.load() == "loaded"
    assert lc.unload() == "unloaded"
    assert lc.transitions == ["registered", "discovered", "loaded", "unloaded"]


def test_lifecycle_invalid_transitions():
    lc = Lifecycle("p2")
    with pytest.raises(LoopError):
        lc.load()  # registered -> loaded not allowed
    lc.discover()
    with pytest.raises(LoopError):
        lc.discover()  # discovered -> discovered not allowed
    lc.load()
    with pytest.raises(LoopError):
        lc.load()
    lc.unload()
    with pytest.raises(LoopError):
        lc.discover()


def test_lifecycle_direct_unregister():
    lc = Lifecycle("p3")
    assert lc.unload() == "unloaded"


def test_lifecycle_can():
    lc = Lifecycle("p4")
    assert lc.can("discovered") is True
    assert lc.can("loaded") is False
    assert lc.can("unknown") is False
