# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""LingXing shipment plan automation flow (via Common Web_Library)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Api_Library import config as api_config  # type: ignore
from Web_Library import BrowserDriver  # type: ignore
from Web_Library import config as web_config  # type: ignore
from Web_Library.platforms.lingxing_portal import LingXingPortal  # type: ignore
from Web_Library.platforms.lingxing_shipment_plan import LingXingShipmentPlanPortal  # type: ignore
from Web_Library.interaction import wait_for_stability  # type: ignore

from .. import config


def _ensure_logged_in(page, logger) -> None:
    portal = LingXingPortal(page)
    portal.goto_home()
    if portal.is_login_page():
        if not (api_config.LINGXING_USERNAME and api_config.LINGXING_PASSWORD):
            raise RuntimeError("领星未配置账号密码，请在 Common/.env 设置 LINGXING_USERNAME/LINGXING_PASSWORD。")
        portal.login(api_config.LINGXING_USERNAME, api_config.LINGXING_PASSWORD)
        wait_for_stability(page, timeout_ms=20000)
    logger.info("领星已进入登录态")


def generate_shipments(plans: List[Dict[str, object]], logger) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    if not plans:
        return results

    if config.CHROME_USER_DATA_DIR:
        web_config.CHROME_USER_DATA_DIR = config.CHROME_USER_DATA_DIR
    if config.CDP_ENDPOINT:
        web_config.CDP_ENDPOINT = config.CDP_ENDPOINT
    cdp_endpoint = config.CDP_ENDPOINT or web_config.CDP_ENDPOINT
    driver = BrowserDriver(headless=False, use_cdp=True, cdp_endpoint=cdp_endpoint)
    with driver.session() as page:
        driver.maximize_window(page)
        _ensure_logged_in(page, logger)
        plan_portal = LingXingShipmentPlanPortal(page)

        for plan in plans:
            shipment_no = str(plan.get("shipment_no") or "").strip()
            plan_nos = plan.get("plan_nos") or []
            sea_type = str(plan.get("sea_type") or "").strip()
            if not shipment_no or not plan_nos:
                raise ValueError("缺少发货计划或发货单号。")

            logger.info("开始处理发货计划: %s", ", ".join([str(p) for p in plan_nos]))
            plan_portal.goto_plan_page()
            plan_portal.filter_by_plan_no(plan_nos)
            plan_portal.select_all_results()
            plan_portal.generate_shipment()
            plan_portal.open_packing_tab()
            plan_portal.update_box_info()
            plan_portal.open_logistics_tab()
            plan_portal.set_logistics_for_sea_type(sea_type)

            order_sn = plan_portal.wait_for_order_sn_from_url()

            record = dict(plan)
            record["order_sn"] = order_sn
            results.append(record)
            logger.info("生成发货单完成: %s -> %s", shipment_no, order_sn)

    return results
