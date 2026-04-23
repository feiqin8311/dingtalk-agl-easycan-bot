# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""Message handlers for Agl DingTalk bot (Bot2)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from datetime import datetime
from typing import Optional

import dingtalk_stream
from dingtalk_stream import AckMessage

from .. import config
from ..core.file_utils import sanitize_filename
from ..core.merge_shipments import load_and_merge, extract_unique_shipment_nos
from ..core.plan_builder import build_shipment_plans
from ..core.lingxing_plan_flow import generate_shipments
from ..core.shipment_update import update_shipment_with_quantities
from ..core.packing_template_flow import process_packing_templates
from ..core.haika_excel_flow import process_haika_excel, notify_haika_results
from ..core.notify import notify_logistics
from ..core.invoice_registry import register_invoice_number
from ..core.transport_map import load_transport_map, ensure_transport_skus
from ..core.rules import apply_sea_type_rules
from ..core.state import (
    set_pending_delete,
    get_pending_delete,
    clear_pending_delete,
    set_pending_haika,
    get_pending_haika,
    clear_pending_haika,
)
from ..core.delete_shipment import delete_shipments_by_list
from .dingtalk_api import download_file_by_code, send_user_text


class AglBot2Handler(dingtalk_stream.ChatbotHandler):
    """Handle text and file messages for Bot2."""

    def __init__(self, logger: Optional[logging.Logger] = None):
        super(dingtalk_stream.ChatbotHandler, self).__init__()
        self.logger = logger or logging.getLogger(__name__)

    async def process(self, callback: dingtalk_stream.CallbackMessage):
        try:
            incoming_message = dingtalk_stream.ChatbotMessage.from_dict(callback.data)
            msg_type = incoming_message.message_type
            sender_user_id = self._extract_sender_user_id(incoming_message)
            self.logger.info("收到消息: type=%s sender=%s", msg_type, sender_user_id)

            if msg_type == 'text':
                await self._handle_text_message(incoming_message, sender_user_id)
            elif msg_type == 'file':
                await self._handle_file_message(incoming_message, callback.data, sender_user_id)
            else:
                self._send_text_reply(f"暂不支持的消息类型: {msg_type}", incoming_message)
            return AckMessage.STATUS_OK, 'OK'
        except Exception as exc:
            self.logger.error(f"处理消息失败: {exc}", exc_info=True)
            try:
                self._send_text_reply(f"❌ 处理消息失败: {exc}", incoming_message)
            except Exception:
                pass
            return AckMessage.STATUS_OK, 'ERROR'

    async def _handle_text_message(self, incoming_message, sender_user_id: Optional[str]):
        text_content = self._extract_text_content(incoming_message)
        if not text_content:
            self._send_text_reply("请上传发货单Excel。", incoming_message)
            return

        pending = get_pending_delete(sender_user_id or "")
        if pending:
            if self._is_yes_text(text_content):
                await self._confirm_delete(pending, incoming_message, sender_user_id, do_delete=True)
                return
            if self._is_no_text(text_content):
                await self._confirm_delete(pending, incoming_message, sender_user_id, do_delete=False)
                return
            self._send_text_reply("请确认是否删除发货单，回复“是”或“否”。", incoming_message)
            return

        self._send_text_reply("当前流程仅支持上传发货单Excel。", incoming_message)

    async def _handle_file_message(self, incoming_message, raw_data, sender_user_id: Optional[str]):
        if not sender_user_id:
            self._send_text_reply("无法识别发送人，请重新发送发货单。", incoming_message)
            return

        file_info = self._extract_file_info(incoming_message, raw_data)
        if not file_info:
            self._send_text_reply("未识别到文件信息，请重新上传发货单Excel。", incoming_message)
            return

        download_code = file_info.get('downloadCode') or file_info.get('download_code')
        file_name = file_info.get('fileName') or file_info.get('file_name') or "发货单.xlsx"
        self.logger.info("收到文件: name=%s downloadCode=%s", file_name, download_code)

        if not download_code:
            self._send_text_reply("未获取到下载码，请重新上传发货单Excel。", incoming_message)
            return

        if not file_name.lower().endswith(('.xlsx', '.xlsm', '.xls')):
            self._send_text_reply("请上传Excel格式的发货单文件。", incoming_message)
            return

        safe_name = sanitize_filename(file_name)
        download_dir = self._create_timestamp_dir(config.DOWNLOAD_DIR)
        local_path = os.path.join(download_dir, safe_name)

        try:
            download_file_by_code(download_code, local_path)
            pending_haika = get_pending_haika()
            if pending_haika and str(sender_user_id) == str(config.LOGISTICS_USER_ID):
                result = await asyncio.to_thread(process_haika_excel, local_path, self.logger)
                await asyncio.to_thread(notify_haika_results, result)
                clear_pending_haika()
                self._send_text_reply("✅ 海卡发货单Excel处理完成。", incoming_message)
                return

            merged_df, packing_df = load_and_merge(local_path)

            sku_list = (
                merged_df.get(config.COL_SKU, [])
                .dropna()
                .astype(str)
                .str.strip()
                .loc[lambda x: x != ""]
                .drop_duplicates()
                .tolist()
            )
            transport_map = load_transport_map(
                config.TRANSPORT_FILE_PATH,
                config.TRANSPORT_SHEET,
                config.TRANSPORT_SKU_HEADER,
                config.TRANSPORT_SEA_HEADER,
            )
            missing_skus = [sku for sku in sku_list if sku not in transport_map]
            added_skus, add_errors = await ensure_transport_skus(
                config.TRANSPORT_FILE_PATH,
                config.TRANSPORT_SHEET,
                missing_skus,
            )
            if added_skus:
                transport_map = load_transport_map(
                    config.TRANSPORT_FILE_PATH,
                    config.TRANSPORT_SHEET,
                    config.TRANSPORT_SKU_HEADER,
                    config.TRANSPORT_SEA_HEADER,
                )

            merged_df[config.TRANSPORT_SEA_HEADER] = merged_df[config.COL_SKU].map(transport_map)
            stats = apply_sea_type_rules(merged_df)

            shipment_nos = extract_unique_shipment_nos(packing_df)
            plans = build_shipment_plans(merged_df)
            set_pending_delete(sender_user_id, shipment_nos, plans=plans)

            reply = self._build_summary_reply(
                merged_df=merged_df,
                sku_count=len(sku_list),
                missing_count=len(missing_skus),
                added_count=len(added_skus),
                add_errors=add_errors,
                stats=stats,
                shipment_nos=shipment_nos,
            )
            self._send_text_reply(reply, incoming_message)
        except Exception as exc:
            self.logger.error(f"处理Excel失败: {exc}", exc_info=True)
            self._send_text_reply(f"❌ 处理Excel失败: {exc}", incoming_message)

    async def _confirm_delete(
        self,
        payload: dict,
        incoming_message,
        sender_user_id: Optional[str],
        *,
        do_delete: bool,
    ) -> None:
        shipment_nos = payload.get("shipments") or []
        plans = payload.get("plans") or []
        try:
            if do_delete:
                result = await delete_shipments_by_list(shipment_nos)
                self._send_text_reply(f"✅ 删除完成：{result}", incoming_message)
            else:
                self._send_text_reply("✅ 已取消删除发货单，继续后续流程。", incoming_message)
            clear_pending_delete(sender_user_id or "")
        except Exception as exc:
            self.logger.error("删除发货单失败: %s", exc, exc_info=True)
            self._send_text_reply(f"❌ 删除发货单失败: {exc}", incoming_message)
            return

        if not plans:
            self._send_text_reply("⚠️ 未找到待处理的发货计划数据。", incoming_message)
            return

        await self._run_post_delete_flow(plans, incoming_message)

    async def _run_post_delete_flow(self, plans: list[dict], incoming_message) -> None:
        try:
            self._send_text_reply("🚀 开始生成领星发货单...", incoming_message)
            results = await asyncio.to_thread(generate_shipments, plans, self.logger)
        except Exception as exc:
            self.logger.error("生成发货单失败: %s", exc, exc_info=True)
            self._send_text_reply(f"❌ 生成发货单失败: {exc}", incoming_message)
            return

        try:
            for record in results:
                order_sn = str(record.get("order_sn") or "").strip()
                sea_type = str(record.get("sea_type") or "").strip()
                sku_qty = record.get("sku_qty") or {}
                if not order_sn or not sku_qty:
                    continue
                await update_shipment_with_quantities(order_sn, sea_type, sku_qty)
        except Exception as exc:
            self.logger.error("更新发货单失败: %s", exc, exc_info=True)
            self._send_text_reply(f"❌ 更新发货单失败: {exc}", incoming_message)
            return

        try:
            notify_records = [
                {
                    "shop": str(item.get("shop") or ""),
                    "sea_type": str(item.get("sea_type") or ""),
                    "shipment_no": str(item.get("shipment_no") or ""),
                    "order_sn": str(item.get("order_sn") or ""),
                }
                for item in results
            ]
            notify_logistics(notify_records)
            self._send_text_reply("✅ 已通知物流人员。", incoming_message)
        except Exception as exc:
            self.logger.error("通知物流失败: %s", exc, exc_info=True)
            self._send_text_reply(f"⚠️ 通知物流失败: {exc}", incoming_message)

        try:
            grouped: dict[tuple[str, str], dict] = {}
            for item in results:
                shop = str(item.get("shop") or "").strip()
                sea_type = str(item.get("sea_type") or "").strip()
                country = str(item.get("country") or "").strip()
                if not shop or not sea_type or not country:
                    continue
                key = (shop, sea_type)
                entry = grouped.get(key)
                if entry and entry.get("country") != country:
                    raise ValueError(
                        f"店铺 {shop} 运输方式 {sea_type} 国家不一致: {entry.get('country')} vs {country}"
                    )
                grouped[key] = {"shop": shop, "sea_type": sea_type, "country": country}

            for entry in grouped.values():
                register_invoice_number(entry["shop"], entry["country"], entry["sea_type"])
            self._send_text_reply("✅ 发票号登记完成。", incoming_message)
        except Exception as exc:
            self.logger.error("发票号登记失败: %s", exc, exc_info=True)
            self._send_text_reply(f"⚠️ 发票号登记失败: {exc}", incoming_message)

        try:
            self._send_text_reply("🚀 开始处理海卡装箱清单模板...", incoming_message)
            await asyncio.to_thread(process_packing_templates, results, self.logger)
            self._send_text_reply("✅ 海卡装箱清单模板处理完成。", incoming_message)
        except Exception as exc:
            self.logger.error("处理装箱清单模板失败: %s", exc, exc_info=True)
            self._send_text_reply(f"⚠️ 处理装箱清单模板失败: {exc}", incoming_message)

        sea_ka_orders = [
            str(item.get("order_sn") or "").strip()
            for item in results
            if str(item.get("sea_type") or "").strip() == config.SEA_TYPE_KA
        ]
        sea_ka_orders = [o for o in sea_ka_orders if o]
        if sea_ka_orders:
            set_pending_haika(sea_ka_orders)
            prompt = (
                "请上传海卡发货单Excel（装箱信息Sheet）。"
            )
            try:
                send_user_text(config.LOGISTICS_USER_ID, prompt)
            except Exception:
                pass
            self._send_text_reply(prompt, incoming_message)

    def _build_summary_reply(
        self,
        *,
        merged_df,
        sku_count: int,
        missing_count: int,
        added_count: int,
        add_errors: dict,
        stats: dict,
        shipment_nos: list[str],
    ) -> str:
        total_rows = len(merged_df)
        forced = stats.get('forced_by_remark', 0)
        adjusted_groups = stats.get('adjusted_groups', 0)
        opener_shipments = stats.get('opener_shipments', []) or []
        reply = (
            "✅ 处理完成：\n"
            f"行数：{total_rows}\n"
            f"SKU数：{sku_count}\n"
            f"运输方式缺失SKU：{missing_count}\n"
            f"新增SKU：{added_count}\n"
            f"备注强制海派：{forced}\n"
            f"规则修正批次：{adjusted_groups}\n"
        )
        if opener_shipments:
            preview = ", ".join(opener_shipments[:8])
            suffix = "..." if len(opener_shipments) > 8 else ""
            reply += f"含开孔器发货单号：{preview}{suffix}\n"
        if add_errors:
            preview = ", ".join(list(add_errors.keys())[:5])
            suffix = "..." if len(add_errors) > 5 else ""
            reply += f"⚠️ 以下SKU补充失败：{preview}{suffix}\n"
        if shipment_nos:
            preview = ", ".join(shipment_nos[:8])
            suffix = "..." if len(shipment_nos) > 8 else ""
            reply += (
                "\n是否删除发货单（来自装箱信息Sheet的发货单号）？\n"
                f"发货单号：{preview}{suffix}\n"
                "回复“是”删除，回复“否”取消；确认后继续生成发货单流程。"
            )
        else:
            reply += "\n未找到发货单号，跳过删除提示。"
        return reply

    def _extract_sender_user_id(self, incoming_message) -> Optional[str]:
        sender_id = getattr(incoming_message, 'sender_id', None)
        sender_staff_id = getattr(incoming_message, 'sender_staff_id', None) or getattr(incoming_message, 'senderStaffId', None)
        return sender_staff_id or sender_id

    def _extract_text_content(self, incoming_message) -> Optional[str]:
        text = None
        if hasattr(incoming_message, 'text') and incoming_message.text is not None:
            text_obj = incoming_message.text
            if isinstance(text_obj, str):
                text = text_obj
            elif isinstance(text_obj, dict):
                text = text_obj.get('content') or text_obj.get('text')
            else:
                text = getattr(text_obj, 'content', None) or getattr(text_obj, 'text', None)
        if not text and hasattr(incoming_message, 'content'):
            text = getattr(incoming_message, 'content', None)
        if not text and hasattr(incoming_message, 'text_content'):
            text = getattr(incoming_message, 'text_content', None)
        return str(text).strip() if text else None

    def _extract_file_info(self, incoming_message, raw_data):
        candidates = []
        if hasattr(incoming_message, 'content'):
            candidates.append(getattr(incoming_message, 'content'))
        if hasattr(incoming_message, 'file'):
            candidates.append(getattr(incoming_message, 'file'))
        if isinstance(raw_data, str):
            try:
                raw_data = json.loads(raw_data)
            except Exception:
                raw_data = None
        if isinstance(raw_data, dict):
            candidates.append(raw_data.get('content'))
            candidates.append(raw_data.get('file'))
        for candidate in candidates:
            if not candidate:
                continue
            if isinstance(candidate, dict):
                return candidate
            if isinstance(candidate, str):
                try:
                    parsed = json.loads(candidate)
                except Exception:
                    parsed = None
                if isinstance(parsed, dict):
                    return parsed
            try:
                value = vars(candidate)
            except Exception:
                value = None
            if isinstance(value, dict):
                return value
        return None

    def _create_timestamp_dir(self, base_dir: str) -> str:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = os.path.join(base_dir, timestamp)
        counter = 1
        while os.path.exists(target):
            target = os.path.join(base_dir, f"{timestamp}-{counter}")
            counter += 1
        os.makedirs(target, exist_ok=True)
        return target

    def _send_text_reply(self, text: str, incoming_message):
        try:
            self.reply_text(text, incoming_message)
        except Exception as exc:
            self.logger.error(f"发送文本回复失败: {exc}")

    def _is_yes_text(self, text: str) -> bool:
        normalized = text.strip().lower()
        return normalized in {"是", "是的", "对", "好的", "ok", "okay", "yes", "y"}

    def _is_no_text(self, text: str) -> bool:
        normalized = text.strip().lower()
        return normalized in {"否", "不是", "不对", "no", "n"}
