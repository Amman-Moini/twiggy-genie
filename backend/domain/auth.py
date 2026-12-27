import hashlib
import secrets
from typing import Any

import bcrypt
from psycopg.types.json import Jsonb

from backend.config import CITY_CENTROIDS
from backend.db import get_conn
from backend.guardrails import normalize_allergens, normalize_diet


def _resolve_city(city: str | None) -> tuple[str, float, float]:
    if city:
        for known, coords in CITY_CENTROIDS.items():
            if known.lower() == city.strip().lower():
                return known, coords[0], coords[1]
    return "Bengaluru", CITY_CENTROIDS["Bengaluru"][0], CITY_CENTROIDS["Bengaluru"][1]


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "city": row["city"],
        "address": row["address"],
        "lat": row["lat"],
        "lng": row["lng"],
        "diet": row["diet"],
        "allergens": row["allergens"] or [],
        "default_budget": row["default_budget"],
    }


def _mint_token(conn, user_id: str) -> str:
    raw_token = f"twg_{secrets.token_urlsafe(32)}"
    token_id = f"tok_{secrets.token_hex(8)}"
    conn.execute(
        "INSERT INTO api_tokens (id, user_id, token_hash) VALUES (%s, %s, %s)",
        (token_id, user_id, hash_token(raw_token)),
    )
    return raw_token


def signup_user(
    email: str,
    password: str,
    name: str = "Twiggy User",
    city: str = "Bengaluru",
    address: str | None = None,
    diet: str = "veg",
    allergens: list[str] | None = None,
    default_budget: int = 500,
) -> dict[str, Any]:
    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise ValueError("Valid email is required")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters")

    resolved_city, lat, lng = _resolve_city(city)
    clean_address = (address or f"Central {resolved_city}, {resolved_city}").strip()
    clean_diet = normalize_diet(diet)
    clean_allergens = normalize_allergens(allergens)
    user_id = f"usr_{secrets.token_hex(8)}"

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = %s", (clean_email,)
        ).fetchone()
        if existing:
            raise ValueError("An account with this email already exists")

        row = conn.execute(
            """
            INSERT INTO users (
                id, email, password_hash, name, city, address,
                lat, lng, diet, allergens, default_budget
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                user_id,
                clean_email,
                _hash_password(password),
                name.strip() or "Twiggy User",
                resolved_city,
                clean_address,
                lat,
                lng,
                clean_diet,
                Jsonb(clean_allergens),
                int(default_budget or 500),
            ),
        ).fetchone()
        token = _mint_token(conn, user_id)

    return {"user": _public_user(row), "token": token}


def login_user(email: str, password: str) -> dict[str, Any]:
    clean_email = email.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = %s", (clean_email,)
        ).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            raise ValueError("Invalid email or password")
        token = _mint_token(conn, row["id"])

    return {"user": _public_user(row), "token": token}


def get_user_by_token(raw_token: str | None) -> dict[str, Any] | None:
    if not raw_token:
        return None
    token_h = hash_token(raw_token.strip())
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.*
            FROM api_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = %s
            """,
            (token_h,),
        ).fetchone()
    return _public_user(row) if row else None


def update_user_profile(
    user_id: str,
    name: str | None = None,
    city: str | None = None,
    address: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    default_budget: int | None = None,
) -> dict[str, Any]:
    with get_conn() as conn:
        current = conn.execute("SELECT * FROM users WHERE id = %s", (user_id,)).fetchone()
        if not current:
            raise ValueError("User not found")

        new_city = current["city"]
        new_lat = current["lat"]
        new_lng = current["lng"]
        if city is not None:
            new_city, new_lat, new_lng = _resolve_city(city)

        new_name = name.strip() if name is not None else current["name"]
        new_address = address.strip() if address is not None else current["address"]
        new_diet = normalize_diet(diet) if diet is not None else current["diet"]
        new_allergens = (
            normalize_allergens(allergens)
            if allergens is not None
            else (current["allergens"] or [])
        )
        new_budget = int(default_budget) if default_budget is not None else current["default_budget"]

        row = conn.execute(
            """
            UPDATE users
            SET name = %s, city = %s, address = %s, lat = %s, lng = %s,
                diet = %s, allergens = %s, default_budget = %s
            WHERE id = %s
            RETURNING *
            """,
            (
                new_name,
                new_city,
                new_address,
                new_lat,
                new_lng,
                new_diet,
                Jsonb(new_allergens),
                new_budget,
                user_id,
            ),
        ).fetchone()

    return _public_user(row)


def create_eval_user(
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
) -> dict[str, Any]:
    """Creates a fresh isolated user for POST /api/eval/token and returns {token, user}."""
    resolved_city, lat, lng = _resolve_city(city)
    clean_diet = normalize_diet(diet)
    clean_allergens = normalize_allergens(allergens)
    suffix = secrets.token_hex(6)
    user_id = f"eval_{suffix}"
    email = f"eval_{suffix}@twiggy.local"
    address = f"12 Main Road, {resolved_city}"

    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO users (
                id, email, password_hash, name, city, address,
                lat, lng, diet, allergens, default_budget
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                user_id,
                email,
                _hash_password(secrets.token_urlsafe(12)),
                f"Eval User ({resolved_city})",
                resolved_city,
                address,
                lat,
                lng,
                clean_diet,
                Jsonb(clean_allergens),
                int(budget or 500),
            ),
        ).fetchone()
        token = _mint_token(conn, user_id)

    return {"token": token, "user": _public_user(row)}
