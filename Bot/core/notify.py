# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Notify logistics users via DingTalk (Common)."""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Api_Library import send_user_text  # type: ignore

from .. import config


def _build_message(records: List[Dict[str, str]]) -> str:
    by_shop: Dict[str, Dict[str, Dict[str, List[str]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for item in records:
        shop = item.get("shop", "")
        sea = item.get("sea_type", "")
        shipment_no = item.get("shipment_no", "")
        order_sn = item.get("order_sn", "")
        if not shop or not sea or not shipment_no or not order_sn:
            continue
        by_shop[shop][sea][shipment_no].append(order_sn)

    blocks: List[str] = []
    for shop, sea_groups in by_shop.items():
        lines = [f"店铺：{shop}"]
        for sea in ["海卡", "海派"]:
            if sea not in sea_groups:
                continue
            lines.append(f"{sea}：")
            for shipment_no, orders in sea_groups[sea].items():
                lines.append(f"物流商单号：{shipment_no}")
                lines.extend(orders)
            lines.append("")
        cleaned = "\n".join(lines).rstrip()
        blocks.append(cleaned)
    return "\n\n".join(blocks)


def notify_logistics(records: List[Dict[str, str]]) -> str:
    message = _build_message(records)
    if not message:
        raise ValueError("缺少可通知的数据。")
    send_user_text(config.LOGISTICS_USER_ID, message)
    return message
