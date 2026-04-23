# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Invoice registry wrappers (via Common)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Utils import register_invoice  # type: ignore

from .. import config


def register_invoice_number(shop: str, country: str, transport: str) -> Dict:
    return register_invoice(
        shop=shop,
        country=country,
        transport=transport,
        excel_path=config.INVOICE_EXCEL_PATH,
    )
