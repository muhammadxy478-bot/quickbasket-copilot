from __future__ import annotations

import json
import re
import sqlite3
import threading
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii


ORDER_ID_PATTERN = re.compile(r"^#?[ ]*(?:QB)[ ]*-?[ ]*(\d{4})$", re.IGNORECASE)
TICKET_CATEGORIES = {
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
}
TICKET_PRIORITIES = {"low", "normal", "high", "urgent"}
REFUND_REASONS = {
    "damaged",
    "wrong_item",
    "missing",
    "expired",
    "not_working",
    "changed_mind",
}


def normalize_order_id(text: str) -> str | None:
    if not isinstance(text, str):
        return None
    match = ORDER_ID_PATTERN.fullmatch(text.strip())
    if not match:
        return None
    return f"QB-{match.group(1)}"


class Store:
    def __init__(
        self,
        data_dir: str = "data",
        today: str | None = None,
        db_path: str | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        with (self.data_dir / "orders.json").open("r", encoding="utf-8") as file:
            self._orders = json.load(file)
        with (self.data_dir / "products.json").open("r", encoding="utf-8") as file:
            self._products = json.load(file)

        self.today = today if today is not None else store_today()
        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._ticket_counter = 0
        self._refund_counter = 0
        self._db_lock = threading.RLock()
        self._db: sqlite3.Connection | None = None
        if db_path is not None:
            if db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(db_path, check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._initialize_database()
            self._refresh_persistent_data()

    def _initialize_database(self) -> None:
        if self._db is None:
            return
        with self._db_lock:
            self._db.execute(
                """
                CREATE TABLE IF NOT EXISTS store_tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    summary TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    order_id TEXT
                )
                """
            )
            self._db.execute(
                """
                CREATE TABLE IF NOT EXISTS refunds (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    UNIQUE(order_id, sku)
                )
                """
            )
            self._db.commit()

    def _refresh_persistent_data(self) -> None:
        if self._db is None:
            return
        with self._db_lock:
            self._tickets = [
                {
                    "ticket_id": f"T-{int(row['id']):04d}",
                    "summary": str(row["summary"]),
                    "category": str(row["category"]),
                    "priority": str(row["priority"]),
                    "order_id": row["order_id"],
                }
                for row in self._db.execute(
                    "SELECT id, summary, category, priority, order_id "
                    "FROM store_tickets ORDER BY id"
                )
            ]
            self._refunds = [
                {
                    "refund_id": f"RF-{int(row['id']):04d}",
                    "order_id": str(row["order_id"]),
                    "sku": str(row["sku"]),
                    "reason": str(row["reason"]),
                    "amount": int(row["amount"]),
                }
                for row in self._db.execute(
                    "SELECT id, order_id, sku, reason, amount FROM refunds ORDER BY id"
                )
            ]
            self._ticket_counter = len(self._tickets)
            self._refund_counter = len(self._refunds)

    def _find_order(self, order_id: str) -> dict[str, Any] | None:
        normalized = normalize_order_id(order_id)
        if normalized is None:
            return None
        for order in self._orders:
            if str(order.get("order_id", "")).upper() == normalized:
                return order
        return None

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        order = self._find_order(order_id)
        if order is None:
            return None

        product_by_sku = {
            str(product["sku"]).upper(): product for product in self._products
        }
        items = []
        for item in order.get("items", []):
            sku = str(item["sku"])
            product = product_by_sku.get(sku.upper())
            qty = int(item["qty"])
            price = int(item["price"])
            items.append({
                "sku": sku,
                "name": product["name"] if product else "",
                "category": product["category"] if product else "",
                "qty": qty,
                "price": price,
                "line_total": qty * price,
            })

        phone_digits = re.sub(r"\D", "", str(order.get("phone", "")))
        if len(phone_digits) >= 6:
            phone = f"{phone_digits[:4]}-{'*' * 5}{phone_digits[-2:]}"
        else:
            phone = mask_pii(str(order.get("phone", "")))

        return {
            "order_id": str(order["order_id"]),
            "customer_name": str(order.get("customer_name", "")),
            "phone": phone,
            "area": str(order.get("area", "")),
            "note": mask_pii(str(order.get("note", ""))),
            "status": str(order.get("status", "")),
            "placed_on": order.get("placed_on"),
            "delivered_on": order.get("delivered_on"),
            "items": items,
            "delivery_fee": int(order.get("delivery_fee", 0)),
            "total": int(order.get("total", 0)),
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        if not isinstance(query, str) or not query.strip():
            return []

        needle = query.strip().lower()
        matches = []
        for product in self._products:
            name = str(product.get("name", "")).lower()
            sku = str(product.get("sku", "")).lower()
            if needle in name or needle in sku:
                matches.append({
                    "sku": product["sku"],
                    "name": product["name"],
                    "category": product["category"],
                    "price": int(product["price"]),
                    "in_stock": bool(product["in_stock"]),
                })
                if len(matches) == 5:
                    break
        return matches

    @staticmethod
    def _normalize_reason(reason: str) -> str | None:
        if not isinstance(reason, str):
            return None
        normalized = reason.strip().lower().replace("-", "_").replace(" ", "_")
        while "__" in normalized:
            normalized = normalized.replace("__", "_")
        if normalized not in REFUND_REASONS:
            return None
        return normalized

    def _check_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        order = self._find_order(order_id)
        if order is None:
            return {"eligible": False, "amount": 0,
                    "message": "Order not found"}
        if order.get("status") != "delivered":
            return {"eligible": False, "amount": 0,
                    "message": "Only delivered orders can be refunded"}

        normalized_sku = str(sku).strip().upper() if isinstance(sku, str) else ""
        matched_item = None
        for item in order.get("items", []):
            if str(item.get("sku", "")).upper() == normalized_sku:
                matched_item = item
                break
        if matched_item is None:
            return {"eligible": False, "amount": 0,
                    "message": "SKU not found in order"}

        normalized_reason = self._normalize_reason(reason)
        if normalized_reason is None:
            return {"eligible": False, "amount": 0,
                    "message": "Invalid refund reason"}

        product = next(
            (
                product for product in self._products
                if str(product.get("sku", "")).upper() == normalized_sku
            ),
            None,
        )
        category = (
            str(product["category"])
            if product is not None
            else str(matched_item.get("category", ""))
        )

        allowed = normalized_reason in {"damaged", "wrong_item", "missing"}
        allowed = allowed or (
            normalized_reason == "expired"
            and category in {"fresh", "grocery"}
        )
        allowed = allowed or (
            normalized_reason == "not_working" and category == "electronics"
        )
        allowed = allowed or (
            normalized_reason == "changed_mind"
            and category in {"grocery", "household"}
        )
        if not allowed:
            return {"eligible": False, "amount": 0,
                    "message": "Reason is not allowed for this category"}

        delivered_on = order.get("delivered_on")
        if not delivered_on:
            return {"eligible": False, "amount": 0,
                    "message": "Delivered date is missing"}
        try:
            delivery_date = date.fromisoformat(str(delivered_on))
            today = date.fromisoformat(str(self.today))
        except (TypeError, ValueError):
            return {"eligible": False, "amount": 0,
                    "message": "Invalid delivery date"}

        elapsed_days = (today - delivery_date).days
        limit = 1 if category == "fresh" else 7
        if elapsed_days < 0 or elapsed_days > limit:
            return {"eligible": False, "amount": 0,
                    "message": "Refund window has expired"}

        refund_key = (str(order["order_id"]).upper(), normalized_sku)
        if refund_key in {
            (str(refund["order_id"]).upper(), str(refund["sku"]).upper())
            for refund in self._refunds
        }:
            return {"eligible": False, "amount": 0,
                    "message": "This item line has already been refunded"}

        amount = int(matched_item["qty"]) * int(matched_item["price"])
        return {"eligible": True, "amount": amount,
                "message": "Refund eligible"}

    def check_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        if self._db is not None:
            self._refresh_persistent_data()
        return self._check_refund(order_id, sku, reason)

    def issue_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        if self._db is not None:
            with self._db_lock:
                try:
                    self._db.execute("BEGIN IMMEDIATE")
                    self._refresh_persistent_data()
                    check = self._check_refund(order_id, sku, reason)
                    if not check["eligible"]:
                        self._db.rollback()
                        return {"ok": False, "error": check["message"]}

                    order = self._find_order(order_id)
                    normalized_sku = str(sku).strip().upper()
                    normalized_reason = self._normalize_reason(reason)
                    cursor = self._db.execute(
                        "INSERT INTO refunds (order_id, sku, reason, amount) "
                        "VALUES (?, ?, ?, ?)",
                        (
                            str(order["order_id"]),
                            normalized_sku,
                            normalized_reason,
                            int(check["amount"]),
                        ),
                    )
                    self._db.commit()
                    refund_id = f"RF-{int(cursor.lastrowid):04d}"
                    self._refresh_persistent_data()
                    return {
                        "ok": True,
                        "refund_id": refund_id,
                        "amount": int(check["amount"]),
                    }
                except sqlite3.IntegrityError:
                    self._db.rollback()
                    return {
                        "ok": False,
                        "error": "This item line has already been refunded",
                    }
                except Exception:
                    self._db.rollback()
                    raise

        check = self._check_refund(order_id, sku, reason)
        if not check["eligible"]:
            return {"ok": False, "error": check["message"]}

        order = self._find_order(order_id)
        normalized_sku = str(sku).strip().upper()
        normalized_reason = self._normalize_reason(reason)
        self._refund_counter += 1
        refund_id = f"RF-{self._refund_counter:04d}"
        refund = {
            "refund_id": refund_id,
            "order_id": str(order["order_id"]),
            "sku": normalized_sku,
            "reason": normalized_reason,
            "amount": int(check["amount"]),
        }
        self._refunds.append(refund)
        return {
            "ok": True,
            "refund_id": refund_id,
            "amount": int(check["amount"]),
        }

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(summary, str) or not 1 <= len(summary) <= 200:
            return {"ok": False, "error": "Summary must be 1 to 200 characters"}
        if category not in TICKET_CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category"}
        if priority not in TICKET_PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority"}

        normalized_order_id = None
        if order_id is not None:
            normalized_order_id = normalize_order_id(order_id)
            if normalized_order_id is None or self._find_order(order_id) is None:
                return {"ok": False, "error": "Order not found"}

        if self._db is not None:
            with self._db_lock:
                cursor = self._db.execute(
                    "INSERT INTO store_tickets "
                    "(summary, category, priority, order_id) VALUES (?, ?, ?, ?)",
                    (summary, category, priority, normalized_order_id),
                )
                self._db.commit()
                ticket_id = f"T-{int(cursor.lastrowid):04d}"
                self._refresh_persistent_data()
                return {"ok": True, "ticket_id": ticket_id}

        self._ticket_counter += 1
        ticket_id = f"T-{self._ticket_counter:04d}"
        self._tickets.append({
            "ticket_id": ticket_id,
            "summary": summary,
            "category": category,
            "priority": priority,
            "order_id": normalized_order_id,
        })
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        if self._db is not None:
            self._refresh_persistent_data()
        return deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        if self._db is not None:
            self._refresh_persistent_data()
        return deepcopy(self._refunds)

    def close(self) -> None:
        if self._db is not None:
            with self._db_lock:
                self._db.close()
                self._db = None
