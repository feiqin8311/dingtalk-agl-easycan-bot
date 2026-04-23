# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Update LingXing shipments with quantities and remark."""

from __future__ import annotations

from typing import Dict, List

from .lingxing_api import fetch_shipment_detail, update_shipment_items


def _extract_items(detail: Dict) -> List[Dict]:
    data = detail.get("data")
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        return []
    items = data.get("items") or []
    if isinstance(items, list):
        return items
    return []


def _build_update_items(items: List[Dict], sku_qty: Dict[str, int], shipment_sn: str) -> List[Dict]:
    update_items: List[Dict] = []
    seen_skus = set()
    for item in items:
        sku = str(item.get("sku") or "").strip()
        item_id = item.get("id")
        if not sku or item_id is None:
            continue
        if sku not in sku_qty:
            raise ValueError(f"发货单 {shipment_sn} SKU {sku} 不在装箱信息中。")
        seen_skus.add(sku)
        update_items.append({"id": item_id, "num": str(sku_qty[sku])})

    missing = set(sku_qty.keys()) - seen_skus
    if missing:
        raise ValueError(f"发货单 {shipment_sn} 装箱信息 SKU 未在领星返回: {sorted(missing)}")
    return update_items


async def update_shipment_with_quantities(shipment_sn: str, remark: str, sku_qty: Dict[str, int]) -> Dict:
    detail = await fetch_shipment_detail(shipment_sn)
    items = _extract_items(detail)
    if not items:
        raise ValueError(f"发货单 {shipment_sn} 未获取到明细 items。")
    update_items = _build_update_items(items, sku_qty, shipment_sn)
    return await update_shipment_items(shipment_sn, remark, update_items)
