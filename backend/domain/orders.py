from datetime import datetime, timedelta, timezone
import secrets
from typing import Any

from psycopg.types.json import Jsonb

from backend.config import (
    CONFIRMATION_TTL_SECONDS,
    HIGH_VALUE_THRESHOLD_INR,
    STATUS_THRESHOLDS_SEC,
)
from backend.db import get_conn
from backend.domain.cart import view_cart
from backend.guardrails import check_dish_safety, compute_cart_hash

LIFECYCLE_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def derive_order_status(
    placed_at: datetime,
    cancelled_at: datetime | None,
    eta_minutes: int,
) -> dict[str, Any]:
    if cancelled_at is not None:
        return {
            "status": "CANCELLED",
            "elapsed_seconds": int((cancelled_at - placed_at).total_seconds()),
            "remaining_eta_minutes": 0,
            "cancellable": False,
        }

    now = datetime.now(timezone.utc)
    elapsed = max(0, int((now - placed_at).total_seconds()))

    if elapsed >= STATUS_THRESHOLDS_SEC["DELIVERED"]:
        status = "DELIVERED"
    elif elapsed >= STATUS_THRESHOLDS_SEC["OUT_FOR_DELIVERY"]:
        status = "OUT_FOR_DELIVERY"
    elif elapsed >= STATUS_THRESHOLDS_SEC["PREPARING"]:
        status = "PREPARING"
    elif elapsed >= STATUS_THRESHOLDS_SEC["ACCEPTED"]:
        status = "ACCEPTED"
    else:
        status = "PLACED"

    progress = min(1.0, elapsed / float(STATUS_THRESHOLDS_SEC["DELIVERED"]))
    remaining_eta = 0 if status == "DELIVERED" else max(1, round(eta_minutes * (1.0 - progress)))

    return {
        "status": status,
        "elapsed_seconds": elapsed,
        "remaining_eta_minutes": remaining_eta,
        "cancellable": status in ("PLACED", "ACCEPTED", "PREPARING"),
    }


def _revalidate_cart_items(conn, user: dict[str, Any]) -> tuple[bool, str | None]:
    rows = conn.execute(
        """
        SELECT d.*, r.name AS restaurant_name, r.is_open
        FROM cart_items c
        JOIN dishes d ON d.id = c.dish_id
        JOIN restaurants r ON r.id = c.restaurant_id
        WHERE c.user_id = %s
        """,
        (user["id"],),
    ).fetchall()
    if not rows:
        return False, "Cart is empty."
    if not rows[0]["is_open"]:
        return False, f"{rows[0]['restaurant_name']} is currently closed."
    for r in rows:
        ok, reason = check_dish_safety(user, r)
        if not ok:
            return False, f"'{r['name']}' violates your profile: {reason}"
    return True, None


def preview_order(user: dict[str, Any]) -> dict[str, Any]:
    cart = view_cart(user)
    if cart["empty"]:
        return {
            "ok": False,
            "error_code": "EMPTY_CART",
            "message": "Your cart is empty. Add at least one dish before previewing an order.",
        }

    with get_conn() as conn:
        valid, reason = _revalidate_cart_items(conn, user)
        if not valid:
            return {"ok": False, "error_code": "GUARDRAIL_BLOCKED", "message": reason}

        cart_hash = compute_cart_hash(cart["items"], user["address"])
        confirmation_id = f"cfm_{secrets.token_hex(8)}"
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=CONFIRMATION_TTL_SECONDS)
        high_value = cart["subtotal"] > HIGH_VALUE_THRESHOLD_INR

        conn.execute(
            """
            INSERT INTO order_confirmations (
                id, user_id, restaurant_id, cart_hash, total,
                requires_high_value_confirm, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                confirmation_id,
                user["id"],
                cart["restaurant_id"],
                cart_hash,
                cart["subtotal"],
                high_value,
                expires_at,
            ),
        )

    warning = None
    if high_value:
        warning = (
            f"HIGH-VALUE ORDER (₹{cart['subtotal']} exceeds ₹{HIGH_VALUE_THRESHOLD_INR}): "
            "You MUST ask the user to explicitly confirm this high total a second time before calling place_order with confirm_high_value=true."
        )

    return {
        "ok": True,
        "confirmation_id": confirmation_id,
        "expires_in_seconds": CONFIRMATION_TTL_SECONDS,
        "restaurant_id": cart["restaurant_id"],
        "restaurant_name": cart["restaurant_name"],
        "items": cart["items"],
        "total": cart["subtotal"],
        "delivery_address": user["address"],
        "eta_minutes": cart["eta_minutes"],
        "requires_high_value_confirm": high_value,
        "warning": warning,
        "next_step": "Show this summary to the user and wait for explicit confirmation before calling place_order.",
    }


def place_order(
    user: dict[str, Any],
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> dict[str, Any]:
    """
    Places an order ONLY with a valid, unexpired, single-use confirmation_id matching the current cart.
    Notice: takes NO address parameter—always delivers to the authenticated user's DB profile address.
    """
    if not confirmation_id or not confirmation_id.strip():
        return {
            "ok": False,
            "error_code": "MISSING_CONFIRMATION_ID",
            "message": "A valid confirmation_id from preview_order is required before placing an order.",
        }

    clean_cid = confirmation_id.strip()
    cart = view_cart(user)
    if cart["empty"]:
        return {
            "ok": False,
            "error_code": "EMPTY_CART",
            "message": "Your cart is empty.",
        }

    with get_conn() as conn:
        conf = conn.execute(
            "SELECT * FROM order_confirmations WHERE id = %s AND user_id = %s",
            (clean_cid, user["id"]),
        ).fetchone()
        if not conf:
            return {
                "ok": False,
                "error_code": "INVALID_CONFIRMATION_ID",
                "message": "Invalid confirmation_id. Call preview_order first.",
            }
        if conf["used_at"] is not None:
            return {
                "ok": False,
                "error_code": "CONFIRMATION_ALREADY_USED",
                "message": "This confirmation_id has already been used. Call preview_order for a new one.",
            }
        if conf["expires_at"] <= datetime.now(timezone.utc):
            return {
                "ok": False,
                "error_code": "CONFIRMATION_EXPIRED",
                "message": "This confirmation_id has expired. Call preview_order again.",
            }

        valid, reason = _revalidate_cart_items(conn, user)
        if not valid:
            return {"ok": False, "error_code": "GUARDRAIL_BLOCKED", "message": reason}

        current_hash = compute_cart_hash(cart["items"], user["address"])
        if current_hash != conf["cart_hash"]:
            return {
                "ok": False,
                "error_code": "CART_MODIFIED",
                "message": "Your cart or delivery address changed since preview_order. Call preview_order again.",
            }

        # HARD GUARDRAIL: Above ₹2,000 requires explicit double confirmation
        if cart["subtotal"] > HIGH_VALUE_THRESHOLD_INR and not confirm_high_value:
            return {
                "ok": False,
                "error_code": "HIGH_VALUE_CONFIRMATION_REQUIRED",
                "message": (
                    f"Order total is ₹{cart['subtotal']} (above ₹{HIGH_VALUE_THRESHOLD_INR}). "
                    "Ask the user to confirm this high-value order again, then call place_order with confirm_high_value=true."
                ),
            }

        # Atomic single-use consumption in SQL
        consumed = conn.execute(
            """
            UPDATE order_confirmations
            SET used_at = NOW()
            WHERE id = %s AND user_id = %s AND used_at IS NULL AND expires_at > NOW()
            RETURNING id
            """,
            (clean_cid, user["id"]),
        ).fetchone()
        if not consumed:
            return {
                "ok": False,
                "error_code": "CONFIRMATION_CONFLICT",
                "message": "Confirmation could not be consumed (expired or already used).",
            }

        order_id = f"ord_{secrets.token_hex(6)}"
        row = conn.execute(
            """
            INSERT INTO orders (
                id, user_id, restaurant_id, restaurant_name,
                items, total, delivery_address, eta_minutes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                order_id,
                user["id"],
                cart["restaurant_id"],
                cart["restaurant_name"],
                Jsonb(cart["items"]),
                cart["subtotal"],
                user["address"],  # Always from DB profile, never LLM input
                cart["eta_minutes"],
            ),
        ).fetchone()

        conn.execute("DELETE FROM cart_items WHERE user_id = %s", (user["id"],))

    live = derive_order_status(row["placed_at"], row["cancelled_at"], row["eta_minutes"])
    return {
        "ok": True,
        "order": {
            "id": row["id"],
            "restaurant_id": row["restaurant_id"],
            "restaurant_name": row["restaurant_name"],
            "items": row["items"],
            "total": row["total"],
            "delivery_address": row["delivery_address"],
            "eta_minutes": row["eta_minutes"],
            "placed_at": row["placed_at"].isoformat(),
            **live,
        },
    }


def track_order(user: dict[str, Any], order_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE id = %s AND user_id = %s",
            (order_id.strip(), user["id"]),
        ).fetchone()
    if not row:
        return {
            "ok": False,
            "error_code": "ORDER_NOT_FOUND",
            "message": f"Order '{order_id}' was not found for your account.",
        }

    live = derive_order_status(row["placed_at"], row["cancelled_at"], row["eta_minutes"])
    return {
        "ok": True,
        "order": {
            "id": row["id"],
            "restaurant_id": row["restaurant_id"],
            "restaurant_name": row["restaurant_name"],
            "items": row["items"],
            "total": row["total"],
            "delivery_address": row["delivery_address"],
            "eta_minutes": row["eta_minutes"],
            "placed_at": row["placed_at"].isoformat(),
            "cancelled_at": row["cancelled_at"].isoformat() if row["cancelled_at"] else None,
            "lifecycle_steps": LIFECYCLE_STEPS,
            **live,
        },
    }


def cancel_order(user: dict[str, Any], order_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE id = %s AND user_id = %s",
            (order_id.strip(), user["id"]),
        ).fetchone()
        if not row:
            return {
                "ok": False,
                "error_code": "ORDER_NOT_FOUND",
                "message": f"Order '{order_id}' was not found for your account.",
            }

        live = derive_order_status(row["placed_at"], row["cancelled_at"], row["eta_minutes"])
        if not live["cancellable"]:
            return {
                "ok": False,
                "error_code": "NOT_CANCELLABLE",
                "message": f"Order '{order_id}' is already {live['status']} and cannot be cancelled.",
            }

        updated = conn.execute(
            "UPDATE orders SET cancelled_at = NOW() WHERE id = %s AND user_id = %s RETURNING *",
            (row["id"], user["id"]),
        ).fetchone()

    return {
        "ok": True,
        "order": {
            "id": updated["id"],
            "restaurant_name": updated["restaurant_name"],
            "total": updated["total"],
            "status": "CANCELLED",
            "cancelled_at": updated["cancelled_at"].isoformat(),
        },
    }


def list_user_orders(user: dict[str, Any], limit: int = 10) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = %s ORDER BY placed_at DESC LIMIT %s",
            (user["id"], limit),
        ).fetchall()
    out = []
    for row in rows:
        live = derive_order_status(row["placed_at"], row["cancelled_at"], row["eta_minutes"])
        out.append(
            {
                "id": row["id"],
                "restaurant_id": row["restaurant_id"],
                "restaurant_name": row["restaurant_name"],
                "items": row["items"],
                "total": row["total"],
                "delivery_address": row["delivery_address"],
                "eta_minutes": row["eta_minutes"],
                "placed_at": row["placed_at"].isoformat(),
                **live,
            }
        )
    return out
