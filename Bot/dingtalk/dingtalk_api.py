# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""DingTalk helpers via Common Api_Library."""

from __future__ import annotations

import sys
from pathlib import Path

# Add Common to path
_common_path = Path(__file__).resolve().parents[3] / "Common"
if str(_common_path) not in sys.path:
    sys.path.insert(0, str(_common_path))

from Api_Library import DingTalkNotifier  # type: ignore


_DEFAULT_NOTIFIER = DingTalkNotifier()


def download_file_by_code(download_code: str, dest_path: str) -> str:
    # Use Common wrapper for consistent config resolution.
    return _DEFAULT_NOTIFIER.download_file_by_code(download_code, dest_path)


def send_user_text(user_id: str, text: str) -> dict:
    return _DEFAULT_NOTIFIER.send_user_text(user_id, text)
