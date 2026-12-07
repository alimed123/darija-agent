"""Algerian wilaya lookup by code or name, fully offline."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, Field

from darija_agent.data import load_wilayas
from darija_agent.tools.base import Tool, ToolContext
from darija_agent.tools.geo import find_wilaya, fuzzy_wilayas


class WilayaArgs(BaseModel):
    query: str = Field(
        description="Wilaya code (1-58, e.g. '31') or name in any script "
        "('Oran', 'وهران', 'Wahran')."
    )


class WilayaTool(Tool[WilayaArgs]):
    name: ClassVar[str] = "wilaya_lookup"
    description: ClassVar[str] = (
        "Look up one of Algeria's 58 wilayas by its code (matricule, 1-58) or by name, "
        "returning code, French and Arabic names and coordinates."
    )
    Args = WilayaArgs

    async def run(self, args: WilayaArgs, ctx: ToolContext) -> dict[str, Any]:
        w = find_wilaya(args.query)
        if w is not None:
            return {"found": True, "wilaya": w.to_dict(), "total_wilayas": len(load_wilayas())}
        suggestions = [s.to_dict() for s in fuzzy_wilayas(args.query)]
        return {
            "found": False,
            "query": args.query,
            "suggestions": suggestions,
            "total_wilayas": len(load_wilayas()),
        }
