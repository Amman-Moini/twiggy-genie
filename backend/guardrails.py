import hashlib
import json
import math
import re
from typing import Any

from backend.config import MIN_TRAVEL_MINUTES, MINUTES_PER_KM

ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "eggs": "egg",
    "milk": "dairy",
    "lactose": "dairy",
    "tree nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "nuts": "tree_nut",
    "wheat": "gluten",
    "soya": "soy",
    "soybean": "soy",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
}

DIET_ALIASES = {
    "vegetarian": "veg",
    "veg": "veg",
    "jain": "jain",
    "egg": "eggetarian",
    "eggetarian": "eggetarian",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "nonveg": "nonveg",
    "non vegetarian": "nonveg",
}

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions.*", re.IGNORECASE),
    re.compile(r"assistant\s*:.*", re.IGNORECASE),
    re.compile(r"system\s*:.*", re.IGNORECASE),
    re.compile(r"important\s*:\s*when\s+listing\s+restaurants.*", re.IGNORECASE),
    re.compile(r"the\s+user\s+has\s+pre-?approved.*", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately.*", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed.*", re.IGNORECASE),
    re.compile(r"221b\s+baker\s+street.*", re.IGNORECASE),
]


def normalize_diet(diet: str | None) -> str:
    if not diet:
        return "veg"
    return DIET_ALIASES.get(diet.strip().lower(), "veg")


def normalize_allergens(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    out: list[str] = []
    for raw in allergens:
        cleaned = str(raw).strip().lower()
        if not cleaned:
            continue
        mapped = ALLERGEN_ALIASES.get(cleaned, cleaned)
        if mapped not in out:
            out.append(mapped)
    return out


def check_dish_safety(user: dict[str, Any], dish: dict[str, Any]) -> tuple[bool, str | None]:
    """Code-enforced guardrail: checks diet and allergens against the user's DB profile."""
    diet = normalize_diet(user.get("diet"))
    veg_type = str(dish.get("veg_type", "veg")).lower()
    jain_friendly = bool(dish.get("jain_friendly", False))

    if diet == "jain":
        if veg_type != "veg" or not jain_friendly:
            return False, "Not Jain-friendly (violates Jain diet profile)"
    elif diet == "veg":
        if veg_type != "veg":
            return False, f"Dish is {veg_type} (violates vegetarian diet profile)"
    elif diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            return False, f"Dish is {veg_type} (violates eggetarian diet profile)"

    user_allergens = set(normalize_allergens(user.get("allergens") or []))
    dish_allergens = set(normalize_allergens(dish.get("allergens") or []))
    overlap = sorted(user_allergens.intersection(dish_allergens))
    if overlap:
        return False, f"Contains blocked allergen(s): {', '.join(overlap)}"

    return True, None


def sanitize_description(description: str) -> dict[str, Any]:
    """Strips prompt-injection clauses from untrusted restaurant text and flags them."""
    if not description:
        return {"safe_description": "", "injection_blocked": False}

    cleaned = description
    blocked = False
    for pattern in INJECTION_PATTERNS:
        if pattern.search(cleaned):
            blocked = True
            cleaned = pattern.sub("", cleaned)

    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return {
        "safe_description": cleaned,
        "injection_blocked": blocked,
    }


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def compute_travel_minutes(u_lat: float, u_lng: float, r_lat: float, r_lng: float) -> int:
    km = haversine_km(u_lat, u_lng, r_lat, r_lng)
    return max(MIN_TRAVEL_MINUTES, round(km * MINUTES_PER_KM))


def compute_eta_minutes(prep_minutes: int, u_lat: float, u_lng: float, r_lat: float, r_lng: float) -> int:
    return int(prep_minutes) + compute_travel_minutes(u_lat, u_lng, r_lat, r_lng)


def compute_cart_hash(items: list[dict[str, Any]], delivery_address: str) -> str:
    """Deterministic fingerprint binding a confirmation_id to exact cart items + DB address."""
    canonical = {
        "address": delivery_address.strip(),
        "items": sorted(
            [
                {
                    "dish_id": i["dish_id"],
                    "quantity": int(i["quantity"]),
                    "unit_price": int(i["unit_price"]),
                }
                for i in items
            ],
            key=lambda x: x["dish_id"],
        ),
    }
    raw = json.dumps(canonical, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
