# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Handle packing template updates for sea shipments."""

from __future__ import annotations

import asyncio
import math
import sys
from pathlib import Path
from typing import Dict, Iterable, List

from openpyxl import load_workbook

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Web_Library import BrowserDriver  # type: ignore
from Web_Library import config as web_config  # type: ignore
from Web_Library.platforms.lingxing_portal import LingXingPortal  # type: ignore
from Web_Library.interaction import wait_for_stability  # type: ignore
from Api_Library import config as api_config  # type: ignore

from .lingxing_api import fetch_product_info
from .. import config


def _to_int(value) -> int:
    try:
        return int(float(str(value)))
    except Exception:
        return 0


async def _fetch_box_pcs_map(skus: Iterable[str]) -> Dict[str, int]:
    result: Dict[str, int] = {}
    sku_list = [str(sku).strip() for sku in skus if str(sku).strip()]
    if not sku_list:
        return result

    async def _fetch_one(sku: str) -> tuple[str, int]:
        try:
            data = await fetch_product_info(sku)
        except Exception:
            return (sku, 0)
        pcs = _to_int(data.get("cg_box_pcs"))
        return (sku, pcs)

    tasks = [_fetch_one(sku) for sku in sku_list]
    for sku, pcs in await asyncio.gather(*tasks):
        if pcs > 0:
            result[sku] = pcs
    return result


def _override_box_numbers(
    template_path: str,
    sku_qty: Dict[str, int],
    sku_box_pcs: Dict[str, int],
    logger,
) -> None:
    wb = load_workbook(template_path)
    if "Sheet1" not in wb.sheetnames:
        raise ValueError("装箱清单模板缺少 Sheet1")
    ws = wb["Sheet1"]

    e1_value = ws.cell(row=1, column=5).value
    e1_value = str(e1_value).strip() if e1_value is not None else ""
    if e1_value != "每箱一款SKU":
        raise ValueError(f"当前模板不是'每箱一款SKU'模式，无法覆盖箱数：{e1_value}")

    sku_col = 9  # I
    qty_col = 13  # M 单箱数量
    box_num_col = 14  # N 箱数

    for row in range(4, ws.max_row + 1):
        sku = ws.cell(row=row, column=sku_col).value
        sku = str(sku).strip() if sku is not None else ""
        if not sku or sku not in sku_qty:
            continue
        total_qty = _to_int(sku_qty.get(sku))
        pcs = _to_int(sku_box_pcs.get(sku))
        if pcs <= 0:
            logger.warning("SKU %s 未获取到单箱数量，箱数默认 1", sku)
            box_num = 1
        else:
            box_num = max(1, math.ceil(total_qty / pcs))
            ws.cell(row=row, column=qty_col, value=pcs)
        ws.cell(row=row, column=box_num_col, value=box_num)

    wb.save(template_path)


def _ensure_single_sku_template(template_path: str) -> None:
    wb = load_workbook(template_path)
    if "Sheet1" not in wb.sheetnames:
        raise ValueError("装箱清单模板缺少 Sheet1")
    ws = wb["Sheet1"]
    e1_value = ws.cell(row=1, column=5).value
    e1_value = str(e1_value).strip() if e1_value is not None else ""
    if e1_value != "每箱一款SKU":
        raise ValueError(f"当前模板不是'每箱一款SKU'模式，无法处理：{e1_value}")


def _ensure_logged_in(page, logger) -> None:
    portal = LingXingPortal(page)
    portal.goto_home()
    if portal.is_login_page():
        if not (api_config.LINGXING_USERNAME and api_config.LINGXING_PASSWORD):
            raise RuntimeError("领星未配置账号密码，请在 Common/.env 设置 LINGXING_USERNAME/LINGXING_PASSWORD。")
        portal.login(api_config.LINGXING_USERNAME, api_config.LINGXING_PASSWORD)
        wait_for_stability(page, timeout_ms=20000)
    logger.info("领星已进入登录态")


def process_packing_templates(records: List[Dict[str, object]], logger) -> None:
    sea_ka_records = [r for r in records if str(r.get("sea_type") or "").strip() == config.SEA_TYPE_KA]
    if not sea_ka_records:
        return

    if config.CHROME_USER_DATA_DIR:
        web_config.CHROME_USER_DATA_DIR = config.CHROME_USER_DATA_DIR
    if config.CDP_ENDPOINT:
        web_config.CDP_ENDPOINT = config.CDP_ENDPOINT
    cdp_endpoint = config.CDP_ENDPOINT or web_config.CDP_ENDPOINT
    driver = BrowserDriver(headless=False, use_cdp=True, cdp_endpoint=cdp_endpoint)
    with driver.session() as page:
        driver.maximize_window(page)
        _ensure_logged_in(page, logger)
        portal = LingXingPortal(page)

        for record in sea_ka_records:
            order_sn = str(record.get("order_sn") or "").strip()
            sku_qty = record.get("sku_qty") or {}
            has_opener = bool(record.get("has_opener"))
            if not order_sn or not sku_qty:
                continue

            logger.info("开始处理装箱清单模板: %s", order_sn)
            portal.navigate_to_shipment_edit(order_sn)
            if has_opener:
                if not portal.select_hangzhou_virtual_warehouse():
                    raise RuntimeError(f"{order_sn}: 未能选择杭州虚拟仓")
                portal.adjust_warehouse_logic(order_sn)

            if not portal.click_packing_info_tab():
                raise RuntimeError(f"{order_sn}: 无法点击装箱信息选项卡")
            wait_for_stability(page)

            ok, msg, template_path = portal.download_packing_template(order_sn, download_dir=config.DOWNLOAD_DIR)
            if not ok or not template_path:
                raise RuntimeError(f"{order_sn}: 下载装箱清单模板失败: {msg}")

            _ensure_single_sku_template(template_path)

            if not portal.edit_packing_template(order_sn, template_path):
                raise RuntimeError(f"{order_sn}: 装箱清单模板编辑失败")

            sku_box_pcs = asyncio.run(_fetch_box_pcs_map(sku_qty.keys()))
            _override_box_numbers(template_path, sku_qty, sku_box_pcs, logger)

            if not portal.upload_packing_template(template_path):
                raise RuntimeError(f"{order_sn}: 装箱清单模板上传失败")
            if not portal.wait_packing_template_upload_complete():
                raise RuntimeError(f"{order_sn}: 装箱清单模板上传后按钮未消失")
            portal.click_confirm_button()
            wait_for_stability(page, timeout_ms=15000)
            logger.info("装箱清单模板处理完成: %s", order_sn)
