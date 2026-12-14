"""Minimum Helpdesk Agent loop with step budget and loop detection (s1_03 & s1_04)."""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from src.schemas import (
    IntentClassification,
    get_intent_json_schema,
    parse_intent_output,
)
from src.tools import TOOL_SCHEMAS, TOOLS

SYSTEM_PROMPT = (
    "Bạn là trợ lý CSKH của NovaTech Store (cửa hàng thiết bị và phụ kiện công nghệ). "
    "Hãy dùng các tool tra cứu (lookup_order, check_inventory) để lấy dữ liệu chính xác "
    "trước khi trả lời khách hàng. Không tự bịa thông tin đơn hàng hay tồn kho. "
    "Nếu thiếu mã đơn/SĐT hoặc yêu cầu vượt thẩm quyền (đổi trả, hoàn tiền, khiếu nại), "
    "hãy thông báo rõ ràng hoặc chuyển cho nhân viên CSKH."
)

_ORDER_ID_RE = re.compile(r"\b(ORD[-_]?\d+)\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)((?:\+?84|0)(?:[\s.\-]?\d){8,10})(?!\d)")


@dataclass
class LoopDetector:
    """Detect repeated actions or repeated observations within a sliding step window."""

    repeat_threshold: int = 3
    window_size: int = 8
    _action_history: deque[str] = field(default_factory=deque)
    _observation_history: deque[str] = field(default_factory=deque)

    def _canonical(self, name: str, payload: dict[str, Any]) -> str:
        return f"{name}:{json.dumps(payload, sort_keys=True, ensure_ascii=False)}"

    def record_action(self, tool_name: str, args: dict[str, Any]) -> str | None:
        sig = self._canonical(tool_name, args)
        self._action_history.append(sig)
        if len(self._action_history) > self.window_size:
            self._action_history.popleft()
        count = sum(1 for item in self._action_history if item == sig)
        if count >= self.repeat_threshold:
            return (
                f"Phát hiện lặp action '{tool_name}' với cùng tham số {args} "
                f"({count} lần liên tiếp/trong cửa sổ {self.window_size})."
            )
        return None

    def record_observation(self, tool_name: str, observation: dict[str, Any]) -> str | None:
        sig = self._canonical(tool_name, observation)
        self._observation_history.append(sig)
        if len(self._observation_history) > self.window_size:
            self._observation_history.popleft()
        count = sum(1 for item in self._observation_history if item == sig)
        if count >= self.repeat_threshold:
            return (
                f"Phát hiện lặp observation từ '{tool_name}': kết quả trả về giống hệt "
                f"({count} lần trong cửa sổ {self.window_size})."
            )
        return None


def _extract_product_keyword(text: str) -> str | None:
    lowered = text.lower()
    known_keywords = [
        "keychron k2 pro",
        "keychron",
        "mx master 3s",
        "logitech",
        "sony wh-1000xm5",
        "wh-1000xm5",
        "ugreen",
        "hub usb-c",
        "giá đỡ laptop",
        "cáp sạc",
        "anker",
        "bàn phím",
        "chuột",
        "tai nghe",
    ]
    for kw in known_keywords:
        if kw in lowered:
            return kw
    return None


def _fake_classify_intent(user_message: str) -> IntentClassification:
    """Deterministic offline intent + entity extractor matching Feature 1 schema."""
    text = user_message.strip()
    lowered = text.lower()

    order_match = _ORDER_ID_RE.search(text)
    order_id = order_match.group(1).upper().replace("_", "-") if order_match else None

    phone_match = _PHONE_RE.search(text)
    phone = re.sub(r"[\s.\-()]+", "", phone_match.group(1)) if phone_match else None

    product_name = _extract_product_keyword(text)

    if any(k in lowered for k in ["đổi trả", "đổi mới", "hoàn tiền", "bảo hành", "bị lỗi", "kẹt phím", "hỏng"]):
        intent = "return_refund"
        reason = "Khách hàng yêu cầu đổi trả, bảo hành hoặc hoàn tiền."
    elif any(k in lowered for k in ["tồn kho", "còn hàng", "hết hàng", "còn không", "giá bao nhiêu", "giá bán"]):
        intent = "inventory_check"
        reason = "Khách hàng hỏi tình trạng tồn kho hoặc giá sản phẩm."
    elif any(k in lowered for k in ["đổi địa chỉ", "hủy đơn", "huỷ đơn", "khiếu nại", "nhân viên", "ticket", "giao thiếu"]):
        intent = "support_ticket"
        reason = "Khách hàng cần xử lý sự cố/đổi thông tin đơn hàng hoặc gặp nhân viên."
    elif any(k in lowered for k in ["chính sách", "phí ship", "phí vận chuyển", "bao lâu nhận", "thanh toán"]):
        intent = "policy_inquiry"
        reason = "Khách hàng hỏi về chính sách bán hàng, giao nhận hoặc thanh toán."
    elif any(k in lowered for k in ["đơn hàng", "giao tới đâu", "trạng thái đơn", "kiểm tra đơn", "tra đơn"]) or order_id:
        intent = "order_tracking"
        reason = "Khách hàng tra cứu trạng thái hoặc thông tin đơn hàng."
    elif product_name:
        intent = "inventory_check"
        reason = "Khách hàng hỏi thông tin sản phẩm trong cửa hàng."
    else:
        intent = "out_of_scope"
        reason = "Nội dung không thuộc các nhóm hỗ trợ chuẩn của NovaTech Store."

    return IntentClassification(
        intent=intent,
        order_id=order_id,
        phone=phone,
        product_name=product_name,
        reason=reason,
    )


def _create_openai_client() -> tuple[Any, str]:
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    fitai_key = os.getenv("FITAI_API_KEY")
    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")

    if fitai_key:
        base_url = os.getenv("FITAI_BASE_URL", "https://api-fit.hcmus.edu.vn/v1")
        model = os.getenv("HELPDESK_MODEL", "Qwen-27B")
        return OpenAI(api_key=fitai_key, base_url=base_url), model
    if openrouter_key:
        model = os.getenv("HELPDESK_MODEL", "openai/gpt-4o-mini")
        return OpenAI(api_key=openrouter_key, base_url="https://openrouter.ai/api/v1"), model
    if openai_key:
        model = os.getenv("HELPDESK_MODEL", "gpt-4o-mini")
        return OpenAI(api_key=openai_key), model
    raise RuntimeError(
        "Không tìm thấy FITAI_API_KEY, OPENROUTER_API_KEY hoặc OPENAI_API_KEY để chạy chế độ --real."
    )


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def classify_intent(
    user_message: str,
    fake: bool = True,
    max_retries: int = 2,
) -> IntentClassification:
    """Classify customer intent and extract order_id/phone using Pydantic validation."""
    if fake:
        return _fake_classify_intent(user_message)

    client, model = _create_openai_client()
    schema_str = json.dumps(get_intent_json_schema(), ensure_ascii=False)
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                "Phân loại ý định khách hàng NovaTech Store và chỉ trả về JSON hợp lệ theo schema:\n"
                f"{schema_str}"
            ),
        },
        {"role": "user", "content": user_message},
    ]

    last_error = ""
    for _ in range(max_retries + 1):
        resp = client.chat.completions.create(model=model, messages=messages, temperature=0)
        raw = _strip_think_tags(resp.choices[0].message.content or "")
        try:
            return parse_intent_output(raw)
        except (ValidationError, ValueError) as exc:
            last_error = str(exc)
            messages.append({"role": "assistant", "content": raw})
            messages.append(
                {
                    "role": "user",
                    "content": f"JSON không hợp lệ theo schema ({last_error}). Hãy sửa và chỉ trả về JSON.",
                }
            )
    raise ValueError(f"Không thể parse IntentClassification sau retry: {last_error}")


def _fake_model_turn(
    messages: list[dict[str, Any]],
    classified: IntentClassification,
    step: int,
    simulate_loop: bool = False,
) -> dict[str, Any]:
    """Offline model simulator producing either tool_calls or final response."""
    if simulate_loop:
        target_order = classified.order_id or "ORD-9999"
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": f"call_loop_{step}",
                    "name": "lookup_order",
                    "args": {"order_id": target_order},
                }
            ],
        }

    tool_messages = [m for m in messages if m["role"] == "tool"]

    if not tool_messages:
        if classified.intent in ("order_tracking", "return_refund", "support_ticket"):
            if classified.order_id or classified.phone:
                args: dict[str, Any] = {}
                if classified.order_id:
                    args["order_id"] = classified.order_id
                if classified.phone:
                    args["phone"] = classified.phone
                return {
                    "content": "",
                    "tool_calls": [
                        {"id": f"call_{step}_1", "name": "lookup_order", "args": args}
                    ],
                }
            return {
                "content": (
                    "Để hỗ trợ kiểm tra yêu cầu này, bạn vui lòng cung cấp mã đơn hàng "
                    "(ví dụ ORD-1002) hoặc số điện thoại đã đặt hàng giúp NovaTech Store nhé."
                ),
                "tool_calls": [],
            }

        if classified.intent == "inventory_check":
            query = classified.product_name or messages[1]["content"]
            return {
                "content": "",
                "tool_calls": [
                    {"id": f"call_{step}_1", "name": "check_inventory", "args": {"query": query}}
                ],
            }

        if classified.intent == "policy_inquiry":
            return {
                "content": (
                    "Chính sách NovaTech Store: Hỗ trợ đổi trả miễn phí trong 7 ngày nếu sản phẩm lỗi kỹ thuật "
                    "hoặc giao nhầm mẫu, bảo hành chính hãng 12 tháng, và thời gian giao hàng dự kiến 2-3 ngày làm việc."
                ),
                "tool_calls": [],
            }

        return {
            "content": (
                "Xin lỗi, yêu cầu này nằm ngoài phạm vi hỗ trợ tự động của NovaTech Store. "
                "Bạn vui lòng nêu rõ mã đơn hàng, tên sản phẩm hoặc vấn đề cần hỗ trợ nhé."
            ),
            "tool_calls": [],
        }

    last_obs = json.loads(tool_messages[-1]["content"])

    if classified.intent == "order_tracking":
        if not last_obs.get("found"):
            return {
                "content": last_obs.get("message")
                or last_obs.get("error")
                or "Không tìm thấy thông tin đơn hàng phù hợp.",
                "tool_calls": [],
            }
        lines = []
        for o in last_obs["orders"]:
            items_str = ", ".join(f"{it['name']} (x{it['qty']})" for it in o["items"])
            lines.append(
                f"Đơn {o['order_id']} ({o['customer_name']}): {o['status_vi']}. "
                f"Sản phẩm: {items_str}. Tổng tiền: {o['total_vnd']:,}đ. "
                f"Dự kiến giao: {o['estimated_delivery']}."
            )
        return {"content": " | ".join(lines), "tool_calls": []}

    if classified.intent == "inventory_check":
        if not last_obs.get("found"):
            return {
                "content": last_obs.get("message")
                or "Hiện chưa tìm thấy sản phẩm này trong kho của NovaTech Store.",
                "tool_calls": [],
            }
        lines = []
        for it in last_obs["items"]:
            stock_txt = f"Còn {it['stock']} sản phẩm" if it["in_stock"] else "Tạm hết hàng"
            variants_txt = ", ".join(it["variants"])
            lines.append(
                f"{it['name']} (SKU: {it['sku']}): {stock_txt}, giá {it['price_vnd']:,}đ "
                f"(Phiên bản: {variants_txt})."
            )
        return {"content": "\n".join(lines), "tool_calls": []}

    if classified.intent == "return_refund":
        if last_obs.get("found"):
            order_id = last_obs["orders"][0]["order_id"]
            return {
                "content": (
                    f"Đã xác nhận đơn hàng {order_id} trong hệ thống. Yêu cầu đổi trả/bảo hành "
                    "cần nhân viên CSKH kiểm tra tình trạng và phê duyệt. Yêu cầu của bạn đã được chuyển tới bộ phận hỗ trợ."
                ),
                "tool_calls": [],
            }
        return {
            "content": (
                f"Chưa xác minh được đơn hàng ({last_obs.get('message', 'không tìm thấy')}). "
                "Vui lòng kiểm tra lại mã đơn hoặc số điện thoại để tiếp tục hỗ trợ đổi trả."
            ),
            "tool_calls": [],
        }

    if classified.intent == "support_ticket":
        if last_obs.get("found"):
            order_id = last_obs["orders"][0]["order_id"]
            return {
                "content": (
                    f"Đã tìm thấy đơn {order_id} (trạng thái: {last_obs['orders'][0]['status_vi']}). "
                    "Yêu cầu thay đổi/hỗ trợ gấp cần nhân viên CSKH xử lý trực tiếp, mình đã ghi nhận để chuyển cho nhân viên."
                ),
                "tool_calls": [],
            }
        return {
            "content": "Không tìm thấy đơn hàng khớp thông tin. Mình xin chuyển yêu cầu sang nhân viên CSKH kiểm tra thêm.",
            "tool_calls": [],
        }

    return {"content": "Đã ghi nhận thông tin và phản hồi khách hàng.", "tool_calls": []}


def _real_model_turn(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Call OpenRouter/OpenAI Chat Completions with tool schemas."""
    client, model = _create_openai_client()
    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=TOOL_SCHEMAS,
        temperature=0,
    )
    msg = resp.choices[0].message
    parsed_calls: list[dict[str, Any]] = []
    if msg.tool_calls:
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            parsed_calls.append(
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "args": args,
                }
            )
    return {"content": _strip_think_tags(msg.content or ""), "tool_calls": parsed_calls}


def run_helpdesk_agent(
    user_message: str,
    budget: int = 5,
    loop_threshold: int = 3,
    fake: bool = True,
    simulate_loop: bool = False,
) -> dict[str, Any]:
    """Execute the Helpdesk Agent loop with step budget and loop detection."""
    if budget < 1:
        raise ValueError("budget phải >= 1")

    classified = classify_intent(user_message, fake=fake)
    detector = LoopDetector(repeat_threshold=loop_threshold)
    trace: list[dict[str, Any]] = []

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    for step in range(1, budget + 1):
        if fake:
            reply = _fake_model_turn(
                messages, classified, step=step, simulate_loop=simulate_loop
            )
        else:
            reply = _real_model_turn(messages)

        tool_calls = reply.get("tool_calls", [])
        assistant_entry: dict[str, Any] = {
            "role": "assistant",
            "content": reply.get("content", ""),
        }
        if tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "id": c["id"],
                    "type": "function",
                    "function": {
                        "name": c["name"],
                        "arguments": json.dumps(c["args"], ensure_ascii=False),
                    },
                }
                for c in tool_calls
            ]
        messages.append(assistant_entry)

        if not tool_calls:
            trace.append(
                {
                    "step": step,
                    "event": "final_answer",
                    "content": reply.get("content", ""),
                }
            )
            return {
                "status": "completed",
                "stop_reason": "final_answer",
                "steps_used": step,
                "budget": budget,
                "classified_intent": classified.model_dump(),
                "answer": reply.get("content", ""),
                "trace": trace,
            }

        for call in tool_calls:
            tool_name = call["name"]
            args = call.get("args") or {}

            loop_msg = detector.record_action(tool_name, args)
            if loop_msg:
                trace.append(
                    {
                        "step": step,
                        "event": "loop_detected",
                        "tool": tool_name,
                        "args": args,
                        "detail": loop_msg,
                    }
                )
                return {
                    "status": "loop_detected",
                    "stop_reason": loop_msg,
                    "steps_used": step,
                    "budget": budget,
                    "classified_intent": classified.model_dump(),
                    "answer": (
                        f"Agent đã tự động dừng ở bước {step} vì phát hiện lặp ({loop_msg}) "
                        "và chuyển yêu cầu cho nhân viên CSKH xử lý."
                    ),
                    "trace": trace,
                }

            if tool_name not in TOOLS:
                observation: dict[str, Any] = {
                    "found": False,
                    "error": (
                        f"Tool '{tool_name}' không tồn tại. "
                        f"Chỉ được gọi: {list(TOOLS.keys())}."
                    ),
                }
            else:
                try:
                    observation = TOOLS[tool_name](**args)
                except TypeError as exc:
                    observation = {
                        "found": False,
                        "error": f"Tham số gọi tool '{tool_name}' không hợp lệ: {exc}",
                    }

            obs_loop_msg = detector.record_observation(tool_name, observation)
            trace.append(
                {
                    "step": step,
                    "event": "tool_call",
                    "tool": tool_name,
                    "args": args,
                    "observation": observation,
                }
            )

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(observation, ensure_ascii=False),
                }
            )

            if obs_loop_msg:
                trace.append(
                    {
                        "step": step,
                        "event": "loop_detected",
                        "tool": tool_name,
                        "args": args,
                        "detail": obs_loop_msg,
                    }
                )
                return {
                    "status": "loop_detected",
                    "stop_reason": obs_loop_msg,
                    "steps_used": step,
                    "budget": budget,
                    "classified_intent": classified.model_dump(),
                    "answer": (
                        f"Agent đã tự động dừng ở bước {step} vì kết quả tool lặp lại "
                        f"({obs_loop_msg}) và chuyển yêu cầu cho nhân viên CSKH."
                    ),
                    "trace": trace,
                }

    trace.append(
        {
            "step": budget,
            "event": "budget_exhausted",
            "detail": f"Đã chạm trần ngân sách {budget} bước mà chưa có câu trả lời cuối.",
        }
    )
    return {
        "status": "budget_exhausted",
        "stop_reason": f"Hết ngân sách {budget} bước",
        "steps_used": budget,
        "budget": budget,
        "classified_intent": classified.model_dump(),
        "answer": (
            f"Agent đã dừng vì hết ngân sách {budget} bước trước khi hoàn tất câu trả lời. "
            "Yêu cầu đã được ghi nhận để nhân viên CSKH kiểm tra."
        ),
        "trace": trace,
    }


def format_run_report(query: str, result: dict[str, Any]) -> str:
    """Format an agent execution result and trace into readable plain text."""
    lines = [
        f"Query: {query}",
        f"Intent JSON: {json.dumps(result['classified_intent'], ensure_ascii=False)}",
        f"Status: {result['status']} | Steps: {result['steps_used']}/{result['budget']} | Stop reason: {result['stop_reason']}",
        "Trace:",
    ]
    for item in result["trace"]:
        step = item["step"]
        event = item["event"]
        if event == "tool_call":
            lines.append(
                f"  - Step {step} [TOOL] {item['tool']}({json.dumps(item['args'], ensure_ascii=False)}) -> "
                f"{json.dumps(item['observation'], ensure_ascii=False)}"
            )
        elif event == "final_answer":
            lines.append(f"  - Step {step} [FINAL] {item['content']}")
        else:
            lines.append(f"  - Step {step} [{event.upper()}] {item.get('detail', '')}")
    lines.append(f"Answer: {result['answer']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="NovaTech Store Helpdesk Agent")
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Câu hỏi khách hàng cần xử lý. Nếu bỏ trống sẽ chạy bộ demo kiểm tra vòng lặp.",
    )
    parser.add_argument("--budget", type=int, default=5, help="Ngân sách số bước tối đa.")
    parser.add_argument(
        "--loop-threshold",
        type=int,
        default=3,
        help="Số lần lặp tối đa trước khi dừng (mặc định 3).",
    )
    parser.add_argument(
        "--real",
        action="store_true",
        help="Dùng LLM thật qua OPENROUTER_API_KEY hoặc OPENAI_API_KEY.",
    )
    parser.add_argument(
        "--simulate-loop",
        action="store_true",
        help="Giả lập model bị kẹt gọi lặp tool (chỉ dùng với chế độ offline).",
    )
    args = parser.parse_args()

    fake = not args.real
    if args.query:
        res = run_helpdesk_agent(
            args.query,
            budget=args.budget,
            loop_threshold=args.loop_threshold,
            fake=fake,
            simulate_loop=args.simulate_loop,
        )
        print(format_run_report(args.query, res))
        return

    demo_runs = [
        (
            "1) Normal flow (s1_03)",
            "Kiểm tra giúp mình đơn hàng ORD-1002 giao tới đâu rồi, SĐT 0901234567.",
            {"budget": 5, "simulate_loop": False},
        ),
        (
            "2) Budget exhausted (s1_03 --budget 1)",
            "Bàn phím cơ KeyChron K2 Pro còn hàng không shop?",
            {"budget": 1, "simulate_loop": False},
        ),
        (
            "3) Loop detector stops at 3rd repeat (s1_04)",
            "Tra giúp mình đơn ORD-9999 với.",
            {"budget": 8, "simulate_loop": True},
        ),
    ]
    for title, query, opts in demo_runs:
        print(f"=== {title} ===")
        res = run_helpdesk_agent(
            query,
            budget=opts["budget"],
            loop_threshold=args.loop_threshold,
            fake=fake,
            simulate_loop=opts["simulate_loop"],
        )
        print(format_run_report(query, res))
        print()


if __name__ == "__main__":
    main()
