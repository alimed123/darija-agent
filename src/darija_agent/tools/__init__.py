"""Built-in tools."""

from darija_agent.tools.base import Tool, ToolContext, ToolError, ToolRegistry, ToolResult
from darija_agent.tools.calculator import CalculatorTool
from darija_agent.tools.currency import CurrencyTool
from darija_agent.tools.dates import DateTool
from darija_agent.tools.http import FixtureHttp, HttpError, LiveHttp, RecordingHttp
from darija_agent.tools.prayer import PrayerTimesTool
from darija_agent.tools.weather import WeatherTool
from darija_agent.tools.wilayas import WilayaTool


def default_tools(timeout: float = 15.0) -> ToolRegistry:
    """The standard Algeria toolset."""
    return ToolRegistry(
        [
            PrayerTimesTool(),
            WeatherTool(),
            CurrencyTool(),
            WilayaTool(),
            DateTool(),
            CalculatorTool(),
        ],
        timeout=timeout,
    )


__all__ = [
    "CalculatorTool",
    "CurrencyTool",
    "DateTool",
    "FixtureHttp",
    "HttpError",
    "LiveHttp",
    "PrayerTimesTool",
    "RecordingHttp",
    "Tool",
    "ToolContext",
    "ToolError",
    "ToolRegistry",
    "ToolResult",
    "WeatherTool",
    "WilayaTool",
    "default_tools",
]
