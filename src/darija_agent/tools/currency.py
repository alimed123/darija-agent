"""Currency conversion with DZD focus: live open.er-api.com rates, bundled offline fallback."""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, Field, field_validator

from darija_agent.data import load_fx_fallback
from darija_agent.tools.base import Tool, ToolContext, ToolError
from darija_agent.tools.http import HttpError

RATES_URL = "https://open.er-api.com/v6/latest/{base}"

ALIASES = {
    "DA": "DZD",
    "DINAR": "DZD",
    "DINARS": "DZD",
    "دينار": "DZD",
    "دج": "DZD",
    "EURO": "EUR",
    "EUROS": "EUR",
    "€": "EUR",
    "اورو": "EUR",
    "يورو": "EUR",
    "أورو": "EUR",
    "DOLLAR": "USD",
    "DOLLARS": "USD",
    "$": "USD",
    "دولار": "USD",
    "POUND": "GBP",
    "LIVRE": "GBP",
    "£": "GBP",
    "جنيه": "GBP",
    "RIYAL": "SAR",
    "ريال": "SAR",
    "DIRHAM": "AED",
    "درهم": "AED",
    "TUNISIAN DINAR": "TND",
    "MOROCCAN DIRHAM": "MAD",
    "LIRA": "TRY",
    "ليرة": "TRY",
}


def currency_code(value: str) -> str:
    v = value.strip().upper()
    code = ALIASES.get(v) or ALIASES.get(value.strip()) or v
    if len(code) != 3 or not code.isalpha():
        raise ValueError(f"unknown currency {value!r}; use an ISO code like DZD, EUR, USD")
    return code


class CurrencyArgs(BaseModel):
    amount: float = Field(1.0, gt=0, description="Amount to convert.")
    from_currency: str = Field(description="ISO code or name, e.g. EUR, USD, DZD, 'euro'.")
    to_currency: str = Field("DZD", description="ISO code or name. Defaults to DZD.")

    @field_validator("from_currency", "to_currency")
    @classmethod
    def _code(cls, v: str) -> str:
        return currency_code(v)


class CurrencyTool(Tool[CurrencyArgs]):
    name: ClassVar[str] = "convert_currency"
    description: ClassVar[str] = (
        "Convert an amount between currencies using official reference rates, "
        "e.g. euros to Algerian dinars (DZD). Does not cover the informal 'square' market."
    )
    Args = CurrencyArgs

    async def run(self, args: CurrencyArgs, ctx: ToolContext) -> dict[str, Any]:
        src, dst = args.from_currency, args.to_currency
        offline = False
        try:
            data = await ctx.http.get_json(RATES_URL.format(base=src))
            if data.get("result") != "success":
                raise HttpError(str(data.get("error-type", "rate API error")))
            rates: dict[str, float] = data["rates"]
            if dst not in rates:
                raise ToolError(f"no rate for {dst}")
            rate = float(rates[dst])
            as_of = data.get("time_last_update_utc", "")
            source = "open.er-api.com"
        except HttpError:
            rate, as_of = _fallback_rate(src, dst)
            offline = True
            source = "bundled snapshot (offline fallback)"
        return {
            "amount": args.amount,
            "from": src,
            "to": dst,
            "rate": round(rate, 6),
            "result": round(args.amount * rate, 2),
            "as_of": as_of,
            "source": source,
            "offline": offline,
            "note": "Official rate; the parallel (square) market rate in Algeria differs.",
        }


def _fallback_rate(src: str, dst: str) -> tuple[float, str]:
    fx = load_fx_fallback()
    per_dzd: dict[str, float] = {"DZD": 1.0, **fx["rates"]}
    if src not in per_dzd or dst not in per_dzd:
        raise ToolError(f"rate API unreachable and no offline rate for {src}->{dst}")
    # rates are "units of X per 1 DZD"
    return per_dzd[dst] / per_dzd[src], str(fx["as_of"])
