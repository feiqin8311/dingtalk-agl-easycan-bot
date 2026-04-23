# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Transport mapping helpers (read/write transport sheet)."""

from __future__ import annotations

import re
from typing import Dict, Tuple

import pandas as pd
from openpyxl import load_workbook

from .. import config
from .lingxing_api import fetch_product_info


def _normalize_header(value: str) -> str:
    text = str(value).strip()
    text = text.replace("（", "(").replace("）", ")")
    text = text.replace("\u00A0", "")
    text = re.sub(r"\s+", "", text)
    return text


def load_transport_map(
    transport_path: str,
    sheet_name: str,
    sku_header: str,
    sea_header: str,
) -> Dict[str, str]:
    df = pd.read_excel(transport_path, sheet_name=sheet_name, dtype=str)
    col_map = _resolve_columns(df.columns, (sku_header, sea_header))
    sub = df[[col_map[sku_header], col_map[sea_header]]].copy()
    sub.columns = [sku_header, sea_header]
    sub[sku_header] = sub[sku_header].astype(str).str.strip()
    sub[sea_header] = sub[sea_header].astype(str).str.strip()
    mapping = {}
    for _, row in sub.iterrows():
        sku = row.get(sku_header)
        sea = row.get(sea_header)
        if not sku or sku in ("nan", "None"):
            continue
        mapping[str(sku).strip()] = str(sea).strip() if sea not in (None, "nan", "None") else ""
    return mapping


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


def _resolve_sheet_columns(ws) -> Dict[str, Tuple[str, int]]:
    header_row = 1
    mapping: Dict[str, Tuple[str, int]] = {}
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        actual = str(cell.value).strip()
        if not actual:
            continue
        norm = _normalize_header(actual)
        mapping[norm] = (actual, cell.col_idx)
    return mapping


def _to_float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except Exception:
        return None


def _append_row_with_formulas(ws, column_map: Dict[str, Tuple[str, int]], values: Dict[str, object]) -> None:
    new_row = ws.max_row + 1
    prev_row = ws.max_row
    for norm, (actual, col_idx) in column_map.items():
        target_cell = ws.cell(row=new_row, column=col_idx)
        if actual in values and values[actual] is not None:
            target_cell.value = values[actual]
            continue
        prev_cell = ws.cell(row=prev_row, column=col_idx)
        if prev_cell.data_type == 'f':
            target_cell.value = prev_cell.value


def _build_row_values(sku: str, info: Dict[str, object]) -> Dict[str, object]:
    cg_price = _to_float(info.get('cg_price'))
    customs_price = round(cg_price / config.EXCHANGE_RATE, 2) if cg_price else None
    values = {
        '*SKU': sku,
        '品牌': info.get('brand_name'),
        'ASIN#': None,
        '品名': info.get('product_name'),
        '采购成本(CNY)': cg_price,
        '清关申报单价美金（提供给龙舟的）': customs_price,
        '外箱规格长': info.get('cg_box_length'),
        '外箱规格宽': info.get('cg_box_width'),
        '外箱规格高': info.get('cg_box_height'),
        '外箱规格单位': 'CM',
        '单箱重量': info.get('cg_box_weight'),
        '单箱重量单位': 'KG',
        '单箱数量(pcs)': info.get('cg_box_pcs'),
        '海派/海卡': None,
    }
    return values


async def ensure_transport_skus(
    transport_path: str,
    sheet_name: str,
    skus: list[str],
) -> Tuple[list[str], Dict[str, str]]:
    if not skus:
        return [], {}

    wb = load_workbook(transport_path)
    ws = wb[sheet_name]
    column_map = _resolve_sheet_columns(ws)

    added: list[str] = []
    errors: Dict[str, str] = {}
    for sku in skus:
        try:
            info = await fetch_product_info(sku)
            values = _build_row_values(sku, info)
            resolved: Dict[str, object] = {}
            for key, value in values.items():
                norm = _normalize_header(key)
                if norm in column_map:
                    actual = column_map[norm][0]
                    resolved[actual] = value
            _append_row_with_formulas(ws, column_map, resolved)
            added.append(sku)
        except Exception as exc:
            errors[sku] = str(exc)

    wb.save(transport_path)
    return added, errors
