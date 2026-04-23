# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Process sea-ka shipment Excel after logistics upload."""

from __future__ import annotations

import math
import os
from typing import Dict, List, Tuple

import pandas as pd

import sys
from pathlib import Path

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Api_Library import send_user_file, send_user_text  # type: ignore

from .. import config


REQUIRED_PACKING_COLUMNS = {
    'SKU',
    '发货数量',
    '单箱数量',
    '发货单号',
    '箱数',
    '总重量（kg）-箱子',
    '总体积（m³）-箱子',
    '箱子毛重（kg）',
    'CBM（m³）-箱子',
}

PRODUCT_DESC_COL = '报关中文品名'
PRODUCT_SKU_COL = '*SKU'

PRODUCT_FIELDS = {
    '单箱重量(kg)': '单箱重量(kg)',
    '单箱数量(pcs)': '单箱数量(pcs)',
    '外箱规格长(cm)': '外箱规格长(cm)',
    '外箱规格宽(cm)': '外箱规格宽(cm)',
    '外箱规格高(cm)': '外箱规格高(cm)',
}


def _to_float(value) -> float:
    try:
        return float(str(value))
    except Exception:
        return 0.0


def _to_int(value) -> int:
    try:
        return int(float(str(value)))
    except Exception:
        return 0


def _read_packing_sheet(file_path: str) -> pd.DataFrame:
    df = pd.read_excel(file_path, sheet_name=config.PACKING_SHEET_NAME, dtype=str)
    missing = [col for col in REQUIRED_PACKING_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"海卡发货单缺少列: {missing}")
    return df


def _read_product_info() -> pd.DataFrame:
    return pd.read_excel(
        config.PRODUCT_INFO_EXCEL_PATH,
        sheet_name=config.PRODUCT_INFO_SHEET,
        dtype=str,
    )


def _build_product_description(packing_df: pd.DataFrame, product_df: pd.DataFrame) -> str:
    sku_list = (
        packing_df['SKU']
        .dropna()
        .astype(str)
        .str.strip()
        .loc[lambda x: x != ""]
        .drop_duplicates()
        .tolist()
    )
    if not sku_list:
        return "锯片"

    product_map = product_df.set_index(PRODUCT_SKU_COL)[PRODUCT_DESC_COL].to_dict()
    descs = set()
    for sku in sku_list:
        val = product_map.get(sku)
        if val:
            descs.add(str(val).strip())

    if descs == {"胶枪"}:
        return "胶枪"
    if descs == {"螺丝批套装"}:
        return "螺丝批套装"
    if descs == {"胶枪", "螺丝批套装"}:
        return "胶枪 & 螺丝批套装"
    return "锯片"


def _fix_packing_metrics(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    box_count = df['箱数'].apply(_to_float)
    qty = df['发货数量'].apply(_to_float)
    pcs = df['单箱数量'].apply(_to_float)
    weight_per_box = df['箱子毛重（kg）'].apply(_to_float)
    volume_per_box = df['CBM（m³）-箱子'].apply(_to_float)

    missing_box = box_count <= 0
    if missing_box.any():
        df.loc[missing_box, '箱数'] = (qty[missing_box] / pcs[missing_box]).round(4)
        box_count = df['箱数'].apply(_to_float)

    total_weight = df['总重量（kg）-箱子'].apply(_to_float)
    total_volume = df['总体积（m³）-箱子'].apply(_to_float)

    weight_fix = total_weight <= 0
    volume_fix = total_volume <= 0

    if weight_fix.any():
        df.loc[weight_fix, '总重量（kg）-箱子'] = (box_count[weight_fix] * weight_per_box[weight_fix]).round(4)
    if volume_fix.any():
        df.loc[volume_fix, '总体积（m³）-箱子'] = (box_count[volume_fix] * volume_per_box[volume_fix]).round(6)

    return df


def _merge_product_fields(df: pd.DataFrame, product_df: pd.DataFrame) -> pd.DataFrame:
    product_cols = [PRODUCT_SKU_COL] + list(PRODUCT_FIELDS.values())
    lookup = product_df[product_cols].dropna(subset=[PRODUCT_SKU_COL]).drop_duplicates(PRODUCT_SKU_COL)
    merged = df.merge(lookup, how='left', left_on='SKU', right_on=PRODUCT_SKU_COL)
    return merged


def _compute_forecast(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str], List[str]]:
    df = df.copy()
    qty = df['发货数量'].apply(_to_float)
    box_pcs = df['单箱数量(pcs)'].apply(_to_float)
    box_weight = df['单箱重量(kg)'].apply(_to_float)
    length = df['外箱规格长(cm)'].apply(_to_float)
    width = df['外箱规格宽(cm)'].apply(_to_float)
    height = df['外箱规格高(cm)'].apply(_to_float)

    df['原包装规格-单箱体积'] = (length * width * height / 1_000_000).round(3)
    df['是否整箱'] = (qty / box_pcs).round(2)
    df['箱数'] = df['是否整箱'].apply(lambda x: int(math.ceil(x)) if x else 0)
    df['预测-单箱数量'] = (qty / df['箱数'].replace(0, 1)).round(2)
    df['预测-单箱毛重'] = ((box_weight / box_pcs) * df['预测-单箱数量']).round(2)

    not_integer_skus: List[str] = []
    for idx, row in df.iterrows():
        if row['预测-单箱毛重'] > 22:
            df.at[idx, '箱数'] = int(row['箱数']) + 1
            df.at[idx, '预测-单箱数量'] = round(qty.iloc[idx] / df.at[idx, '箱数'], 2)
            if abs(df.at[idx, '预测-单箱数量'] - round(df.at[idx, '预测-单箱数量'])) > 1e-6:
                not_integer_skus.append(str(row['SKU']))
            df.at[idx, '预测-单箱毛重'] = round((box_weight.iloc[idx] / box_pcs.iloc[idx]) * df.at[idx, '预测-单箱数量'], 2)

    df['预测-单箱体积'] = (df['原包装规格-单箱体积'] / box_pcs * df['预测-单箱数量']).round(3)

    df['预测-长'] = 30
    df['预测-宽'] = 20
    df['预测-高'] = (df['预测-单箱体积'] * 1_000_000 / df['预测-长'] / df['预测-宽']).round(1)

    for idx, row in df.iterrows():
        while row['预测-高'] > 62:
            df.at[idx, '预测-长'] = df.at[idx, '预测-长'] + 5
            df.at[idx, '预测-宽'] = df.at[idx, '预测-宽'] + 5
            df.at[idx, '预测-高'] = round(
                row['预测-单箱体积'] * 1_000_000 / df.at[idx, '预测-长'] / df.at[idx, '预测-宽'],
                1,
            )
            row['预测-高'] = df.at[idx, '预测-高']

    shipment_list = (
        df['发货单号']
        .dropna()
        .astype(str)
        .str.strip()
        .loc[lambda x: x != ""]
        .drop_duplicates()
        .tolist()
    )

    return df, sorted(set(not_integer_skus)), shipment_list


def _expand_boxes(df: pd.DataFrame) -> pd.DataFrame:
    rows: List[Dict[str, object]] = []
    for _, row in df.iterrows():
        count = int(row.get('箱数') or 0)
        if count <= 0:
            continue
        for _ in range(count):
            rows.append(row.to_dict())
    return pd.DataFrame(rows)


def _group_boxes(df: pd.DataFrame) -> List[List[Dict[str, object]]]:
    items = df.to_dict(orient='records')
    small = [item for item in items if float(item.get('预测-单箱毛重') or 0) < 3]
    large = [item for item in items if float(item.get('预测-单箱毛重') or 0) >= 3]

    groups: List[List[Dict[str, object]]] = []
    for item in large:
        groups.append([item])

    small.sort(key=lambda x: float(x.get('预测-单箱毛重') or 0), reverse=True)

    for item in small:
        placed = False
        for group in groups:
            weight_sum = sum(float(i.get('预测-单箱毛重') or 0) for i in group)
            volume_sum = sum(float(i.get('预测-单箱体积') or 0) for i in group)
            if weight_sum + float(item.get('预测-单箱毛重') or 0) <= 13 and volume_sum + float(item.get('预测-单箱体积') or 0) < 0.05:
                group.append(item)
                placed = True
                break
        if not placed:
            groups.append([item])

    return groups


def _build_group_sheet(groups: List[List[Dict[str, object]]]) -> Tuple[pd.DataFrame, List[Tuple[int, int]]]:
    rows: List[Dict[str, object]] = []
    merges: List[Tuple[int, int]] = []
    current_row = 2  # header is row 1

    for group in groups:
        weight_sum = round(sum(float(i.get('预测-单箱毛重') or 0) for i in group), 2)
        volume_sum = round(sum(float(i.get('预测-单箱体积') or 0) for i in group), 3)
        length = 30
        width = 20
        height = round(volume_sum * 1_000_000 / length / width, 1) if volume_sum else 0
        box_count = len(group)

        start = current_row
        for item in group:
            rows.append(
                {
                    'SKU': item.get('SKU'),
                    '发货数量': item.get('发货数量'),
                    '预测-单箱数量': item.get('预测-单箱数量'),
                    '箱数': box_count,
                    '预测-长': length,
                    '预测-宽': width,
                    '预测-高': height,
                    '预测-单箱毛重': weight_sum,
                    '预测-单箱体积': volume_sum,
                }
            )
            current_row += 1
        end = current_row - 1
        if end > start:
            merges.append((start, end))

    df = pd.DataFrame(rows, columns=[
        'SKU',
        '发货数量',
        '预测-单箱数量',
        '箱数',
        '预测-长',
        '预测-宽',
        '预测-高',
        '预测-单箱毛重',
        '预测-单箱体积',
    ])
    return df, merges


def _save_with_sheets(
    output_path: str,
    forecast_df: pd.DataFrame,
    group_df: pd.DataFrame,
    merges: List[Tuple[int, int]],
) -> None:
    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        forecast_df.to_excel(writer, sheet_name='拼箱预测', index=False)
        group_df.to_excel(writer, sheet_name='拼箱数据', index=False)

    if not merges:
        return

    from openpyxl import load_workbook

    wb = load_workbook(output_path)
    ws = wb['拼箱数据']
    columns_to_merge = ['箱数', '预测-长', '预测-宽', '预测-高', '预测-单箱毛重', '预测-单箱体积']
    col_indexes = {cell.value: cell.column for cell in ws[1]}

    for start, end in merges:
        for col_name in columns_to_merge:
            col_idx = col_indexes.get(col_name)
            if not col_idx:
                continue
            ws.merge_cells(start_row=start, end_row=end, start_column=col_idx, end_column=col_idx)

    wb.save(output_path)


def process_haika_excel(file_path: str, logger) -> Dict[str, object]:
    packing_df = _read_packing_sheet(file_path)
    product_df = _read_product_info()

    product_description = _build_product_description(packing_df, product_df)

    fixed_df = _fix_packing_metrics(packing_df)
    with pd.ExcelWriter(file_path, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
        fixed_df.to_excel(writer, sheet_name=config.PACKING_SHEET_NAME, index=False)

    raw_box = fixed_df['发货数量'].apply(_to_float) / fixed_df['单箱数量'].apply(_to_float)
    non_integer = raw_box.apply(lambda x: abs(x - round(x)) > 1e-6)
    mix_df = fixed_df.loc[non_integer].copy()
    if mix_df.empty:
        return {
            'product_description': product_description,
            'packing_file': file_path,
            'forecast_file': None,
            'ops_shipments': [],
            'not_integer_skus': [],
        }

    merged = _merge_product_fields(mix_df, product_df)
    forecast_df, not_integer_skus, shipment_list = _compute_forecast(merged)

    expanded = _expand_boxes(forecast_df)
    groups = _group_boxes(expanded) if not expanded.empty else []
    group_df, merges = _build_group_sheet(groups)

    shipment_name = " ".join(shipment_list) if shipment_list else "拼箱数据"
    output_dir = os.path.dirname(file_path)
    output_path = os.path.join(output_dir, f"{shipment_name}拼箱数据.xlsx")

    _save_with_sheets(output_path, forecast_df, group_df, merges)

    return {
        'product_description': product_description,
        'packing_file': file_path,
        'forecast_file': output_path,
        'ops_shipments': shipment_list,
        'not_integer_skus': not_integer_skus,
    }


def notify_haika_results(result: Dict[str, object]) -> None:
    forecast_file = result.get('forecast_file')
    shipment_list = result.get('ops_shipments') or []
    not_integer_skus = result.get('not_integer_skus') or []

    if forecast_file:
        send_user_file(config.LOGISTICS_USER_ID, forecast_file)
        send_user_file(config.OPS_USER_ID, forecast_file)
        send_user_text(config.LOGISTICS_USER_ID, "海卡拼箱数据已生成，请确认。")

    if shipment_list:
        message = f"{' '.join(shipment_list)} 可以创货件了"
        if not_integer_skus:
            preview = ", ".join(list(not_integer_skus)[:8])
            suffix = "..." if len(not_integer_skus) > 8 else ""
            message += f"\n⚠️ 预测-单箱数量非整数SKU：{preview}{suffix}"
        send_user_text(config.OPS_USER_ID, message)
