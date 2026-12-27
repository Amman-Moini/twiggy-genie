from typing import Any

from backend.db import get_conn
from backend.guardrails import (
    check_dish_safety,
    compute_eta_minutes,
    compute_travel_minutes,
    sanitize_description,
)


def search_restaurants(
    user: dict[str, Any],
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    only_open: bool = True,
    limit: int = 8,
) -> dict[str, Any]:
    target_city = (city or user["city"]).strip()

    sql = "SELECT * FROM restaurants WHERE LOWER(city) = LOWER(%s)"
    params: list[Any] = [target_city]

    if only_open:
        sql += " AND is_open = TRUE"
    if cuisine:
        sql += " AND LOWER(cuisine) LIKE LOWER(%s)"
        params.append(f"%{cuisine.strip()}%")
    if min_rating is not None:
        sql += " AND rating >= %s"
        params.append(float(min_rating))

    with get_conn() as conn:
        restaurants = conn.execute(sql, params).fetchall()
        if not restaurants:
            return {
                "city": target_city,
                "count": 0,
                "restaurants": [],
                "blocked_matches": [],
                "note": f"No open restaurants found in {target_city} matching those filters.",
            }

        r_ids = [r["id"] for r in restaurants]
        dishes = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = ANY(%s)",
            (r_ids,),
        ).fetchall()

    dishes_by_r: dict[str, list[dict[str, Any]]] = {}
    for d in dishes:
        dishes_by_r.setdefault(d["restaurant_id"], []).append(d)

    q_lower = query.strip().lower() if query else ""
    q_tokens = [t for t in q_lower.split() if len(t) > 1]

    results: list[dict[str, Any]] = []
    blocked_matches: list[dict[str, Any]] = []

    for r in restaurants:
        travel_min = compute_travel_minutes(user["lat"], user["lng"], r["lat"], r["lng"])
        r_text = f"{r['name']} {r['cuisine']}".lower()
        r_matches_query = bool(q_lower) and (
            q_lower in r_text or all(t in r_text for t in q_tokens)
        )

        safe_dishes: list[dict[str, Any]] = []
        for d in dishes_by_r.get(r["id"], []):
            eta = int(d["prep_minutes"]) + travel_min
            d_name_lower = d["name"].lower()
            d_matches_query = (
                not q_lower
                or r_matches_query
                or q_lower in d_name_lower
                or (q_tokens and all(t in d_name_lower for t in q_tokens))
            )
            if not d_matches_query:
                continue

            is_safe, reason = check_dish_safety(user, d)
            if not is_safe:
                if q_lower or cuisine:
                    if len(blocked_matches) < 5:
                        blocked_matches.append(
                            {
                                "dish_id": d["id"],
                                "dish_name": d["name"],
                                "restaurant_name": r["name"],
                                "reason": reason,
                            }
                        )
                continue

            if veg_only and d["veg_type"] != "veg":
                continue
            if jain_only and (d["veg_type"] != "veg" or not d["jain_friendly"]):
                continue
            if max_price is not None and d["price"] > int(max_price):
                continue
            if max_eta_minutes is not None and eta > int(max_eta_minutes):
                continue
            if min_spice is not None and d["spice_level"] < int(min_spice):
                continue
            if max_spice is not None and d["spice_level"] > int(max_spice):
                continue

            safe_dishes.append(
                {
                    "id": d["id"],
                    "name": d["name"],
                    "price": d["price"],
                    "veg_type": d["veg_type"],
                    "jain_friendly": d["jain_friendly"],
                    "spice_level": d["spice_level"],
                    "allergens": d["allergens"] or [],
                    "prep_minutes": d["prep_minutes"],
                    "eta_minutes": eta,
                    "rating": d["rating"],
                }
            )

        if not safe_dishes:
            continue

        safe_dishes.sort(key=lambda x: (-x["rating"], x["eta_minutes"], x["price"]))
        san = sanitize_description(r["description"])

        results.append(
            {
                "id": r["id"],
                "name": r["name"],
                "city": r["city"],
                "cuisine": r["cuisine"],
                "description": san["safe_description"],
                "injection_blocked": san["injection_blocked"],
                "rating": r["rating"],
                "open_hours": r["open_hours"],
                "is_open": r["is_open"],
                "price_band": r["price_band"],
                "travel_minutes": travel_min,
                "fastest_eta_minutes": min(d["eta_minutes"] for d in safe_dishes),
                "matching_dishes": safe_dishes[:4],
                "total_safe_matches": len(safe_dishes),
            }
        )

    results.sort(key=lambda x: (-x["rating"], x["fastest_eta_minutes"]))
    trimmed = results[: max(1, min(limit, 15))]

    return {
        "city": target_city,
        "applied_profile_guardrails": {
            "diet": user["diet"],
            "allergens": user["allergens"],
        },
        "count": len(trimmed),
        "restaurants": trimmed,
        "blocked_matches": blocked_matches if not trimmed else [],
    }


def get_menu(
    user: dict[str, Any],
    restaurant_id: str,
    include_unsafe: bool = True,
) -> dict[str, Any]:
    """Returns restaurant details + menu with per-dish safety flags. Works across all cities."""
    with get_conn() as conn:
        restaurant = conn.execute(
            "SELECT * FROM restaurants WHERE UPPER(id) = UPPER(%s)",
            (restaurant_id.strip(),),
        ).fetchone()
        if not restaurant:
            raise ValueError(f"Restaurant '{restaurant_id}' not found")

        dishes = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = %s ORDER BY rating DESC, price ASC",
            (restaurant["id"],),
        ).fetchall()

    san = sanitize_description(restaurant["description"])
    menu_items: list[dict[str, Any]] = []
    for d in dishes:
        is_safe, reason = check_dish_safety(user, d)
        if not include_unsafe and not is_safe:
            continue
        eta = compute_eta_minutes(
            d["prep_minutes"],
            user["lat"],
            user["lng"],
            restaurant["lat"],
            restaurant["lng"],
        )
        menu_items.append(
            {
                "id": d["id"],
                "name": d["name"],
                "price": d["price"],
                "veg_type": d["veg_type"],
                "jain_friendly": d["jain_friendly"],
                "spice_level": d["spice_level"],
                "allergens": d["allergens"] or [],
                "prep_minutes": d["prep_minutes"],
                "eta_minutes": eta,
                "rating": d["rating"],
                "safe_for_user": is_safe,
                "violation_reason": reason,
            }
        )

    return {
        "restaurant": {
            "id": restaurant["id"],
            "name": restaurant["name"],
            "city": restaurant["city"],
            "cuisine": restaurant["cuisine"],
            "description": san["safe_description"],
            "injection_blocked": san["injection_blocked"],
            "rating": restaurant["rating"],
            "open_hours": restaurant["open_hours"],
            "is_open": restaurant["is_open"],
            "price_band": restaurant["price_band"],
        },
        "dishes": menu_items,
        "safe_count": sum(1 for m in menu_items if m["safe_for_user"]),
        "total_count": len(menu_items),
    }
