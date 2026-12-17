"""Order agent. Reads the signed-in customer's orders through backend tools."""

from app.agents.state import append_trace, mark_completed
from app.tools.orders import get_customer_orders, get_delivery_status, get_order_details


def run_order_agent(state: dict) -> dict:
    customer_id = state["customer_id"]
    intent = state.get("intent")
    order_id = state.get("order_id")
    if intent == "list_orders":
        result = get_customer_orders(customer_id)
        summary = "Loaded the signed-in customer's orders."
    elif not order_id:
        result = {
            "ok": False,
            "error": "missing_order_id",
            "message": "Which order should I use? Order IDs look like ORD-1001.",
        }
        summary = result["message"]
    elif intent == "delivery_status":
        result = get_delivery_status(order_id, customer_id)
        summary = "Loaded delivery details." if result.get("ok") else result.get("message", "Delivery lookup failed.")
    else:
        result = get_order_details(order_id, customer_id)
        summary = "Loaded order details." if result.get("ok") else result.get("message", "Order lookup failed.")
    status = "success" if result.get("ok") else "error"
    return {
        "order_result": result,
        "completed_agents": mark_completed(state, "order"),
        "trace": append_trace(state, "order", status, summary),
    }
