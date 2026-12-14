"""Read-only JSON lookup tools for NovaTech Store Helpdesk Agent (Feature 2)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ORDERS_PATH = DATA_DIR / "orders.json"
INVENTORY_PATH = DATA_DIR / "inventory.json"


def _load_json(path: Path) -> list[dict[str, Any]]:
    """Load a JSON list from disk."""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _normalize_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    cleaned = re.sub(r"[\s.\-()]+", "", phone.strip())
    if cleaned.startswith("+84"):
        cleaned = "0" + cleaned[3:]
    elif cleaned.startswith("84") and len(cleaned) >= 10:
        cleaned = "0" + cleaned[2:]
    return cleaned or None


def _normalize_order_id(order_id: str | None) -> str | None:
    if not order_id:
        return None
    cleaned = order_id.strip().upper()
    return cleaned or None


def _format_order(order: dict[str, Any]) -> dict[str, Any]:
    return {
        "order_id": order["order_id"],
        "phone": order["phone"],
        "customer_name": order["customer_name"],
        "status": order["status"],
        "status_vi": order["status_vi"],
        "estimated_delivery": order["estimated_delivery"],
        "total_vnd": order["total_vnd"],
        "items": [
            {"sku": item["sku"], "name": item["name"], "qty": item["qty"]}
            for item in order["items"]
        ],
    }


def lookup_order(
    order_id: str | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    """Tra cứu thông tin và trạng thái đơn hàng theo mã đơn (order_id) hoặc số điện thoại (phone)."""
    norm_id = _normalize_order_id(order_id)
    norm_phone = _normalize_phone(phone)

    if not norm_id and not norm_phone:
        return {
            "found": False,
            "error": "Thiếu thông tin tra cứu. Cần cung cấp order_id hoặc phone.",
        }

    orders = _load_json(ORDERS_PATH)

    if norm_id:
        for order in orders:
            if order["order_id"].upper() == norm_id:
                if norm_phone and _normalize_phone(order["phone"]) != norm_phone:
                    return {
                        "found": False,
                        "order_id": norm_id,
                        "message": "Tìm thấy mã đơn hàng nhưng số điện thoại không khớp.",
                    }
                return {"found": True, "orders": [_format_order(order)]}
        return {
            "found": False,
            "order_id": norm_id,
            "message": f"Không tìm thấy đơn hàng có mã {norm_id}.",
        }

    matched = [
        _format_order(order)
        for order in orders
        if _normalize_phone(order["phone"]) == norm_phone
    ]
    if not matched:
        return {
            "found": False,
            "phone": norm_phone,
            "message": f"Không tìm thấy đơn hàng nào gắn với số điện thoại {norm_phone}.",
        }
    return {"found": True, "orders": matched}


def check_inventory(query: str) -> dict[str, Any]:
    """Tra cứu tồn kho, giá bán và phiên bản của sản phẩm theo tên, từ khóa hoặc mã SKU."""
    cleaned_query = (query or "").strip().lower()
    if not cleaned_query:
        return {
            "found": False,
            "error": "Thiếu từ khóa sản phẩm hoặc mã SKU để kiểm tra tồn kho.",
        }

    inventory = _load_json(INVENTORY_PATH)
    tokens = [tok for tok in cleaned_query.split() if tok]

    matches: list[dict[str, Any]] = []
    for item in inventory:
        haystack = f"{item['sku']} {item['name']} {item['category']}".lower()
        if cleaned_query in haystack or all(tok in haystack for tok in tokens):
            matches.append(
                {
                    "sku": item["sku"],
                    "name": item["name"],
                    "price_vnd": item["price_vnd"],
                    "stock": item["stock"],
                    "in_stock": item["stock"] > 0,
                    "variants": item["variants"],
                }
            )

    if not matches:
        return {
            "found": False,
            "query": query.strip(),
            "items": [],
            "message": f"Không tìm thấy sản phẩm nào khớp với '{query.strip()}'.",
        }

    return {"found": True, "count": len(matches), "items": matches}


TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "lookup_order": lookup_order,
    "check_inventory": check_inventory,
}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_order",
            "description": (
                "Tra cứu trạng thái và chi tiết đơn hàng của NovaTech Store. "
                "Cần truyền ít nhất một trong hai tham số: order_id (vd: ORD-1002) hoặc phone (vd: 0901234567)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": ["string", "null"],
                        "description": "Mã đơn hàng cần tra cứu, ví dụ ORD-1002.",
                    },
                    "phone": {
                        "type": ["string", "null"],
                        "description": "Số điện thoại khách hàng dùng để đặt đơn, ví dụ 0901234567.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_inventory",
            "description": (
                "Kiểm tra tồn kho, số lượng còn lại, giá bán và phiên bản sản phẩm theo tên, từ khóa hoặc mã SKU."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Tên sản phẩm, từ khóa hoặc mã SKU, ví dụ 'KeyChron K2 Pro' hoặc 'chuột'.",
                    }
                },
                "required": ["query"],
            },
        },
    },
]


if __name__ == "__main__":
    cases = [
        ("lookup_order by order_id + phone", lookup_order(order_id="ORD-1002", phone="0901234567")),
        ("lookup_order by phone only", lookup_order(phone="0901234567")),
        ("lookup_order not found", lookup_order(order_id="ORD-9999")),
        ("lookup_order missing args", lookup_order()),
        ("check_inventory found", check_inventory("KeyChron K2 Pro")),
        ("check_inventory not found", check_inventory("laptop gaming")),
    ]
    for label, result in cases:
        print(f"=== {label} ===")
        print(json.dumps(result, ensure_ascii=False, indent=2))
