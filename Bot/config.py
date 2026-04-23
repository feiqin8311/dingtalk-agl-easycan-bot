# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Config for the Agl DingTalk bot (Bot2)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent

# Load .env (project root first, then package dir)
for candidate in (PROJECT_ROOT / '.env', PACKAGE_DIR / '.env'):
    if candidate.exists():
        load_dotenv(candidate)
        break

# DingTalk credentials
CLIENT_ID = os.getenv('CLIENT_ID')
CLIENT_SECRET = os.getenv('CLIENT_SECRET')
ROBOT_CODE = os.getenv('ROBOT_CODE', '')

# Browser (CDP)
CDP_ENDPOINT = os.getenv('CDP_ENDPOINT')
CHROME_USER_DATA_DIR = os.getenv('CHROME_USER_DATA_DIR')

# Transport file
TRANSPORT_FILE_PATH = os.getenv(
    'TRANSPORT_FILE_PATH',
    r"C:\\Users\\12091\\Desktop\\US分海派和海卡运输方式-SKU-持续更新.xlsx",
)
TRANSPORT_SHEET = os.getenv('TRANSPORT_SHEET', 'US')
TRANSPORT_SKU_HEADER = '*SKU'
TRANSPORT_SEA_HEADER = '海派/海卡'

# Excel sheets / columns
PACKING_SHEET_NAME = '装箱信息'
DETAIL_SHEET_NAME = '发货单详情'

COL_SHIPMENT_NO = '发货单号'
COL_SKU = 'SKU'
COL_PLAN = '发货计划'
COL_QTY = '发货数量'
COL_NAME = '品名'
COL_COUNTRY = '国家'
COL_SHOP = '店铺'
COL_REMARK = '备注(单据明细)'
COL_WAREHOUSE = '发货仓库（单据）'

PACKING_REQUIRED_COLUMNS = (
    COL_PLAN,
    COL_SKU,
    COL_QTY,
    COL_SHIPMENT_NO,
    COL_NAME,
    COL_COUNTRY,
    COL_SHOP,
)
DETAIL_REQUIRED_COLUMNS = (COL_SHIPMENT_NO, COL_SKU, COL_REMARK, COL_WAREHOUSE)

FFILL_COLUMNS = (COL_SHIPMENT_NO, COL_WAREHOUSE)

# Business constants
EXCHANGE_RATE = 7.2
SEA_TYPE_PAI = '海派'
SEA_TYPE_KA = '海卡'
SEA_TYPE_KA_ALIAS = 'Agl AMP'

# LingXing shipment plan
LINGXING_PLAN_URL = 'https://erp.lingxing.com/erp/msupply/shipmentPlan'

# Logistics notification
LOGISTICS_USER_ID = '17409662804279906'
OPS_USER_ID = '17403614178121993'

# Invoice registry
INVOICE_EXCEL_PATH = r"\\192.168.0.45\供应链管理\2 物流发货管理\2026出货发票号登记表.xlsx"

# Product info for customs/packing
PRODUCT_INFO_EXCEL_PATH = r"\\192.168.0.45\供应链管理\2 物流发货管理\17.单证数据表维护\产品信息单证专用.xlsx"
PRODUCT_INFO_SHEET = '产品信息单证专用'

# Files
STATE_DIR = os.path.join(str(PROJECT_ROOT), 'State')
STATE_FILE_PATH = os.path.join(STATE_DIR, 'bot2_state.json')
DOWNLOAD_DIR = os.path.join(str(PROJECT_ROOT), 'Files')

os.makedirs(STATE_DIR, exist_ok=True)
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# DingTalk API endpoints
DINGTALK_API_BASE_URL = 'https://api.dingtalk.com'
DINGTALK_TOKEN_URL = f'{DINGTALK_API_BASE_URL}/v1.0/oauth2/accessToken'
DINGTALK_FILE_DOWNLOAD_URL = f'{DINGTALK_API_BASE_URL}/v1.0/robot/messageFiles/download'

# Logging
LOG_LEVEL = 'INFO'
LOG_FORMAT = '%(asctime)s %(name)-12s %(levelname)-8s %(message)s [%(filename)s:%(lineno)d]'
