# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""File utility helpers."""

from __future__ import annotations

import re


def sanitize_filename(name: str) -> str:
    if not name:
        return "file"
    name = name.strip()
    name = re.sub(r"[\\/:*?\"<>|]+", "_", name)
    return name or "file"
