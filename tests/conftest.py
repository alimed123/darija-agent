from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from darija_agent.tools import FixtureHttp, ToolContext
from darija_agent.tools.base import ALGIERS

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "http"
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=ALGIERS)


@pytest.fixture
def http() -> FixtureHttp:
    return FixtureHttp(FIXTURES)


@pytest.fixture
def ctx(http: FixtureHttp) -> ToolContext:
    return ToolContext(http=http, clock=lambda: NOW)
