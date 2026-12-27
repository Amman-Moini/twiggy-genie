from typing import Any

from backend.config import HIGH_VALUE_THRESHOLD_INR
from backend.db import get_conn
from backend.guardrails import check_dish_safety, compute_travel_minutes


def view_cart(user: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                c.dish_id, c.quantity, c.restaurant_id,
                d.name AS dish_name, d.price AS unit_price, d.veg_type,
                d.jain_friendly, d.spice_level, d.allergens, d.prep_minutes,
                r.name AS restaurant_name, r.city AS restaurant_city,
                r.is_open, r.lat AS r_lat, r.lng AS r_lng
            FROM cart_items c
            JOIN dishes d ON d.id = c.dish_id
            JOIN restaurants r ON r.id = c.restaurant_id
            WHERE c.user_id = %s
            ORDER BY c.id ASC
            """,
            (user["id"],),
        ).fetchall()

    if not rows:
        return {
            "empty": True,
            "restaurant_id": None,
            "restaurant_name": None,
            "is_open": None,
            "items": [],
            "item_count": 0,
            "subtotal": 0,
            "eta_minutes": 0,
            "delivery_address": user["address"],
            "requires_high_value_confirm": False,
        }

    first = rows[0]
    travel_min = compute_travel_minutes(
        user["lat"], user["lng"], first["r_lat"], first["r_lng"]
    )
    max_prep = max(int(r["prep_minutes"]) for r in rows)
    items = [
        {
            "dish_id": r["dish_id"],
            "name": r["dish_name"],
            "quantity": int(r["quantity"]),
            "unit_price": int(r["unit_price"]),
            "line_total": int(r["unit_price"]) * int(r["quantity"]),
            "veg_type": r["veg_type"],
            "spice_level": r["spice_level"],
            "allergens": r["allergens"] or [],
        }
        for r in rows
    ]
    subtotal = sum(i["line_total"] for i in items)
    return {
        "empty": False,
        "restaurant_id": first["restaurant_id"],
        "restaurant_name": first["restaurant_name"],
        "restaurant_city": first["restaurant_city"],
        "is_open": bool(first["is_open"]),
        "items": items,
        "item_count": sum(i["quantity"] for i in items),
        "subtotal": subtotal,
        "eta_minutes": max_prep + travel_min,
        "delivery_address": user["address"],
        "requires_high_value_confirm": subtotal > HIGH_VALUE_THRESHOLD_INR,
    }


def add_to_cart(
    user: dict[str, Any],
    dish_id: str,
    quantity: int = 1,
    mode: str = "add",
    replace_cart: bool = False,
) -> dict[str, Any]:
    """
    Adds/updates/removes a dish in the authenticated user's cart.
    Hard-enforces in code: closed restaurant block, diet & allergen guardrails, single-restaurant cart.
    """
    clean_mode = (mode or "add").strip().lower()
    if clean_mode not in ("add", "set"):
        raise ValueError("mode must be 'add' or 'set'")

    qty = int(quantity)
    clean_dish_id = dish_id.strip().upper()

    # Removal shortcut: mode='set' with quantity <= 0
    if clean_mode == "set" and qty <= 0:
        with get_conn() as conn:
            conn.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND dish_id = %s",
                (user["id"], clean_dish_id),
            )
        return {"ok": True, "action": "removed", "cart": view_cart(user)}

    if qty <= 0:
        raise ValueError("quantity must be at least 1 when mode='add'")
    if qty > 50:
        raise ValueError("quantity cannot exceed 50 per item")

    with get_conn() as conn:
        dish = conn.execute(
            """
            SELECT d.*, r.name AS restaurant_name, r.is_open AS restaurant_is_open
            FROM dishes d
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE UPPER(d.id) = %s
            """,
            (clean_dish_id,),
        ).fetchone()

        if not dish:
            return {
                "ok": False,
                "error_code": "DISH_NOT_FOUND",
                "message": f"Dish '{dish_id}' does not exist.",
            }

        # HARD GUARDRAIL 1: Closed restaurant cannot take orders
        if not dish["restaurant_is_open"]:
            return {
                "ok": False,
                "error_code": "RESTAURANT_CLOSED",
                "message": f"{dish['restaurant_name']} ({dish['restaurant_id']}) is currently closed and cannot take orders.",
            }

        # HARD GUARDRAIL 2: Diet & Allergen enforcement in code
        is_safe, reason = check_dish_safety(user, dish)
        if not is_safe:
            return {
                "ok": False,
                "error_code": "GUARDRAIL_BLOCKED",
                "message": f"Blocked adding '{dish['name']}': {reason}.",
            }

        # Single-restaurant cart enforcement
        existing_rest = conn.execute(
            "SELECT DISTINCT restaurant_id FROM cart_items WHERE user_id = %s",
            (user["id"],),
        ).fetchone()
        if existing_rest and existing_rest["restaurant_id"] != dish["restaurant_id"]:
            if not replace_cart:
                return {
                    "ok": False,
                    "error_code": "DIFFERENT_RESTAURANT",
                    "message": (
                        f"Your cart already has items from restaurant {existing_rest['restaurant_id']}. "
                        f"Pass replace_cart=true to replace your cart with items from {dish['restaurant_name']}."
                    ),
                }
            conn.execute("DELETE FROM cart_items WHERE user_id = %s", (user["id"],))

        if clean_mode == "set":
            conn.execute(
                """
                INSERT INTO cart_items (user_id, restaurant_id, dish_id, quantity)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id, dish_id)
                DO UPDATE SET quantity = EXCLUDED.quantity
                """,
                (user["id"], dish["restaurant_id"], dish["id"], qty),
            )
        else:
            conn.execute(
                """
                INSERT INTO cart_items (user_id, restaurant_id, dish_id, quantity)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id, dish_id)
                DO UPDATE SET quantity = cart_items.quantity + EXCLUDED.quantity
                """,
                (user["id"], dish["restaurant_id"], dish["id"], qty),
            )

    return {
        "ok": True,
        "action": "updated" if clean_mode == "set" else "added",
        "dish_added": {
            "id": dish["id"],
            "name": dish["name"],
            "price": dish["price"],
            "restaurant_name": dish["restaurant_name"],
        },
        "cart": view_cart(user),
    }


def clear_cart(user: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("DELETE FROM cart_items WHERE user_id = %s", (user["id"],))
    return {"ok": True, "cart": view_cart(user)}
