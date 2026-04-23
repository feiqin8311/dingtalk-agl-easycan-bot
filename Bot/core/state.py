# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Simple JSON state for Bot2 workflow."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from .. import config


def _load_state() -> Dict[str, Any]:
    if not config.STATE_FILE_PATH or not os.path.exists(config.STATE_FILE_PATH):
        return {}
    try:
        with open(config.STATE_FILE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _save_state(state: Dict[str, Any]) -> None:
    if not config.STATE_FILE_PATH:
        return
    os.makedirs(os.path.dirname(config.STATE_FILE_PATH), exist_ok=True)
    tmp_path = f"{config.STATE_FILE_PATH}.tmp"
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, config.STATE_FILE_PATH)


def set_pending_delete(user_id: str, shipment_nos: List[str], plans: Optional[List[Dict[str, Any]]] = None) -> None:
    state = _load_state()
    pending = state.get('pending_delete', {})
    payload: Dict[str, Any] = {"shipments": list(shipment_nos)}
    if plans is not None:
        payload["plans"] = plans
    pending[str(user_id)] = payload
    state['pending_delete'] = pending
    _save_state(state)


def get_pending_delete(user_id: str) -> Optional[Dict[str, Any]]:
    state = _load_state()
    pending = state.get('pending_delete', {})
    return pending.get(str(user_id))


def clear_pending_delete(user_id: str) -> None:
    state = _load_state()
    pending = state.get('pending_delete', {})
    if str(user_id) in pending:
        pending.pop(str(user_id), None)
        state['pending_delete'] = pending
        _save_state(state)


def set_pending_haika(order_sns: List[str]) -> None:
    state = _load_state()
    payload: Dict[str, Any] = {"order_sns": list(order_sns)}
    state['pending_haika'] = payload
    _save_state(state)


def get_pending_haika() -> Optional[Dict[str, Any]]:
    state = _load_state()
    return state.get('pending_haika')


def clear_pending_haika() -> None:
    state = _load_state()
    if 'pending_haika' in state:
        state.pop('pending_haika', None)
        _save_state(state)
