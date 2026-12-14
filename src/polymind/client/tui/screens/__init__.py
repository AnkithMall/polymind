"""TUI pages."""

from polymind.client.tui.screens.agent import AgentScreen
from polymind.client.tui.screens.confidence import ConfidenceScreen
from polymind.client.tui.screens.config import ConfigScreen
from polymind.client.tui.screens.console import ConsoleScreen
from polymind.client.tui.screens.diagnostics import DiagnosticsScreen
from polymind.client.tui.screens.hardware import HardwareScreen
from polymind.client.tui.screens.home import HomeScreen
from polymind.client.tui.screens.library import LibraryScreen
from polymind.client.tui.screens.model import ModelScreen
from polymind.client.tui.screens.pipeline import PipelineScreen
from polymind.client.tui.screens.runtime import RuntimeScreen
from polymind.client.tui.screens.skills import SkillsScreen

__all__ = [
    "AgentScreen",
    "ConfidenceScreen",
    "ConfigScreen",
    "ConsoleScreen",
    "DiagnosticsScreen",
    "HardwareScreen",
    "HomeScreen",
    "LibraryScreen",
    "ModelScreen",
    "PipelineScreen",
    "RuntimeScreen",
    "SkillsScreen",
]
