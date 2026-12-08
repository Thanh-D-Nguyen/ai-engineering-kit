"""Agent Adapter interfaces and registry."""

from __future__ import annotations

from aek.adapters.antigravity import AntigravityAdapter
from aek.adapters.base import Adapter, Diagnostic
from aek.adapters.claude_code import ClaudeCodeAdapter
from aek.adapters.codex import CodexAdapter
from aek.adapters.copilot import CopilotAdapter
from aek.adapters.generic import GenericAdapter
from aek.core.config import ProjectConfig

ADAPTERS: dict[str, type[Adapter]] = {
    "antigravity": AntigravityAdapter,
    "claude-code": ClaudeCodeAdapter,
    "codex": CodexAdapter,
    "copilot": CopilotAdapter,
    "generic": GenericAdapter,
}
SUPPORTED_ADAPTERS: tuple[str, ...] = tuple(ADAPTERS.keys())


def get_adapter(name: str) -> Adapter:
    """Instantiate a registered adapter by name."""
    cls = ADAPTERS.get(name)
    if cls is None:
        supported = ", ".join(sorted(ADAPTERS))
        raise ValueError(f"Unknown adapter '{name}'. Supported MVP adapters: {supported}")
    return cls()


def all_adapters() -> list[Adapter]:
    """Return instances of all registered MVP adapters."""
    return [cls() for cls in ADAPTERS.values()]



def capability_errors(config: ProjectConfig) -> list[Diagnostic]:
    """Identify unsupported project requirements before applying adapter changes."""
    errors: list[Diagnostic] = []
    for name in config.adapters:
        capabilities = get_adapter(name).capabilities()
        for required in config.raw.get("required_adapter_capabilities", []):
            if getattr(capabilities, required) != "supported":
                errors.append(Diagnostic(
                    "error", f"{name}:capabilities",
                    f"Adapter '{name}' cannot provide required capability '{required}'. "
                    "Choose a supporting adapter or revise required_adapter_capabilities.",
                ))
    return errors
