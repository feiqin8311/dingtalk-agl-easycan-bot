# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""LingXing OpenAPI wrappers (via Common)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Api_Library import LingXingClient  # type: ignore
from Api_Library import config as common_config  # type: ignore


def _client() -> LingXingClient:
    return LingXingClient(
        host=common_config.LINGXING_API_HOST,
        app_id=common_config.LINGXING_API_KEY,
        app_secret=common_config.LINGXING_API_SECRET,
        token_url=common_config.LINGXING_TOKEN_URL,
        token_key=common_config.LINGXING_TOKEN_REQUEST_KEY,
        ssl_verify=common_config.LINGXING_SSL_VERIFY,
    )


def _extract_data(result: Dict[str, Any]) -> Dict[str, Any]:
    data = result.get("data")
    if isinstance(data, list) and data:
        return data[0]
    if isinstance(data, dict):
        return data
    return {}


async def fetch_product_info(sku: str) -> Dict[str, Any]:
    client = _client()
    result = await client.get_product_info(sku)
    return _extract_data(result)


async def delete_shipments(shipment_nos: list[str]) -> Dict[str, Any]:
    client = _client()
    return await client.delete_shipment_list(shipment_nos)


async def fetch_shipment_detail(shipment_sn: str) -> Dict[str, Any]:
    client = _client()
    return await client.fetch_shipment_detail(shipment_sn)


async def update_shipment_items(shipment_sn: str, remark: str, items: list[dict]) -> Dict[str, Any]:
    client = _client()
    return await client.update_shipment_items(shipment_sn, remark, items)
