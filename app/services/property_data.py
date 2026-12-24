"""The homes for sale around a property, from the PropertyData API
(propertydata.co.uk): licensed listings data from Rightmove, Zoopla and
OnTheMarket, de-duplicated.

Why (Dec 2026): the live Rightmove search the report's competition section
uses comes back empty from the server for every report, so the competition
couldn't be judged. The owner decided the competitor data must be sourced
regardless, so this is the source whenever that search returns nothing.

Two calls, one credit each (PROPERTYDATA_API_KEY; blank sends nothing):
- /prices: the asking prices of the nearest similar homes for sale (same
  bedrooms and type), widening the circle until there are enough. Each
  becomes a "nearby" row for agent_report.compute_intel.
- /demand: every home for sale and sold STC in the postcode district.

The docs don't show the full response, so everything is read defensively and
a response we can't read is logged with its keys (never the key itself) and
treated as no data. Never raises.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

BASE_URL = "https://api.propertydata.co.uk"
SOURCE = "propertydata"
POINTS = 50  # similar homes to ask /prices for (15-100)
TIMEOUT = 20.0

# PropertyData's property types, from the listing's own wording.
_TYPES = (("semi", "semi-detached_house"), ("detached", "detached_house"), ("terrace", "terraced_house"),
          ("flat", "flat"), ("apartment", "flat"), ("maisonette", "flat"), ("bungalow", "house"),
          ("house", "house"), ("cottage", "house"), ("town", "house"))
# Their types as the listing words broad_type() understands (listing_monitor).
_TYPE_WORDS = {"semi-detached_house": "Semi-Detached", "detached_house": "Detached",
               "terraced_house": "Terraced", "flat": "Flat"}


def enabled() -> bool:
    return bool((get_settings().PROPERTYDATA_API_KEY or "").strip())


def api_type(property_type: str | None) -> str | None:
    t = (property_type or "").lower()
    for word, value in _TYPES:
        if word in t:
            return value
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = re.sub(r"[£,\s]", "", value)
        try:
            return float(cleaned) if cleaned else None
        except ValueError:
            return None
    return None


async def _get(client: httpx.AsyncClient, endpoint: str, params: dict[str, Any]) -> dict[str, Any] | None:
    key = (get_settings().PROPERTYDATA_API_KEY or "").strip()
    if not key:
        return None
    try:
        response = await client.get(f"{BASE_URL}/{endpoint}", params={**params, "key": key}, timeout=TIMEOUT)
        body = response.json()
    except Exception as exc:  # noqa: BLE001 -- no data, never a crash
        logger.warning("PropertyData /%s failed: %s", endpoint, type(exc).__name__)
        return None
    if response.status_code != 200 or not isinstance(body, dict) or body.get("status") not in (None, "success"):
        logger.warning("PropertyData /%s answered %s: %s", endpoint, response.status_code,
                       (body.get("code"), body.get("message")) if isinstance(body, dict) else "not JSON")
        return None
    return body


def listing_rows(body: dict[str, Any] | None, *, bedrooms: int | None, type_word: str) -> tuple[list[dict[str, Any]], float | None]:
    """/prices' listings as compute_intel's "nearby" rows (on the market,
    PropertyData as their source), and the radius they came from in miles."""
    data = (body or {}).get("data")
    if not isinstance(data, dict):
        return [], None
    raw = data.get("raw_data") or data.get("listings") or []
    rows: list[dict[str, Any]] = []
    for i, item in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(item, dict):
            continue
        price = _number(item.get("price") or item.get("asking_price"))
        if not price or price < 10_000:
            continue
        beds = _number(item.get("bedrooms") or item.get("beds"))
        row = {
            "id": f"pd-{item.get('id') or i}",
            "price": int(price),
            "bedrooms": int(beds) if beds is not None else bedrooms,
            "type": _TYPE_WORDS.get(str(item.get("type") or "").lower()) or str(item.get("type") or "") or type_word,
            "status": "on_market",
            "source": SOURCE,
        }
        distance = _number(item.get("distance"))
        if distance is not None:
            row["distance"] = round(distance, 2)
        address = item.get("address") or item.get("displayAddress")
        if isinstance(address, str) and address.strip():
            row["address"] = address.strip()
        rows.append(row)
    if not rows and raw:
        logger.warning("PropertyData /prices: couldn't read its listings (item keys %s)",
                       sorted(raw[0].keys()) if isinstance(raw, list) and raw and isinstance(raw[0], dict) else type(raw[0] if raw else None).__name__)
    return rows, _number(data.get("radius"))


def district_counts(body: dict[str, Any] | None) -> dict[str, Any] | None:
    """/demand's homes for sale and sold STC in the postcode district."""
    data = (body or {}).get("data")
    if not isinstance(data, dict):
        data = body if isinstance(body, dict) else {}
    for_sale = _number(data.get("total_for_sale"))
    if for_sale is None:
        if body:
            logger.warning("PropertyData /demand: no total_for_sale (keys %s)", sorted(data.keys())[:20])
        return None
    sstc = _number(data.get("total_sstc"))
    return {
        "for_sale": int(for_sale),
        "sstc": int(sstc) if sstc is not None else None,
        "sstc_pct": _number(data.get("sstc_percentage")),
        "rating": data.get("demand_rating") if isinstance(data.get("demand_rating"), str) else None,
    }


async def nearby_for_sale(postcode: str | None, outcode: str | None, *, bedrooms: Any,
                          property_type: str | None) -> dict[str, Any] | None:
    """The nearest similar homes for sale (rows for compute_intel), the radius
    they span and the district's totals. None when not configured or nothing
    came back."""
    if not enabled() or not (postcode or outcode):
        return None
    beds = bedrooms if isinstance(bedrooms, int) else None
    ptype = api_type(property_type)
    params: dict[str, Any] = {"postcode": (postcode or outcode).replace(" ", ""), "points": POINTS}
    if beds is not None:
        params["bedrooms"] = max(0, min(5, beds))
    if ptype:
        params["type"] = ptype
    type_word = _TYPE_WORDS.get(ptype or "", property_type or "")
    async with httpx.AsyncClient(headers={"Accept": "application/json"}) as client:
        prices = await _get(client, "prices", params)
        if prices is None and ptype:  # too few of that exact type nearby: any type
            prices = await _get(client, "prices", {k: v for k, v in params.items() if k != "type"})
            type_word = ""
        demand = await _get(client, "demand", {"postcode": (outcode or postcode).replace(" ", "")})
    rows, radius = listing_rows(prices, bedrooms=beds, type_word=type_word)
    district = district_counts(demand)
    if not rows and not district:
        return None
    return {"rows": rows, "radius": radius, "district": district, "district_label": outcode or postcode}
