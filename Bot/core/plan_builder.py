# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Build per-shipment plan payloads from merged data."""

from __future__ import annotations

from typing import Dict, List

import pandas as pd

from .. import config


def _unique_value(values: pd.Series, label: str, shipment_no: str) -> str:
    unique = values.dropna().astype(str).str.strip().unique().tolist()
    unique = [v for v in unique if v]
    if not unique:
        raise ValueError(f"发货单号 {shipment_no} 缺少 {label}。")
    if len(unique) > 1:
        raise ValueError(f"发货单号 {shipment_no} 的 {label} 不唯一: {unique}")
    return unique[0]


def _unique_list(values: pd.Series) -> list[str]:
    unique = values.dropna().astype(str).str.strip().unique().tolist()
    return [v for v in unique if v]


def build_shipment_plans(merged_df: pd.DataFrame) -> List[Dict[str, object]]:
    required_cols = [
        config.COL_SHIPMENT_NO,
        config.COL_PLAN,
        config.COL_SKU,
        config.COL_QTY,
        config.TRANSPORT_SEA_HEADER,
        config.COL_COUNTRY,
        config.COL_SHOP,
    ]
    for col in required_cols:
        if col not in merged_df.columns:
            raise ValueError(f"缺少列: {col}")

    plans: List[Dict[str, object]] = []
    for shipment_no, group in merged_df.groupby(config.COL_SHIPMENT_NO):
        shipment_no = str(shipment_no).strip()
        if not shipment_no:
            continue
        plan_nos = _unique_list(group[config.COL_PLAN])
        if not plan_nos:
            raise ValueError(f"发货单号 {shipment_no} 缺少 {config.COL_PLAN}。")
        sea_type = _unique_value(group[config.TRANSPORT_SEA_HEADER], config.TRANSPORT_SEA_HEADER, shipment_no)
        shop = _unique_value(group[config.COL_SHOP], config.COL_SHOP, shipment_no)
        country = _unique_value(group[config.COL_COUNTRY], config.COL_COUNTRY, shipment_no)

        sku_qty: Dict[str, int] = {}
        for _, row in group.iterrows():
            sku = str(row.get(config.COL_SKU) or "").strip()
            if not sku:
                continue
            qty_raw = row.get(config.COL_QTY)
            if qty_raw is None or str(qty_raw).strip() == "":
                raise ValueError(f"发货单号 {shipment_no} SKU {sku} 缺少发货数量。")
            try:
                qty = int(float(qty_raw))
            except Exception:
                raise ValueError(f"发货单号 {shipment_no} SKU {sku} 发货数量无法解析: {qty_raw}")
            if sku in sku_qty:
                raise ValueError(f"发货单号 {shipment_no} SKU {sku} 重复出现。")
            sku_qty[sku] = qty

        has_opener = False
        if config.COL_NAME in group.columns:
            has_opener = bool(
                group[config.COL_NAME]
                .fillna('')
                .astype(str)
                .str.contains('开孔器', na=False)
                .any()
            )

        plans.append(
            {
                "shipment_no": shipment_no,
                "plan_nos": plan_nos,
                "sea_type": sea_type,
                "shop": shop,
                "country": country,
                "sku_qty": sku_qty,
                "has_opener": has_opener,
            }
        )
    return plans
