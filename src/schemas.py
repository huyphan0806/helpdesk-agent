"""Pydantic schemas for customer intent classification (Feature 1)."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

IntentType = Literal[
    "order_tracking",
    "inventory_check",
    "return_refund",
    "policy_inquiry",
    "support_ticket",
    "out_of_scope",
]

_PHONE_PATTERN = re.compile(r"^(\+?84|0)\d{8,10}$")


class IntentClassification(BaseModel):
    """Structured output schema for classifying a customer helpdesk request."""

    model_config = ConfigDict(extra="forbid")

    intent: IntentType = Field(
        description=(
            "Loại ý định của khách hàng: order_tracking, inventory_check, "
            "return_refund, policy_inquiry, support_ticket, hoặc out_of_scope."
        )
    )
    order_id: str | None = Field(
        default=None,
        description="Mã đơn hàng trích xuất từ tin nhắn (vd: ORD-1001), hoặc null nếu không có.",
    )
    phone: str | None = Field(
        default=None,
        description="Số điện thoại khách hàng (vd: 0901234567), hoặc null nếu không có.",
    )
    product_name: str | None = Field(
        default=None,
        description="Tên hoặc từ khóa sản phẩm được nhắc tới nếu có, hoặc null.",
    )
    reason: str = Field(
        default="",
        description="Giải thích ngắn gọn lý do phân loại ý định dựa trên nội dung tin nhắn.",
    )

    @field_validator("order_id", mode="before")
    @classmethod
    def normalize_order_id(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip().upper()
        return cleaned or None

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = re.sub(r"[\s.\-()]+", "", str(value).strip())
        if not cleaned:
            return None
        if not _PHONE_PATTERN.match(cleaned):
            raise ValueError(
                "Số điện thoại không hợp lệ (cần bắt đầu bằng 0 hoặc +84 và gồm 9-11 chữ số)."
            )
        return cleaned

    @field_validator("product_name", mode="before")
    @classmethod
    def normalize_product_name(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


def strip_json_fence(raw_text: str) -> str:
    """Remove optional markdown ```json ... ``` fences around model output."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
            return "\n".join(lines[1:-1]).strip()
    return text


def parse_intent_output(raw_text: str) -> IntentClassification:
    """Parse and validate raw JSON text from an LLM into IntentClassification."""
    cleaned = strip_json_fence(raw_text)
    return IntentClassification.model_validate_json(cleaned)


def get_intent_json_schema() -> dict[str, Any]:
    """Return the JSON Schema dictionary for IntentClassification."""
    return IntentClassification.model_json_schema()


if __name__ == "__main__":
    print("=== IntentClassification JSON Schema ===")
    print(json.dumps(get_intent_json_schema(), ensure_ascii=False, indent=2))

    valid_samples = [
        '{"intent": "order_tracking", "order_id": "ord-1002", "phone": "090 123 4567", "reason": "Khách hỏi tiến độ giao đơn ORD-1002"}',
        '```json\n{"intent": "inventory_check", "order_id": null, "phone": null, "product_name": "KeyChron K2 Pro", "reason": "Khách hỏi tồn kho bàn phím"}\n```',
        '{"intent": "return_refund", "order_id": "ORD-1001", "phone": "0912345678", "reason": "Khách yêu cầu đổi sản phẩm bị lỗi"}',
    ]

    print("\n=== Valid Samples ===")
    for idx, raw in enumerate(valid_samples, start=1):
        parsed = parse_intent_output(raw)
        print(f"Sample {idx}: {parsed.model_dump_json()}")

    invalid_samples = [
        '{"intent": "unknown_intent", "order_id": null, "phone": null}',
        '{"intent": "order_tracking", "order_id": "ORD-1003", "phone": "abc-123"}',
    ]

    print("\n=== Invalid Samples (Expected ValidationError) ===")
    for idx, raw in enumerate(invalid_samples, start=1):
        try:
            parse_intent_output(raw)
        except ValidationError as exc:
            errors = [{"loc": err["loc"], "msg": err["msg"]} for err in exc.errors()]
            print(f"Invalid {idx} caught: {errors}")
