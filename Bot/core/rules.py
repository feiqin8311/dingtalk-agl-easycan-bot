# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Business rules for sea type adjustments."""

from __future__ import annotations

import pandas as pd

from .. import config


def apply_sea_type_rules(df: pd.DataFrame) -> dict:
    sea_col = config.TRANSPORT_SEA_HEADER
    remark_col = config.COL_REMARK
    warehouse_col = config.COL_WAREHOUSE
    name_col = config.COL_NAME
    shipment_col = config.COL_SHIPMENT_NO

    stats = {
        'forced_by_remark': 0,
        'adjusted_groups': 0,
        'opener_shipments': [],
    }

    if remark_col in df.columns:
        mask = df[remark_col].fillna('').astype(str).str.contains('海派', na=False)
        forced_count = int(mask.sum())
        if sea_col in df.columns and forced_count:
            df.loc[mask, sea_col] = config.SEA_TYPE_PAI
        stats['forced_by_remark'] = forced_count

    opener_set = set()
    if name_col in df.columns and shipment_col in df.columns:
        opener_shipments = (
            df.loc[df[name_col].fillna('').astype(str).str.contains('开孔器', na=False), shipment_col]
            .dropna()
            .astype(str)
            .str.strip()
        )
        opener_set = {s for s in opener_shipments.tolist() if s}
        stats['opener_shipments'] = sorted(opener_set)

    if warehouse_col in df.columns and name_col in df.columns and shipment_col in df.columns and sea_col in df.columns:
        for shipment_no, group in df.groupby(shipment_col):
            shipment_no = str(shipment_no).strip()
            if not shipment_no:
                continue
            has_opener = shipment_no in opener_set
            has_hz_warehouse = (
                group[warehouse_col].fillna('').astype(str).str.strip().eq('杭州虚拟仓').any()
            )
            if not (has_opener and has_hz_warehouse):
                continue

            sea_series = group[sea_col].fillna('').astype(str).str.strip()
            counts = sea_series[sea_series != ""].value_counts()
            if counts.empty:
                continue
            max_count = counts.max()
            top_values = counts[counts == max_count].index.tolist()
            if len(top_values) != 1:
                continue
            target = top_values[0]
            if (sea_series != target).any():
                df.loc[group.index, sea_col] = target
                stats['adjusted_groups'] += 1

    return stats
