"""Harness² self-optimization subsystem.

The model stays frozen; only the eight editable harness components change.
See ``docs/architecture.md`` for the full data flow.
"""

from .components import (
    ALL_COMPONENTS,
    BASE_VERSION,
    COMPONENT_FILES,
    COMPONENT_IDS,
    DEFAULT_COMPONENT_CONTENT,
    DEFAULT_MAX_CHARS,
    Harness,
    HarnessPatch,
    build_harness,
    validate_content,
)
from .engine import (
    HarnessEngine,
    OptimizationRequest,
    OptimizationRun,
    RoundRecord,
    adoption_envelope,
)
from .executor import (
    Disagreement,
    ExecutionEvidence,
    Executor,
    MockExecutor,
    Prediction,
    Sample,
    Task,
    evaluate,
    is_improvement,
)
from .improvements import compose, propose, reflect, resolve_conflicts, validate_patches
from .library import (
    ExperienceEntry,
    ExperienceIndexer,
    append_experience,
    parse_experience,
    read_entries,
    render_experience,
    retrieve,
)
from .llm import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    MockProvider,
    OpenAICompatibleProvider,
    PROVIDERS,
    PROVIDER_MOCK,
    PROVIDER_OPENAI,
    build_provider,
)
from .versions import HarnessStore, atomic_write, safe_name

__all__ = [
    "ALL_COMPONENTS",
    "BASE_VERSION",
    "COMPONENT_FILES",
    "COMPONENT_IDS",
    "DEFAULT_COMPONENT_CONTENT",
    "DEFAULT_MAX_CHARS",
    "Disagreement",
    "ExecutionEvidence",
    "Executor",
    "ExperienceEntry",
    "ExperienceIndexer",
    "Harness",
    "HarnessEngine",
    "HarnessPatch",
    "HarnessStore",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "MockExecutor",
    "MockProvider",
    "OpenAICompatibleProvider",
    "OptimizationRequest",
    "OptimizationRun",
    "PROVIDERS",
    "PROVIDER_MOCK",
    "PROVIDER_OPENAI",
    "Prediction",
    "RoundRecord",
    "Sample",
    "Task",
    "adoption_envelope",
    "append_experience",
    "atomic_write",
    "build_harness",
    "build_provider",
    "compose",
    "evaluate",
    "is_improvement",
    "parse_experience",
    "propose",
    "read_entries",
    "reflect",
    "render_experience",
    "resolve_conflicts",
    "retrieve",
    "safe_name",
    "validate_content",
    "validate_patches",
]
