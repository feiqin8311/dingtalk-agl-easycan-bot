# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Delete shipment helper."""

from __future__ import annotations

from typing import Dict

from .lingxing_api import delete_shipments


async def delete_shipments_by_list(shipment_nos: list[str]) -> Dict:
    if not shipment_nos:
        raise ValueError("缺少发货单号。")
    return await delete_shipments(shipment_nos)
