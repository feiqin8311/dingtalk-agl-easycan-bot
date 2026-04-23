# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Merge packing info with shipment detail using pandas."""

from __future__ import annotations

import re
from typing import Dict, Tuple

import pandas as pd

from .. import config


def _normalize_header(value: str) -> str:
    text = str(value).strip()
    text = text.replace("（", "(").replace("）", ")")
    text = text.replace("\u00A0", "")
    text = re.sub(r"\s+", "", text)
    return text


def _resolve_columns(columns, required) -> Dict[str, str]:
    norm_to_actual = {_normalize_header(col): col for col in columns}
    mapping: Dict[str, str] = {}
    for name in required:
        norm = _normalize_header(name)
        actual = norm_to_actual.get(norm)
        if not actual:
            raise ValueError(f"未找到列名: {name}")
        mapping[name] = actual
    return mapping


def _select_columns(df: pd.DataFrame, required) -> pd.DataFrame:
    col_map = _resolve_columns(df.columns, required)
    selected = df[[col_map[name] for name in required]].copy()
    selected.columns = list(required)
    return selected


def _strip_text(df: pd.DataFrame) -> pd.DataFrame:
    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].astype(str).str.strip()
            df[col] = df[col].replace({"nan": None, "None": None, "": None})
    return df


def load_and_merge(excel_path: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
    packing_df = pd.read_excel(excel_path, sheet_name=config.PACKING_SHEET_NAME, dtype=str)
    detail_df = pd.read_excel(excel_path, sheet_name=config.DETAIL_SHEET_NAME, dtype=str)

    packing = _select_columns(packing_df, config.PACKING_REQUIRED_COLUMNS)
    detail = _select_columns(detail_df, config.DETAIL_REQUIRED_COLUMNS)

    for col in config.FFILL_COLUMNS:
        if col in packing.columns:
            packing[col] = packing[col].ffill()
        if col in detail.columns:
            detail[col] = detail[col].ffill()

    packing = _strip_text(packing)
    detail = _strip_text(detail)

    merged = packing.merge(
        detail,
        on=[config.COL_SHIPMENT_NO, config.COL_SKU],
        how='left',
    )
    return merged, packing


def extract_unique_shipment_nos(packing_df: pd.DataFrame) -> list[str]:
    if config.COL_SHIPMENT_NO not in packing_df.columns:
        return []
    series = packing_df[config.COL_SHIPMENT_NO].dropna().astype(str).str.strip()
    series = series[series != ""]
    return sorted(series.drop_duplicates().tolist())
